"""Convert a Word `.docx` into the manuscript Markdown the toolkit reads.

An author writes in Word or Google Docs, not in `manuscript.md`. Without this,
the first thing they must do is retype their book. A `.docx` is a zip of XML, so
this needs nothing but the standard library.

What it carries across: chapter headings (by the Word style's *name*, so custom
style ids still work), section headings, plain paragraphs, bullet and numbered
lists with their level, tables, block quotes, inline images, and explicit page
breaks as scene breaks.

What it cannot carry, and therefore reports instead of mangling:

    - **Bold and italic.** The manuscript subset does not interpret inline
      emphasis, because styling belongs to the EPUB stylesheet, not to the
      author's typing. Emphasis that carried meaning is lost, and the report
      says how many paragraphs had it so the author can decide about each one.
    - **Comments, footnotes and endnotes.** They are not in the body text and
      would vanish silently.
    - **Text boxes and equations.** Outside the flow of paragraphs.
    - **Headers, footers and page numbers.** KDP reflows the text; these have no
      meaning in a reflowable book.
    - **Merged table cells.** The Markdown table form has a rectangular grid.

Two rules shape the rest:

    - **The converter never writes prose.** It moves the author's own text and
      inserts headings only where a heading is structurally required, and says
      so in the output where it did.
    - **The converted file is parsed before it is written.** If the tool's own
      parser rejects the result, that is a bug in the converter, and the author
      is told rather than handed a broken project.

Credits: the OOXML element and attribute names below are from ECMA-376. The
subset read here is the part a Word document uses for body text.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
V = "urn:schemas-microsoft-com:vml"

# Image formats the EPUB builder can embed. Anything else needs converting by
# hand first, which is a fact about the document, not about this tool.
EMBEDDABLE = {".png", ".jpg", ".jpeg", ".gif", ".webp"}

# Styles the toolkit knows. Matched on w:name, lowercased, because Word writes
# styleId="Heading1" for English but "Ttulo1" / "berschrift1" elsewhere while
# the name stays stable or localised differently. Both are tried.
# The Word outline level of each heading style. The level a document actually
# starts at is what becomes chapters: a manuscript that uses Heading 2 as its
# top level means Heading 2 is the chapter level, and demoting it to a section
# would turn every chapter into a subsection of nothing.
HEADING_NAMES = {
    "heading 1": 1,
    "heading 2": 2,
    "heading 3": 3,
    "heading 4": 4,
    "heading 5": 5,
    "heading 6": 6,
    "title": 0,
    "subtitle": 0,
}
HEADING_IDS = {
    "heading1": 1,
    "heading2": 2,
    "heading3": 3,
    "heading4": 4,
    "heading5": 5,
    "heading6": 6,
    "title": 0,
    "subtitle": 0,
}


class DocxError(ValueError):
    """The file is not a Word document this converter can read."""


@dataclass
class Note:
    kind: str  # error | warning | carried
    where: str
    message: str

    @property
    def mark(self) -> str:
        return {"error": "ERROR", "warning": "WARN", "carried": "CARRIED"}[self.kind]


@dataclass
class Conversion:
    """The manuscript text, the images it needs, and what was left behind."""

    markdown: str
    images: dict[str, bytes] = field(default_factory=dict)
    notes: list[Note] = field(default_factory=list)
    chapters: int = 0
    words: int = 0
    parsed: bool = False
    parse_error: str = ""

    @property
    def errors(self) -> list[Note]:
        return [n for n in self.notes if n.kind == "error"]

    @property
    def warnings(self) -> list[Note]:
        return [n for n in self.notes if n.kind == "warning"]

    @property
    def ok(self) -> bool:
        return self.parsed and not self.errors

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for note in self.notes:
            if note.kind == "carried":
                out[note.where] = out.get(note.where, 0) + 1
        return out

    def report_markdown(self, source: str) -> str:
        lines = [
            "# Import report",
            "",
            f"Source: `{source}`",
            "",
            "This is a description of what was moved, not a score. The counts below",
            "say how much of the document the toolkit understood; they say nothing",
            "about whether the book is worth publishing.",
            "",
            f"- Chapters found: **{self.chapters}**",
            f"- Words carried across: **{self.words:,}**",
            f"- The result passes the toolkit's own parser: "
            f"**{'yes' if self.parsed else 'NO'}**",
        ]
        if not self.parsed:
            lines += ["", f"> The converted file was rejected by the parser: {self.parse_error}"]
        lines += ["", "## What was carried across", ""]
        counts = self.counts()
        if counts:
            for where in sorted(counts):
                lines.append(f"- {where}: {counts[where]}")
        else:
            lines.append("- nothing")
        for kind, title in (("error", "Errors"), ("warning", "Not carried across")):
            items = [n for n in self.notes if n.kind == kind]
            if not items:
                continue
            lines += ["", f"## {title}", ""]
            for note in items:
                lines.append(f"- **{note.where}** — {note.message}")
        lines += [
            "",
            "## Next",
            "",
            "Read `manuscript.md` against the document you started from. The",
            "converter moved your text; it did not improve it. Anything listed",
            "above as *not carried across* is missing from the book until you add",
            "it by hand.",
            "",
        ]
        return "\n".join(lines)


# ── reading the OOXML ────────────────────────────────────────────────────────


def _q(namespace: str, tag: str) -> str:
    return f"{{{namespace}}}{tag}"


def _attr(element, namespace: str, name: str, default: str = "") -> str:
    if element is None:
        return default
    return element.get(_q(namespace, name), default)


def _on(element) -> bool:
    """A Word toggle is on when the element exists and its val is not 0/false."""
    if element is None:
        return False
    val = element.get(_q(W, "val"))
    return val is None or str(val).lower() not in {"0", "false", "off", "none"}


def _text_of(element) -> str:
    """All the visible text under a paragraph, skipping deleted revisions."""
    parts: list[str] = []
    for node in element.iter():
        if node.tag == _q(W, "t"):
            parts.append(node.text or "")
        elif node.tag == _q(W, "tab"):
            parts.append("\t")
        elif node.tag in {_q(W, "br"), _q(W, "cr")}:
            parts.append(" ")
    return "".join(parts)


def _paragraph_props(paragraph):
    return paragraph.find(_q(W, "pPr"))


def _style_of(paragraph) -> str:
    props = _paragraph_props(paragraph)
    if props is None:
        return ""
    style = props.find(_q(W, "pStyle"))
    return _attr(style, W, "val")


def _numbering_of(paragraph) -> tuple[str, int] | None:
    props = _paragraph_props(paragraph)
    if props is None:
        return None
    num = props.find(_q(W, "numPr"))
    if num is None:
        return None
    num_id = _attr(num.find(_q(W, "numId")), W, "val", "")
    level = _attr(num.find(_q(W, "ilvl")), W, "val", "0")
    if not num_id:
        return None
    try:
        return num_id, int(level)
    except ValueError:
        return num_id, 0


def _has_emphasis(paragraph) -> bool:
    for run in paragraph.iter(_q(W, "r")):
        props = run.find(_q(W, "rPr"))
        if props is None:
            continue
        if _on(props.find(_q(W, "b"))) or _on(props.find(_q(W, "i"))):
            return True
    return False


def _run_count(paragraph) -> int:
    return sum(1 for _ in paragraph.iter(_q(W, "r")))


def _style_names(archive: zipfile.ZipFile) -> dict[str, str]:
    """Map a styleId to its human name, so a translated Word still works."""
    try:
        raw = archive.read("word/styles.xml")
    except KeyError:
        return {}
    root = _parse(raw, "styles.xml")
    names: dict[str, str] = {}
    for style in root.iter(_q(W, "style")):
        style_id = _attr(style, W, "styleId")
        name = _attr(style.find(_q(W, "name")), W, "val")
        if style_id and name:
            names[style_id] = name
    return names


def _number_formats(archive: zipfile.ZipFile) -> dict[tuple[str, int], str]:
    """(numId, ilvl) -> 'bullet' or 'decimal' and friends."""
    try:
        raw = archive.read("word/numbering.xml")
    except KeyError:
        return {}
    root = _parse(raw, "numbering.xml")
    abstract: dict[str, dict[int, str]] = {}
    for node in root.iter(_q(W, "abstractNum")):
        a_id = _attr(node, W, "abstractNumId")
        levels: dict[int, str] = {}
        for lvl in node.iter(_q(W, "lvl")):
            try:
                index = int(_attr(lvl, W, "ilvl", "0"))
            except ValueError:
                index = 0
            levels[index] = _attr(lvl.find(_q(W, "numFmt")), W, "val", "bullet")
        abstract[a_id] = levels
    formats: dict[tuple[str, int], str] = {}
    for num in root.iter(_q(W, "num")):
        num_id = _attr(num, W, "numId")
        a_id = _attr(num.find(_q(W, "abstractNumId")), W, "val")
        for index, fmt in abstract.get(a_id, {}).items():
            formats[(num_id, index)] = fmt
    return formats


def _relationships(archive: zipfile.ZipFile) -> dict[str, str]:
    try:
        raw = archive.read("word/_rels/document.xml.rels")
    except KeyError:
        return {}
    root = _parse(raw, "document.xml.rels")
    rels: dict[str, str] = {}
    for rel in root:
        ident = rel.get("Id")
        target = rel.get("Target")
        if ident and target:
            rels[ident] = target
    return rels


def _parse(raw: bytes, label: str):
    import xml.etree.ElementTree as ET

    try:
        return ET.fromstring(raw)
    except ET.ParseError as error:
        raise DocxError(f"word/{label} is not valid XML: {error}") from error


def _alt_text(drawing) -> tuple[str, str]:
    """Return (relationship id, alt text) for one inline or anchored drawing."""
    embed = ""
    for blip in drawing.iter(_q(A, "blip")):
        embed = blip.get(_q(R, "embed"), "")
        if embed:
            break
    if not embed:
        for image in drawing.iter(_q(V, "imagedata")):
            embed = image.get(_q(R, "id"), "")
            if embed:
                break
    alt = ""
    for doc_pr in drawing.iter(_q(WP, "docPr")):
        alt = (doc_pr.get("descr") or "").strip()
        break
    return embed, alt


# ── the conversion ──────────────────────────────────────────────────────────


@dataclass
class Block:
    kind: str  # h1 h2 h3 p li ol quote break image table
    text: str = ""
    rows: list[list[str]] = field(default_factory=list)
    alt: str = ""
    image: str = ""
    level: int = 0
    # Which numbered list a block belongs to. Word restarts numbering for a new
    # numId, so the Markdown has to as well, or a list that follows another
    # carries on from its last number.
    list_id: str = ""


class _Converter:
    def __init__(self) -> None:
        self.notes: list[Note] = []
        self.blocks: list[Block] = []
        self.images: dict[str, bytes] = {}
        self.list_counters: dict[tuple[str, int], int] = {}

    def note(self, kind: str, where: str, message: str) -> None:
        self.notes.append(Note(kind, where, message))

    # A paragraph becomes one block, or one block plus an image per drawing.
    def paragraph(self, node, styles: dict[str, str], formats, rels, archive) -> None:
        text = _text_of(node).strip()
        style_id = _style_of(node)
        name = (styles.get(style_id) or style_id or "").strip().lower()
        heading = HEADING_NAMES.get(name)
        if heading is None:
            heading = HEADING_IDS.get(name.replace(" ", ""))

        drawings = list(node.iter(_q(W, "drawing"))) + list(node.iter(_q(W, "pict")))
        if not drawings and _has_emphasis(node) and text:
            self.note(
                "warning",
                "Bold or italic",
                f"a paragraph beginning {text[:60]!r} used bold or italic text. The "
                "manuscript format carries no inline styling, so the words are kept "
                "and the emphasis is gone. Add emphasis in the EPUB stylesheet, not "
                "in the text.",
            )

        if text:
            if heading:
                self.blocks.append(Block("heading", text, level=heading))
            elif heading == 0:
                # A title page is front matter, not chapter one.
                self.blocks.append(Block("p", text))
            else:
                numbering = _numbering_of(node)
                if numbering:
                    num_id, level = numbering
                    fmt = formats.get((num_id, level), "bullet")
                    if fmt == "bullet" or fmt == "none":
                        self.blocks.append(Block("li", text, level=level))
                    else:
                        self.blocks.append(Block("ol", text, level=level, list_id=num_id))
                elif name in {"list paragraph", "listparagraph"}:
                    self.blocks.append(Block("li", text))
                elif name in {"quote", "intense quote", "intensequote", "block text"}:
                    self.blocks.append(Block("quote", text))
                else:
                    self.blocks.append(Block("p", text))

        for drawing in drawings:
            embed, alt = _alt_text(drawing)
            if not embed:
                self.note("error", "Image", "a drawing has no image behind it; nothing was written")
                continue
            target = rels.get(embed, "")
            if not target:
                self.note("error", "Image", f"relationship {embed} points at no file in the .docx")
                continue
            name = Path(target).name
            try:
                data = archive.read(f"word/{target.lstrip('/')}")
            except KeyError:
                self.note("error", "Image", f"{target} is referenced but not stored in the .docx")
                continue
            suffix = Path(name).suffix.lower()
            if suffix not in EMBEDDABLE:
                self.note(
                    "error",
                    "Image",
                    f"{name} is a {suffix or 'unknown'} file. EPUB cannot use it; export "
                    "it as PNG or JPEG from the program that made it and add it to "
                    "images/ yourself.",
                )
                continue
            if name in self.images and self.images[name] != data:
                stem, suffix = Path(name).stem, Path(name).suffix
                counter = 2
                while f"{stem}-{counter}{suffix}" in self.images:
                    counter += 1
                name = f"{stem}-{counter}{suffix}"
            self.images[name] = data
            if not alt:
                self.note(
                    "error",
                    "Image",
                    f"{name} has no alt text in the document. A screen reader user "
                    "gets nothing from it, so the toolkit will not invent a sentence: "
                    "open manuscript.md and complete the ![...] before you build.",
                )
            self.blocks.append(Block("image", alt=alt, image=name))

    def table(self, node, index: int) -> None:
        rows: list[list[str]] = []
        merged = 0
        for row in node.iter(_q(W, "tr")):
            cells: list[str] = []
            for cell in row.findall(_q(W, "tc")):
                props = cell.find(_q(W, "tcPr"))
                if props is not None and (
                    props.find(_q(W, "gridSpan")) is not None
                    or props.find(_q(W, "vMerge")) is not None
                ):
                    merged += 1
                paragraphs = [_text_of(p) for p in cell.iter(_q(W, "p"))]
                cells.append(" ".join(" ".join(paragraphs).split()))
            if cells:
                rows.append(cells)
        if merged:
            self.note(
                "warning",
                "Table",
                f"table {index} has {merged} merged cell(s). The manuscript table is a "
                "rectangular grid, so merged cells were padded with empty ones; check "
                "that the meaning survived.",
            )
        if not rows:
            return
        width = max(len(row) for row in rows)
        rows = [row + [""] * (width - len(row)) for row in rows]
        for row in rows:
            for position, cell in enumerate(row):
                if "|" in cell:
                    self.note(
                        "warning",
                        "Table",
                        f"a cell of table {index} contained a pipe character, which the "
                        "table format uses as its separator; it was written as ¦.",
                    )
                    row[position] = cell.replace("|", "¦")
        if len(rows) == 1:
            self.note(
                "warning",
                "Table",
                f"table {index} has one row, too few for a header and a body, so its "
                "cells were written as a list instead.",
            )
            for cell in rows[0]:
                if cell:
                    self.blocks.append(Block("li", cell))
            return
        self.blocks.append(Block("table", rows=rows))


def convert(path: Path) -> Conversion:
    """Read a .docx and return the manuscript it describes."""
    path = Path(path)
    if not path.exists():
        raise DocxError(f"no file at {path}")
    suffix = path.suffix.lower()
    if suffix == ".doc":
        raise DocxError(
            "this is a .doc, the old binary Word format, which is not readable here. "
            "Open it in Word, LibreOffice or Google Docs and save it as .docx."
        )
    if suffix == ".pdf":
        raise DocxError(
            "a PDF stores pages, not paragraphs, so its structure cannot be recovered "
            "reliably. Export the document as .docx instead."
        )
    if suffix not in {".docx", ".docm"}:
        raise DocxError(
            f"{suffix or 'no extension'} is not a Word document. Expected a .docx "
            "exported from Word, LibreOffice or Google Docs."
        )
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as error:
        raise DocxError(
            f"{path.name} is not a readable .docx. A .doc renamed to .docx will not "
            "open; re-export it."
        ) from error

    with archive:
        try:
            raw = archive.read("word/document.xml")
        except KeyError as error:
            raise DocxError(
                f"{path.name} is a zip but has no word/document.xml, so it is not a "
                "Word document."
            ) from error
        root = _parse(raw, "document.xml")
        styles = _style_names(archive)
        formats = _number_formats(archive)
        rels = _relationships(archive)

        body = root.find(_q(W, "body"))
        if body is None:
            raise DocxError("the document has no body")

        work = _Converter()
        table_number = 0
        for child in body:
            if child.tag == _q(W, "p"):
                work.paragraph(child, styles, formats, rels, archive)
            elif child.tag == _q(W, "tbl"):
                table_number += 1
                work.table(child, table_number)
            elif child.tag == _q(W, "sectPr"):
                continue

        for marker in ("ins", "del"):
            count = len(list(root.iter(_q(W, marker))))
            if count:
                work.note(
                    "warning",
                    "Tracked changes",
                    f"{count} tracked {'insertion' if marker == 'ins' else 'deletion'}(s) "
                    "were found. The text was converted as Word would show it with "
                    "changes accepted, so insertions are kept and deletions are not. "
                    "Review the result if you had not finished reviewing.",
                )
        for tag, label in (
            ("commentReference", "Comments"),
            ("footnoteReference", "Footnotes"),
            ("endnoteReference", "Endnotes"),
            ("txbxContent", "Text boxes"),
        ):
            count = len(list(root.iter(_q(W, tag))))
            if count:
                work.note(
                    "warning",
                    label,
                    f"{count} {label.lower()} element(s) sit outside the paragraph flow "
                    "and were not carried across.",
                )
        maths = len(list(root.iter(_q(M, "oMath"))))
        if maths:
            work.note(
                "warning",
                "Equations",
                f"{maths} equation(s) are not text and were not carried across.",
            )

        markdown = _assemble(work)
        conversion = Conversion(
            markdown=markdown,
            images=work.images,
            notes=work.notes,
        )

    # The converter's own output must survive the parser that will read it.
    from tools.kindle_studio import manuscript

    try:
        document = manuscript.parse(markdown)
        conversion.parsed = True
        conversion.chapters = len(document.body)
        conversion.words = document.word_count
    except manuscript.ManuscriptError as error:
        conversion.parsed = False
        conversion.parse_error = str(error)
        conversion.notes.append(Note("error", "Parser", str(error)))
    return conversion


def _assemble(work: _Converter) -> str:
    """Turn the block list into manuscript Markdown, front matter first."""
    blocks = work.blocks
    if not blocks:
        return ""

    levels = [block.level for block in blocks if block.kind == "heading" and block.level > 0]
    first_heading = next(
        (index for index, block in enumerate(blocks) if block.kind == "heading"), None
    )
    if first_heading is None or not levels:
        work.note(
            "error",
            "Headings",
            "no paragraph uses a Word Heading style. The toolkit finds chapters by "
            "heading, so nothing could be told apart from body text. In Word, select "
            "each chapter title and apply Heading 1, then convert again.",
        )
        return ""

    base = min(levels)
    work.note(
        "carried",
        "Chapter level",
        f"chapters are Heading {base}; sections are the levels beneath it",
    )
    if base != 1:
        work.note(
            "warning",
            "Heading level",
            f"the document's top heading level is Heading {base}, not Heading 1, so "
            f"Heading {base} was treated as the chapter level and each level below it "
            "as a section. Nothing in the text was changed.",
        )

    lines: list[str] = []
    preamble = blocks[:first_heading]
    if preamble:
        # Content above the first chapter is front matter: a title page, a
        # dedication, a copyright notice. The parser needs a heading to hang it
        # on, so the title text becomes that heading. If the document has no
        # title style, a placeholder heading is inserted and the file says so.
        title_text = ""
        rest = list(preamble)
        for index, block in enumerate(preamble):
            if block.kind == "heading" and block.level == 0:
                title_text = block.text
                rest = preamble[:index] + preamble[index + 1 :]
                break
        if not title_text:
            for index, block in enumerate(preamble):
                if block.kind == "p" and _looks_like_title(block.text, index):
                    title_text = block.text
                    rest = preamble[:index] + preamble[index + 1 :]
                    break
        lines.append("{front}")
        if title_text:
            lines.append(f"# {title_text}")
        else:
            lines.append("# Front matter")
            work.note(
                "warning",
                "Front matter",
                "the document opens with content before its first heading and no "
                "title style. The toolkit needs a heading to attach it to, so "
                "'# Front matter' was written at the top of manuscript.md. Rename "
                "it or delete it; it is the only heading the converter added.",
            )
        lines.append("")
        lines.extend(_render_blocks(rest, base))
        lines.append("{/front}")
        lines.append("")

    body = [b for b in blocks[first_heading:] if not (b.kind == "heading" and b.level == 0)]
    lines.extend(_render_blocks(body, base))
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    return text


def _looks_like_title(text: str, index: int) -> bool:
    """The first short line of a document is almost always its title."""
    return index == 0 and 0 < len(text) <= 120 and not text.endswith((".", "!", "?"))


def _render_blocks(blocks: list[Block], base: int = 1) -> list[str]:
    lines: list[str] = []
    counter: dict[tuple[str, int], int] = {}
    previous = ""

    def close_list() -> None:
        """End a list run with a blank line so it cannot swallow what follows."""
        if previous in {"li", "ol"}:
            lines.append("")

    for block in blocks:
        if block.kind == "heading":
            close_list()
            depth = max(1, block.level - base + 1)
            depth = min(depth, 3)
            lines += ["", "#" * depth + f" {block.text}", ""]
        elif block.kind == "p":
            close_list()
            lines += [block.text, ""]
        elif block.kind == "quote":
            close_list()
            lines += [f"> {block.text}", ""]
        elif block.kind == "li":
            lines += [f"- {block.text}"]
        elif block.kind == "ol":
            key = (block.list_id, block.level)
            counter[key] = counter.get(key, 0) + 1
            lines += [f"{counter[key]}. {block.text}"]
        elif block.kind == "image":
            close_list()
            lines += ["", f"![{block.alt}](images/{block.image})", ""]
        elif block.kind == "table" and block.rows:
            close_list()
            header, body = block.rows[0], block.rows[1:]
            lines += ["", "| " + " | ".join(header) + " |"]
            lines.append("| " + " | ".join("---" for _ in header) + " |")
            for row in body:
                lines.append("| " + " | ".join(row) + " |")
            lines += [""]
        previous = block.kind
    close_list()
    return lines


def convert_to(path: Path, project: Path, force: bool = False, dry_run: bool = False) -> Conversion:
    """Convert and write manuscript.md and images/ into a project."""
    conversion = convert(path)
    if not conversion.parsed:
        return conversion
    manuscript_path = project / "manuscript.md"
    if manuscript_path.exists() and not force:
        raise DocxError(
            f"{manuscript_path} already exists. Converting would overwrite the "
            "author's writing; pass --force if you are sure."
        )
    if dry_run:
        return conversion
    project.mkdir(parents=True, exist_ok=True)
    manuscript_path.write_text(conversion.markdown, encoding="utf-8")
    if conversion.images:
        images = project / "images"
        images.mkdir(parents=True, exist_ok=True)
        for name, data in conversion.images.items():
            (images / name).write_bytes(data)
    report_dir = project / "build"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "import-report.md").write_text(
        conversion.report_markdown(str(path)), encoding="utf-8"
    )
    return conversion
