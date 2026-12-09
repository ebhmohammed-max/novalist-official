"""Compliance checks that do not need Amazon's servers or a Java toolchain.

Two levels:

    package  — opens a built .epub as a zip and verifies the structural rules a
               retailer enforces: mimetype first and stored, container points at
               a real package document, every manifest item exists, every item
               on the spine is in the manifest, every referenced image and link
               resolves, every image declares alt text, the nav document exists.
    source   — checks the manuscript and book.json before a build: front matter
               completeness, chapter length, figure coverage, alt text, cover
               ratio, disclosure answers, unresolved markers.

Both return a Report so the caller can gate on it.
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

ALT_RE = re.compile(r'<img\b[^>]*>', re.IGNORECASE)
SRC_RE = re.compile(r'src="([^"]+)"')
HREF_RE = re.compile(r'href="([^"]+)"')
MANIFEST_RE = re.compile(r'<item\b[^>]*/>')
SPINE_RE = re.compile(r'<itemref\b[^>]*/>')
ROOTFILE_RE = re.compile(r'full-path="([^"]+)"')


@dataclass
class Finding:
    level: str  # error | warning | note
    code: str
    message: str


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)

    def error(self, code: str, message: str) -> None:
        self.findings.append(Finding("error", code, message))

    def warning(self, code: str, message: str) -> None:
        self.findings.append(Finding("warning", code, message))

    def note(self, code: str, message: str) -> None:
        self.findings.append(Finding("note", code, message))

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def verdict(self) -> str:
        if self.errors:
            return "FAIL"
        if self.warnings:
            return "PASS WITH FIXES"
        return "PASS"


# KDP's published limits, as understood on the date in listing.py. The upload
# cap is the one that matters: above it the file cannot be published at all.
MAX_EPUB_MB = 650.0
# Above this, the delivery fee is worth knowing about before pricing.
DELIVERY_WARNING_MB = 3.0
DELIVERY_FEE_PER_MB = 0.15  # US marketplace, 70% plan, kept in step with listing.py


def _heaviest(names: list[str], archive: zipfile.ZipFile, limit: int = 3) -> str:
    """The largest entries in the archive, so the author knows what to shrink."""
    sized = sorted(
        (
            (info.file_size, info.filename)
            for info in archive.infolist()
            if info.filename != "mimetype"
        ),
        reverse=True,
    )[:limit]
    return ", ".join(f"{name.rsplit('/', 1)[-1]} {size / 1048576:.1f} MB" for size, name in sized)


def check_package(path: Path) -> Report:
    """Structural validation of a built EPUB."""
    report = Report()
    if not path.exists():
        report.error("package.missing", f"{path} does not exist")
        return report
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        report.error("package.zip", f"{path.name} is not a readable zip archive")
        return report

    with archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        if not infos:
            report.error("package.empty", "the archive is empty")
            return report
        first = infos[0]
        if first.filename != "mimetype":
            report.error("package.mimetype-first", "the mimetype entry must be first in the archive")
        elif first.compress_type != zipfile.ZIP_STORED:
            report.error("package.mimetype-stored", "the mimetype entry must be stored uncompressed")
        else:
            if archive.read("mimetype") != b"application/epub+zip":
                report.error("package.mimetype-body", "the mimetype entry has the wrong contents")

        if "META-INF/container.xml" not in names:
            report.error("package.container", "META-INF/container.xml is missing")
            return report
        container = archive.read("META-INF/container.xml").decode("utf-8", "replace")
        match = ROOTFILE_RE.search(container)
        if not match:
            report.error("package.rootfile", "container.xml declares no rootfile")
            return report
        rootfile = match.group(1)
        if rootfile not in names:
            report.error("package.rootfile-missing", f"rootfile {rootfile} is not in the archive")
            return report

        opf = archive.read(rootfile).decode("utf-8", "replace")
        base = posixpath.dirname(rootfile)
        if 'version="3.0"' not in opf:
            report.error("package.version", "the package document does not declare EPUB 3.0")
        if 'properties="nav"' not in opf:
            report.error("package.nav", "no manifest item is marked properties=\"nav\"")
        if 'media-type="application/x-dtbncx+xml"' not in opf:
            report.warning("package.ncx", "no NCX in the manifest; older Kindles lose chapter navigation")

        manifest: dict[str, str] = {}
        for item in MANIFEST_RE.findall(opf):
            ident = re.search(r'id="([^"]+)"', item)
            href = re.search(r'href="([^"]+)"', item)
            if ident and href:
                manifest[ident.group(1)] = href.group(1)
                target = posixpath.normpath(posixpath.join(base, href.group(1)))
                if target not in names:
                    report.error("package.manifest-missing", f"manifest item {href.group(1)} is not in the archive")
        for ref in SPINE_RE.findall(opf):
            ident = re.search(r'idref="([^"]+)"', ref)
            if ident and ident.group(1) not in manifest:
                report.error("package.spine-orphan", f"spine references unknown item {ident.group(1)}")

        doc_files = [name for name in names if name.endswith((".xhtml", ".html"))]
        if not doc_files:
            report.error("package.no-documents", "the archive contains no XHTML documents")
        for name in doc_files:
            text = archive.read(name).decode("utf-8", "replace")
            for img in ALT_RE.findall(text):
                if "alt=" not in img:
                    report.error("accessibility.alt", f"{name}: an image has no alt text")
            for src in SRC_RE.findall(text):
                if src.startswith(("http://", "https://", "data:")):
                    continue
                target = posixpath.normpath(posixpath.join(posixpath.dirname(name), src))
                if target not in names:
                    report.error("package.image-missing", f"{name}: image {src} is not in the archive")
            for href in HREF_RE.findall(text):
                if href.startswith(("http://", "https://", "mailto:")):
                    continue
                path_part, _, fragment = href.partition("#")
                if not path_part:
                    if fragment and f'id="{fragment}"' not in text:
                        report.error(
                            "package.link-broken",
                            f"{name}: link #{fragment} has no matching id in the same document",
                        )
                    continue
                target = posixpath.normpath(
                    posixpath.join(posixpath.dirname(name), path_part)
                )
                # The fragment half of a cross-document link was never checked,
                # only the file it pointed at. So a navigation entry pointing at
                # a section id that does not exist passed validation, and the
                # reader got a contents line that jumps nowhere.
                if fragment and target in names:
                    target_text = archive.read(target).decode("utf-8", "replace")
                    if f'id="{fragment}"' not in target_text:
                        report.error(
                            "package.link-broken",
                            f"{name}: link {href} points at #{fragment} in "
                            f"{posixpath.basename(target)}, which has no such id",
                        )
                if target not in names:
                    report.error("package.link-broken", f"{name}: link {href} goes nowhere")
            if "PLACEHOLDER" in text or "TODO" in text.replace("TODOS", ""):
                report.warning("package.placeholder", f"{name}: contains placeholder text")

        size = path.stat().st_size
        megabytes = size / 1048576
        if megabytes > MAX_EPUB_MB:
            # Not a warning. KDP refuses the upload, so a book that reaches this
            # point is not publishable in this form, and telling the author to
            # "check whether figures can be tightened" understates it.
            heaviest = _heaviest(names, archive, limit=3)
            report.error(
                "package.too-large",
                f"file is {megabytes:.1f} MB and KDP's upload limit for an eBook is "
                f"{MAX_EPUB_MB:.0f} MB. Heaviest files: {heaviest}. Compress or resample "
                "the images before uploading.",
            )
        elif megabytes > DELIVERY_WARNING_MB:
            report.warning(
                "package.size",
                f"file is {megabytes:.1f} MB; the 70% royalty plan charges "
                f"${DELIVERY_FEE_PER_MB:.2f} per MB of delivery, so every sale costs "
                f"${megabytes * DELIVERY_FEE_PER_MB:.2f} in delivery alone. "
                f"Heaviest files: {_heaviest(names, archive, limit=3)}",
            )
        report.note("package.size-info", f"{len(names)} files, {size / 1024:.0f} KB")

    return report


# Text that says "someone has not written this yet". A book that ships with any
# of it is a book with a hole in it, and a hole is the one thing a structural
# validator cannot see: every character is perfectly valid.
PLACEHOLDER_PATTERNS = (
    (re.compile(r"\[[a-z][a-z /_-]{1,30}\]", re.IGNORECASE), "a bracketed placeholder"),
    (re.compile(r"\{\{\s*\w[\w ]*\}\}"), "an unfilled template field"),
    (re.compile(r"\blorem\s+ipsum\b", re.IGNORECASE), "Lorem ipsum"),
    (re.compile(r"\bTBD\b|\bTBC\b"), "TBD/TBC"),
    (re.compile(r"\bTODO\b"), "TODO"),
    (re.compile(r"\binsert (?:your|a|the)\b", re.IGNORECASE), "an instruction to insert text"),
    (re.compile(r"\byour (?:name|title|book title) here\b", re.IGNORECASE), "a blank to fill in"),
    (re.compile(r"\b(?:xxx+|<your name>)\b", re.IGNORECASE), "a placeholder"),
)

# Bracketed text that is ordinary prose, not a hole.
PLACEHOLDER_ALLOWED = {
    "[sic]", "[emphasis added]", "[translated from", "[ed.]", "[emphasis mine]",
}


def placeholders_in(text: str) -> list[str]:
    """Placeholder fragments in a line of the author's text."""
    found: list[str] = []
    for pattern, label in PLACEHOLDER_PATTERNS:
        for match in pattern.finditer(text):
            fragment = match.group(0)
            if fragment.strip().lower() in PLACEHOLDER_ALLOWED:
                continue
            if any(fragment.strip().lower().startswith(allowed) for allowed in PLACEHOLDER_ALLOWED):
                continue
            found.append(f"{label} {fragment!r}")
    return found


STALE_SOURCES = (
    ("manuscript.md", "the manuscript"),
    ("book.json", "the book metadata"),
    ("figures/specs.json", "the figure specs"),
    ("cover/concepts.json", "the cover concepts"),
)


def staleness(project: Path, built: Path) -> list[str]:
    """Sources newer than the built EPUB, in the order they matter.

    The package validator only ever sees the archive, so a book edited after the
    last build validates perfectly and is simply not the book the author wrote.
    A green pre-flight on an out-of-date EPUB is the worst kind of pass: the
    author is told a different file from the one they have is ready to upload.
    """
    if not built.exists():
        return []
    built_at = built.stat().st_mtime
    newer: list[str] = []
    for relative, label in STALE_SOURCES:
        path = project / relative
        if path.exists() and path.stat().st_mtime > built_at + 1:
            newer.append(label)
    images = project / "images"
    if images.exists() and any(
        item.is_file() and item.stat().st_mtime > built_at + 1 for item in images.iterdir()
    ):
        newer.append("an image in images/")
    return newer


# How to tell a real picture from a file with the right name. The opening bytes
# identify the format; the closing bytes prove the file is not a truncated
# download. A byte-count floor was the obvious approach and was wrong: a valid
# 40x30 PNG is 96 bytes, so any size threshold large enough to catch a broken
# download also rejects real artwork.
IMAGE_FORMATS = {
    ".png": (b"\x89PNG\r\n\x1a\n", (b"IEND\xaeB`\x82",)),
    ".jpg": (b"\xff\xd8\xff", (b"\xff\xd9",)),
    ".jpeg": (b"\xff\xd8\xff", (b"\xff\xd9",)),
    ".gif": (b"GIF8", (b"\x3b",)),
    ".webp": (b"RIFF", ()),
}


def check_images(project: Path) -> Report:
    """Read the bytes in images/ and refuse anything that is not a whole picture.

    The renderer copies a file into the EPUB whatever it contains. A truncated
    download or a text file with the right suffix therefore ships as a broken
    image, and the package stays structurally perfect — every link resolves,
    the alt text is present — so nothing else in the toolkit can see the damage.
    """
    report = Report()
    folder = project / "images"
    if not folder.is_dir():
        return report
    for item in sorted(folder.iterdir()):
        if not item.is_file() or item.suffix.lower() not in IMAGE_FORMATS:
            continue
        suffix = item.suffix.lower()
        opening, closers = IMAGE_FORMATS[suffix]
        data = item.read_bytes()
        if not data:
            report.error("image.empty", f"images/{item.name} is an empty file")
            continue
        if not data.startswith(opening):
            report.error(
                "image.not-an-image",
                f"images/{item.name} does not contain {suffix[1:].upper()} data; "
                "the file is mislabelled or corrupt, and e-readers will not draw it",
            )
            continue
        if closers and not data.endswith(closers[0]):
            report.error(
                "image.truncated",
                f"images/{item.name} stops before the end of the picture; the "
                "download or the export did not finish, and the book would show "
                "a broken image",
            )
    return report


def check_source(
    book: dict,
    document,
    figure_specs: list[dict],
    cover_png: bytes | None,
    image_names: set[str] | None = None,
) -> Report:
    """Pre-build checks on the author's own material.

    `image_names` is what is actually in the project's images folder. Pass it
    and an `![](...)` reference that resolves to nothing becomes an error: the
    EPUB renderer drops such a reference, so without this the book would ship
    missing a photograph and every gate would still say pass.
    """
    report = Report()
    meta = book.get("book") or {}
    for key in ("title", "author", "book_code"):
        if not str(meta.get(key, "")).strip():
            report.error("meta.missing", f"book.json is missing '{key}'")

    title = str(meta.get("title", ""))
    subtitle = str(meta.get("subtitle", ""))
    if len(title) > 200:
        report.error("meta.title-length", "the title is over 200 characters")
    disclosure = book.get("disclosure") or {}
    for key in ("ai_text", "ai_images", "ai_translation"):
        if disclosure.get(key) not in {"No", "Yes"}:
            report.error(
                "disclosure.missing",
                f"disclosure.{key} must be answered 'Yes' or 'No' before publishing",
            )

    front = document.front
    if not any("copyright" in c.title.lower() for c in front):
        report.note(
            "front.copyright",
            "the toolkit generates the copyright page automatically unless a front "
            "chapter titled 'Copyright' overrides it",
        )
    body = document.body
    if len(body) < 5:
        report.warning("body.chapters", f"only {len(body)} body chapters; a paid guide usually needs 7 or more")
    short = [c.title for c in body if c.word_count < 900]
    if short:
        report.warning(
            "body.short-chapters",
            f"{len(short)} chapter(s) under 900 words: " + ", ".join(short[:4]),
        )
    # A heading with nothing under it renders as a chapter that the reader opens
    # and finds blank. Every character in the package is still valid, so the
    # structural check cannot see it; it has to be caught here.
    empty = [c.title for c in document.chapters if not c.blocks and c.title]
    for title_text in empty:
        report.error(
            "body.empty-chapter",
            f"chapter {title_text!r} has no content under its heading; the reader "
            "turns to a blank page",
        )
    named = [ref.id for c in document.chapters for ref in c.figures]
    spec_ids = {str(spec.get("id")) for spec in figure_specs}
    for fig in named:
        if fig not in spec_ids:
            report.error("figure.unresolved", f"[[figure: {fig}]] has no spec in figures/")
    unused = sorted(spec_ids - set(named))
    for fig in unused:
        report.warning("figure.unused", f"figure '{fig}' is built but never referenced in the manuscript")
    chapters_with_figures = sum(1 for c in body if c.figures)
    if body and chapters_with_figures < len(body) / 2:
        report.warning(
            "figure.coverage",
            f"{chapters_with_figures} of {len(body)} chapters carry a figure; aim for at "
            "least one purposeful visual per chapter",
        )
    if image_names is not None:
        declared = {}
        for chapter in document.chapters:
            for ref in chapter.images:
                key = ref.path.replace("\\", "/").rsplit("/", 1)[-1].strip()
                declared.setdefault(key, ref)
                if not ref.alt.strip():
                    report.error(
                        "image.alt",
                        f"'{ref.path}' has empty alt text; a screen reader user learns nothing",
                    )
                if key not in image_names:
                    report.error(
                        "image.unresolved",
                        f"'{ref.path}' refers to nothing in images/; the photo would be "
                        "left out of the book",
                    )
        for name in sorted(image_names - set(declared)):
            report.warning("image.unused", f"images/{name} is never referenced in the manuscript")

    for spec in figure_specs:
        alt = str(spec.get("alt", "")).strip()
        if len(alt) < 20:
            report.error("figure.alt", f"figure '{spec.get('id')}' needs a descriptive 'alt' sentence")
    if cover_png is None:
        report.warning("cover.missing", "no cover was rendered; KDP requires one before publishing")
    else:
        import struct

        width, height = struct.unpack(">II", cover_png[16:24])
        ratio = height / width
        if abs(ratio - 1.6) > 0.01:
            report.error("cover.ratio", f"cover is {width}x{height}, ratio {ratio:.3f}, KDP wants 1.6")
        if width < 1000:
            report.warning("cover.small", f"cover is {width} px wide; 1600 px is preferred")

    # Unfilled text. Checked in headings and body alike, because a chapter
    # titled "[title]" is the commonest way a placeholder reaches a reader.
    seen_placeholders: dict[str, str] = {}
    for chapter in document.chapters:
        if chapter.title:
            for item in placeholders_in(chapter.title):
                seen_placeholders.setdefault(item, f"chapter heading {chapter.title!r}")
        for block in chapter.blocks:
            texts: list[str] = []
            if isinstance(block, tuple):
                kind, value = block
                if isinstance(value, str):
                    texts.append(value)
                elif kind == "table" and hasattr(value, "rows"):
                    texts.extend(" | ".join(row) for row in value.rows)
                    texts.append(" | ".join(value.header))
            elif hasattr(block, "text"):
                texts.append(str(block.text))
            for text in texts:
                for item in placeholders_in(text):
                    seen_placeholders.setdefault(item, f"chapter {chapter.title!r}")
    for item, where in sorted(seen_placeholders.items()):
        report.error(
            "content.placeholder",
            f"{where} still contains {item}. Unfilled text reads as an unfinished "
            "book to a buyer and to a KDP reviewer; write it or remove it.",
        )

    words = document.word_count
    if words < 8000:
        report.warning("body.length", f"{words} words; short guides start around 15,000")
    report.note("body.stats", f"{len(document.chapters)} chapters, {words:,} words, {len(figure_specs)} figures")
    return report


def format_report(report: Report, heading: str) -> str:
    lines = [heading, "=" * len(heading), f"Verdict: {report.verdict()}", ""]
    groups = (
        ("Errors", report.errors),
        ("Warnings", report.warnings),
        ("Notes", [f for f in report.findings if f.level == "note"]),
    )
    for label, findings in groups:
        if not findings:
            continue
        lines.append(label)
        for finding in findings:
            lines.append(f"  [{finding.code}] {finding.message}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
