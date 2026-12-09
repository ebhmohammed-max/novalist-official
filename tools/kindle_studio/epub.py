"""Build a KDP-ready reflowable EPUB 3 from an author manuscript.

What it guarantees, because each one is a rejection or a bad-review cause:

    EPUB 3 package with NCX kept for older Kindle firmware
    clickable in-book table of contents plus a logical nav document
    one XHTML file per chapter, page breaks between chapters
    images sized for the phone screen, with alt text on every one
    body typography left to the reader's device settings (no forced fonts)
    zero unstyled placeholders, every figure and image reference resolved

Validation lives in validate.py; this module only builds.
"""

from __future__ import annotations

import html
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import matter
from .matter import BookMeta
from .manuscript import Box, Document, FigureRef, ImageRef, ManuscriptError, Table

CONTAINER = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""

STYLESHEET = """@charset "utf-8";
/* Device defaults for body text. No font-family, no font-size, so Kindle
   readers keep their own typeface, size and line spacing. */
body { margin: 0; padding: 0; }
p { margin: 0 0 0.85em 0; text-indent: 0; line-height: 1.5; }
h1, h2, h3 { line-height: 1.25; page-break-after: avoid; }
h1.chapter-title { font-size: 1.5em; margin: 0 0 1em 0; text-align: left; }
h2 { font-size: 1.2em; margin: 1.4em 0 0.6em 0; }
h3 { font-size: 1.05em; margin: 1.2em 0 0.5em 0; }
blockquote { margin: 1em 1.4em; font-style: italic; }
ul, ol { margin: 0 0 0.9em 1.2em; padding: 0; }
li { margin: 0 0 0.4em 0; }
hr.scene-break { border: 0; text-align: center; margin: 1.4em 0; }
hr.scene-break:after { content: "* * *"; letter-spacing: 0.4em; }
figure { margin: 1.2em 0; page-break-inside: avoid; }
figure img { max-width: 100%; height: auto; }
figcaption { font-size: 0.85em; margin-top: 0.5em; text-align: left; }
div.note, div.try { border-left: 3px solid #666; padding: 0.6em 0.9em; margin: 1.2em 0; }
div.note p, div.try p { margin: 0; }
div.note .label, div.try .label { font-weight: bold; display: block; margin-bottom: 0.3em; }
table { border-collapse: collapse; width: 100%; margin: 1.2em 0; font-size: 0.9em; }
th, td { border: 1px solid #999; padding: 0.4em 0.5em; text-align: left; vertical-align: top; }
pre { white-space: pre-wrap; font-size: 0.85em; margin: 1em 0; }
nav ol { list-style: none; margin: 0; padding: 0; }
nav li { margin: 0.5em 0; }
.titlepage { text-align: center; margin-top: 22%; }
.titlepage .book-title { font-size: 1.9em; font-weight: bold; margin: 0 0 0.4em 0; }
.titlepage .book-subtitle { font-size: 1.15em; font-style: italic; margin: 0 0 1.6em 0; }
.titlepage .book-author { font-size: 1.2em; margin: 0; }
.titlepage .book-series { font-size: 0.95em; margin-top: 2.4em; }
.cover { text-align: center; margin: 0; padding: 0; }
.cover img { max-width: 100%; max-height: 100%; }
.about p { margin: 0 0 0.85em 0; }
"""


@dataclass
class BuildResult:
    path: Path
    chapters: int
    words: int
    images: int
    figures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Non-fatal notes about the manuscript itself, carried from the parser so
    # they can reach the package report the author actually reads.
    document_notes: list[str] = field(default_factory=list)


def _image_key(reference: str) -> str:
    """Reduce a manuscript image path to the key the images folder uses.

    The manuscript says `images/kettle.png` because that is true of a file on
    disk next to it; the folder of assets is keyed by bare filename. Both forms
    have to land on the same key or the author's photograph is silently dropped,
    which is exactly what used to happen.
    """
    return reference.replace("\\", "/").rsplit("/", 1)[-1].strip()


class _Renderer:
    """Turn manuscript blocks into XHTML fragments."""

    def __init__(self, figures: dict[str, "FigureAsset"], images: dict[str, str], warn):
        self.figures = figures
        self.images = images
        self.warn = warn
        self.used_figures: list[str] = []
        self.used_images: list[str] = []
        self.used_sections: set[str] = set()
        self.section_ids: list[tuple[str, str]] = []  # (slug, heading text)

    def __call__(self, blocks: list) -> str:
        out: list[str] = []
        list_open: str | None = None
        for block in blocks:
            if isinstance(block, FigureRef):
                out.append(self._figure(block))
                continue
            if isinstance(block, ImageRef):
                out.append(self._image(block))
                continue
            if isinstance(block, Box):
                out.append(self._box(block))
                continue
            kind, value = block
            if kind in {"li", "ol"}:
                tag = "ul" if kind == "li" else "ol"
                if list_open != tag:
                    if list_open:
                        out.append(f"</{list_open}>")
                    out.append(f"<{tag}>")
                    list_open = tag
                out.append(f"<li>{_esc(value)}</li>")
                continue
            if list_open:
                out.append(f"</{list_open}>")
                list_open = None
            if kind == "p":
                out.append(f"<p>{_esc(value)}</p>")
            elif kind == "h2":
                # An id, so the navigation document can link to the section
                # rather than only to the chapter that contains it. Without one
                # an EPUB reader has nothing to jump to, and the whole book
                # shows as a flat list of chapter titles.
                out.append(f'<h2 id="{_esc(_section_slug(value, self))}">{_esc(value)}</h2>')
            elif kind == "h3":
                out.append(f"<h3>{_esc(value)}</h3>")
            elif kind == "quote":
                out.append(f"<blockquote><p>{_esc(value)}</p></blockquote>")
            elif kind == "break":
                out.append('<hr class="scene-break"/>')
            elif kind == "pre":
                # A value that is itself a pair carries the fence's info string,
                # i.e. the code language. It labels the block for the stylesheet
                # and is never shown as the first line of the code.
                if isinstance(value, tuple) and len(value) == 2:
                    code, language = value
                    out.append(
                        f'<pre class="code-{_slug(str(language))}">{_esc(code)}</pre>'
                    )
                else:
                    out.append(f"<pre>{_esc(value)}</pre>")
            elif kind == "table":
                out.append(self._table(value))
        if list_open:
            out.append(f"</{list_open}>")
        return "".join(out)

    def _table(self, table: Table) -> str:
        head = "".join(f"<th>{_esc(cell)}</th>" for cell in table.header)
        rows = "".join(
            "<tr>" + "".join(f"<td>{_esc(cell)}</td>" for cell in row) + "</tr>"
            for row in table.rows
        )
        return f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>"

    def _figure(self, ref: FigureRef) -> str:
        asset = self.figures.get(ref.id)
        if asset is None:
            self.warn(f"figure '{ref.id}' is referenced but no spec with that id exists")
            return ""
        self.used_figures.append(ref.id)
        caption = (
            f"<figcaption>{_esc(asset.caption)}</figcaption>" if asset.caption else ""
        )
        return (
            f'<figure id="fig-{_esc(asset.slug)}">'
            f'<img src="../images/{_esc(asset.filename)}" alt="{_esc(asset.alt)}"/>'
            f"{caption}</figure>"
        )

    def _image(self, ref: ImageRef) -> str:
        key = _image_key(ref.path)
        filename = self.images.get(key)
        if filename is None:
            self.warn(f"image '{ref.path}' is referenced but was not found in images/")
            return ""
        self.used_images.append(key)
        return (
            f'<figure><img src="../images/{_esc(filename)}" '
            f'alt="{_esc(ref.alt)}"/></figure>'
        )

    def _box(self, box: Box) -> str:
        css = "note" if box.kind == "note" else "try"
        label = "Key idea" if box.kind == "note" else "Try this"
        return (
            f'<div class="{css}"><p><span class="label">{label}</span>'
            f"{_esc(box.text)}</p></div>"
        )


@dataclass
class FigureAsset:
    id: str
    filename: str
    alt: str
    caption: str
    width: int
    height: int
    png: bytes
    kind: str = ""
    min_contrast: float = 0.0

    @property
    def slug(self) -> str:
        return _slug(self.id)


def _section_slug(value: str, renderer) -> str:
    """A unique, stable id for one section heading.

    Two sections called "The same thing" in different chapters are fine; two in
    the same chapter would otherwise share an id and the second would be
    unreachable from the navigation.
    """
    base = _slug(str(value))[:48]
    slug, seen = base, 1
    while slug in renderer.used_sections:
        seen += 1
        slug = f"{base}-{seen}"
    renderer.used_sections.add(slug)
    renderer.section_ids.append((slug, str(value)))
    return slug


def _slug(value: str) -> str:
    keep = [ch.lower() if ch.isalnum() else "-" for ch in value]
    slug = "".join(keep)
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug.strip("-") or "item"


def _esc(text: str) -> str:
    return html.escape(str(text), quote=False)


def build(
    document: Document,
    meta: BookMeta,
    cover_png: bytes | None,
    figures: list[FigureAsset],
    assets: dict[str, bytes],
    out_path: Path,
    nav_depth: int = 2,
) -> BuildResult:
    """Write the EPUB to out_path and return what went into it."""
    warnings: list[str] = []
    figure_map = {asset.id: asset for asset in figures}

    image_files: dict[str, str] = {}
    reserved = {asset.filename for asset in figures}
    for order, (source, data) in enumerate(sorted(assets.items())):
        suffix = Path(source).suffix.lower() or ".jpg"
        name = f"asset-{order:02d}{suffix}"
        while name in reserved:
            name = f"asset-{order:02d}b{suffix}"
        image_files[_image_key(source)] = name
    # An image in the folder the manuscript never mentions is not an error, but
    # the author should know it cost them bytes and delivered nothing.
    declared = {_image_key(ref.path) for c in document.chapters for ref in c.images}
    for name in sorted(set(image_files) - declared):
        warnings.append(f"image '{name}' is in images/ but the manuscript never uses it")

    renderer = _Renderer(figure_map, image_files, warnings.append)
    # Sections are recorded per chapter as the renderer walks it, so the nav can
    # nest them under the chapter that owns them.
    rendered: list[tuple[str, list[tuple[str, str]]]] = []
    for chapter in document.front + document.body + document.back:
        renderer.section_ids = []
        html = matter.chapter_html(chapter, renderer)
        rendered.append((html, list(renderer.section_ids)))
    front_count = len(document.front)
    body_count = len(document.body)
    front_pairs = rendered[:front_count]
    body_pairs = rendered[front_count : front_count + body_count]
    back_pairs = rendered[front_count + body_count :]
    front_html = [html for html, _ in front_pairs]
    body_html = [html for html, _ in body_pairs]
    back_html = [html for html, _ in back_pairs]
    sections_by_html = {id(html): sections for html, sections in rendered}
    section_lists = [sections for _, sections in rendered]

    for chapter in document.chapters:
        if not chapter.blocks:
            warnings.append(f"chapter '{chapter.title}' has no body content")
    entries = matter.toc_entries(document)
    # anchor -> file, so the in-book TOC links to the chapter that owns it
    file_by_anchor: dict[str, str] = {}
    for order, chapter in enumerate(document.front + document.body + document.back):
        anchor = matter._slug(chapter.title)
        if anchor in file_by_anchor:
            # manuscript.parse already refuses duplicate titles; this is the
            # backstop for a Document assembled some other way, because a silent
            # overwrite here costs the reader a chapter.
            raise ManuscriptError(
                f"two chapters share the anchor '{anchor}'; one would be missing "
                "from the table of contents"
            )
        file_by_anchor[anchor] = f"c{order:03d}.xhtml"

    def toc_item(label: str, anchor: str) -> str:
        if anchor in {"titlepage", "copyright", "toc"}:
            return f'<li><a href="frontmatter.xhtml#{anchor}">{_esc(label)}</a></li>'
        target = file_by_anchor.get(anchor)
        if target is None:
            raise ManuscriptError(
                f"the table of contents has no file for '{label}'; this is a bug in the builder"
            )
        return f'<li><a href="{target}">{_esc(label)}</a></li>'

    toc_items = "".join(toc_item(label, anchor) for label, anchor, _level in entries)

    book_id = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, f'kas:{meta.book_code}:{meta.title}')}"
    files: dict[str, bytes] = {}
    files["mimetype"] = b"application/epub+zip"
    files["META-INF/container.xml"] = CONTAINER.encode("utf-8")
    files["OEBPS/styles/book.css"] = STYLESHEET.encode("utf-8")

    cover_manifest = ""
    cover_meta = ""
    if cover_png:
        files["OEBPS/images/cover.png"] = cover_png
        cover_manifest = (
            '\n    <item id="cover-image" href="images/cover.png" '
            'media-type="image/png" properties="cover-image"/>'
        )
        cover_meta = '\n    <meta name="cover" content="cover-image"/>'
        files["OEBPS/text/cover.xhtml"] = _page(
            title="Cover",
            body='<div class="cover"><img src="../images/cover.png" alt="Cover"/></div>',
            body_class="cover-page",
        ).encode("utf-8")

    front_parts = [_title_page(meta), _copyright(meta)]
    front_parts.append(_toc_page(toc_items))
    front_parts.extend(front_html)
    front_body = "".join(front_parts)
    files["OEBPS/text/frontmatter.xhtml"] = _page(
        title="Front Matter",
        body=f'<section id="titlepage" class="titlepage">{_title_page_inner(meta)}</section>'
        f'<section id="copyright" epub:type="copyright-page" class="copyright">'
        f"{_paragraphs(matter.copyright_page(meta))}</section>"
        f'<nav id="toc" epub:type="toc" class="toc"><h1>Contents</h1><ol>{toc_items}</ol></nav>'
        f"{''.join(front_html)}",
        body_class="frontmatter",
    ).encode("utf-8")
    del front_body, front_parts

    spine: list[tuple[str, str]] = []
    manifest: list[tuple[str, str, str, str]] = []  # id, href, media-type, props
    if cover_png:
        spine.append(("cover", "text/cover.xhtml"))
        manifest.append(("cover", "text/cover.xhtml", "application/xhtml+xml", ""))
    spine.append(("frontmatter", "text/frontmatter.xhtml"))
    manifest.append(("frontmatter", "text/frontmatter.xhtml", "application/xhtml+xml", ""))

    nav_entries: list[tuple[str, str, list[tuple[str, str]]]] = []

    for order, (chapter, fragment) in enumerate(zip(document.front + document.body + document.back, front_html + body_html + back_html)):
        ident = f"c{order:03d}"
        href = f"text/{ident}.xhtml"
        anchor = matter._slug(chapter.title)
        files[f"OEBPS/{href}"] = _page(
            title=chapter.title, body=fragment, body_class="chapter-page", anchor=anchor
        ).encode("utf-8")
        spine.append((ident, href))
        manifest.append((ident, href, "application/xhtml+xml", ""))
        sections = section_lists[order]
        children = [(label, f"{href}#{slug}") for slug, label in sections]
        nav_entries.append((chapter.title, href, children))

    for asset in figures:
        path = f"OEBPS/images/{asset.filename}"
        files[path] = asset.png
        manifest.append((f"img-{asset.slug}", f"images/{asset.filename}", "image/png", ""))
    for source, name in image_files.items():
        data = assets[source]
        media = _media_type(name)
        files[f"OEBPS/images/{name}"] = data
        manifest.append((f"img-{_slug(name)}", f"images/{name}", media, ""))

    # nav_depth was accepted and ignored: the navigation document listed
    # chapters only, so a book with sections gave the reader a flat list and
    # nothing to jump to inside a chapter. Depth 2 nests each chapter's
    # sections under it.
    def nav_item(label: str, href: str, children: list[tuple[str, str]]) -> str:
        if nav_depth >= 2 and children:
            inner = "".join(
                f'<li><a href="{child_href}">{_esc(child_label)}</a></li>'
                for child_label, child_href in children
            )
            return f'<li><a href="{href}">{_esc(label)}</a><ol>{inner}</ol></li>'
        return f'<li><a href="{href}">{_esc(label)}</a></li>'

    nav_body = "".join(nav_item(*entry) for entry in nav_entries)
    files["OEBPS/nav.xhtml"] = _page(
        title="Navigation",
        body=f'<nav epub:type="toc" id="nav"><h1>Contents</h1><ol>{nav_body}</ol></nav>',
        body_class="nav",
        style_href="styles/book.css",
    ).encode("utf-8")

    ncx_points: list[str] = []
    counter = 0
    for label, href, children in nav_entries:
        counter += 1
        order = counter
        if nav_depth >= 2 and children:
            inner = ""
            for child_label, child_href in children:
                counter += 1
                inner += (
                    f'<navPoint id="navpoint-{counter}" playOrder="{counter}">'
                    f"<navLabel><text>{_esc(child_label)}</text></navLabel>"
                    f'<content src="{child_href}"/></navPoint>'
                )
            ncx_points.append(
                f'    <navPoint id="navpoint-{order}" playOrder="{order}">'
                f"<navLabel><text>{_esc(label)}</text></navLabel>"
                f'<content src="{href}"/>{inner}</navPoint>'
            )
        else:
            ncx_points.append(
                f'    <navPoint id="navpoint-{order}" playOrder="{order}">'
                f"<navLabel><text>{_esc(label)}</text></navLabel>"
                f'<content src="{href}"/></navPoint>'
            )
    ncx_points = "\n".join(ncx_points)
    ncx_depth = 2 if nav_depth >= 2 else 1
    files["OEBPS/toc.ncx"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
        f"<head><meta name=\"dtb:uid\" content=\"{book_id}\"/>"
        f'<meta name="dtb:depth" content="{ncx_depth}"/>'
        f'<meta name="dtb:totalPageCount" content="0"/>'
        f'<meta name="dtb:maxPageNumber" content="0"/></head>'
        f"<docTitle><text>{_esc(meta.title)}</text></docTitle>"
        f"<navMap>\n{ncx_points}\n</navMap></ncx>"
    ).encode("utf-8")

    manifest_lines = []
    for ident, href, media, props in manifest:
        props_attr = f' properties="{props}"' if props else ""
        manifest_lines.append(
            f'    <item id="{ident}" href="{href}" media-type="{media}"{props_attr}/>'
        )
    manifest_xml = "\n".join(manifest_lines)
    spine_xml = "\n".join(
        f'    <itemref idref="{ident}"/>' for ident, _href in spine
    )
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
        f'unique-identifier="bookid" xml:lang="{meta.language}">\n'
        f'  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'    <dc:identifier id="bookid">{book_id}</dc:identifier>\n'
        f"    <dc:title>{_esc(meta.title)}</dc:title>\n"
        + (f"    <dc:title id=\"subtitle\">{_esc(meta.subtitle)}</dc:title>\n" if meta.subtitle else "")
        + f"    <dc:creator>{_esc(meta.author)}</dc:creator>\n"
        f"    <dc:language>{_esc(meta.language)}</dc:language>\n"
        f"    <dc:publisher>{_esc(meta.copyright_holder)}</dc:publisher>\n"
        f"    <dc:rights>Copyright {meta.year} {_esc(meta.copyright_holder)}</dc:rights>\n"
        f"    <dc:date>{meta.year}-01-01</dc:date>\n"
        + (
            f'    <meta property="belongs-to-collection" id="series">{_esc(meta.series_name)}</meta>\n'
            f'    <meta refines="#series" property="collection-type">series</meta>\n'
            if meta.series_name
            else ""
        )
        + (f'    <meta refines="#series" property="group-position">{_esc(meta.series_number)}</meta>\n' if meta.series_name and meta.series_number else "")
        + f'    <meta property="dcterms:modified">{_dt_stamp()}</meta>'
        f"{cover_meta}\n"
        f"  </metadata>\n"
        f"  <manifest>\n"
        f'    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>\n'
        f'    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>\n'
        f'    <item id="css" href="styles/book.css" media-type="text/css"/>\n'
        f"{manifest_xml}{cover_manifest}\n"
        f"  </manifest>\n"
        f'  <spine toc="ncx">\n{spine_xml}\n  </spine>\n'
        f"</package>\n"
    )
    files["OEBPS/content.opf"] = opf.encode("utf-8")

    missing = [asset.id for asset in figures if asset.id not in renderer.used_figures]
    for ident in missing:
        warnings.append(f"figure '{ident}' was built but is never referenced in the text")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    order = ["mimetype", "META-INF/container.xml"] + sorted(
        name for name in files if name not in {"mimetype", "META-INF/container.xml"}
    )
    with zipfile.ZipFile(out_path, "w") as archive:
        for name in order:
            info = zipfile.ZipInfo(name)
            if name == "mimetype":
                info.compress_type = zipfile.ZIP_STORED
            else:
                info.compress_type = zipfile.ZIP_DEFLATED
            info.date_time = (1980, 1, 1, 0, 0, 0)
            info.external_attr = 0o644 << 16
            archive.writestr(info, files[name])

    return BuildResult(
        path=out_path,
        chapters=len(document.chapters),
        words=document.word_count,
        images=len(figures) + len(image_files) + (1 if cover_png else 0),
        figures=[asset.id for asset in figures],
        warnings=warnings,
        document_notes=list(getattr(document, "notes", []) or []),
    )


def _dt_stamp() -> str:
    import datetime

    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _title_page_inner(meta: BookMeta) -> str:
    parts = [f'<p class="book-title">{_esc(meta.title)}</p>']
    if meta.subtitle:
        parts.append(f'<p class="book-subtitle">{_esc(meta.subtitle)}</p>')
    parts.append(f'<p class="book-author">{_esc(meta.author)}</p>')
    if meta.series_name:
        series = meta.series_name
        if meta.series_number:
            series = f"{series}, Book {meta.series_number}"
        parts.append(f'<p class="book-series">{_esc(series)}</p>')
    return "".join(parts)


def _title_page(meta: BookMeta) -> str:
    return f'<section class="titlepage">{_title_page_inner(meta)}</section>'


def _copyright(meta: BookMeta) -> str:
    return (
        '<section id="copyright" epub:type="copyright-page" class="copyright">'
        f"{_paragraphs(matter.copyright_page(meta))}</section>"
    )


def _paragraphs(text: str) -> str:
    blocks = [block.strip() for block in text.split("\n\n") if block.strip()]
    return "".join(f"<p>{_esc(block)}</p>" for block in blocks)


def _toc_page(items: str) -> str:
    return (
        '<nav id="toc" epub:type="toc" class="toc"><h1>Contents</h1>'
        f"<ol>{items}</ol></nav>"
    )


def _page(
    title: str,
    body: str,
    body_class: str = "",
    anchor: str | None = None,
    style_href: str | None = "../styles/book.css",
) -> str:
    style = f'<link rel="stylesheet" type="text/css" href="{style_href}"/>' if style_href else ""
    id_attr = f' id="{anchor}"' if anchor else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!DOCTYPE html>\n"
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'xmlns:epub="http://www.idpf.org/2007/ops" '
        'xml:lang="en" lang="en">\n'
        f"<head><meta charset=\"utf-8\"/><title>{_esc(title)}</title>{style}</head>\n"
        f'<body class="{body_class}"{id_attr}>{body}</body>\n'
        "</html>\n"
    )


def _media_type(name: str) -> str:
    suffix = Path(name).suffix.lower()
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".svg": "image/svg+xml",
    }.get(suffix, "application/octet-stream")
