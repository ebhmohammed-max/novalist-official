"""Parse an author-written Markdown manuscript into a document tree.

The subset is deliberately small and explicit so nothing appears in the book
that the author did not write. Supported block forms:

    {front} / {/front}       block placed in the front matter section
    {back} / {/back}         block placed in the back matter section
    # Heading                chapter or part heading
    ## Heading               section heading
    ### Heading              sub-section
    > quote                  block quote
    - item / * item          bullet list
    1. item                  numbered list
    | a | b |                table rows (a separator row of --- is required)
    [[figure: id]]           inline figure reference
    [[note: text]]           styled key-takeaway box
    [[try: text]]            action-step box
    ![alt](path)             image reference
    ---                      scene break
    ``` ... ```              code or preformatted block
    plain lines              body prose

Inline emphasis (bold, italic) is not interpreted: the author's typing goes in
verbatim, and the toolkit's job is structure, not styling. That keeps the
manuscript readable in any editor and guarantees the EPUB contains the author's
own words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

FIG_RE = re.compile(r"^\[\[figure:\s*([\w.\-]+)\s*\]\]$")
NOTE_RE = re.compile(r"^\[\[(note|try):\s*(.+)\]\]$")
IMAGE_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")
ORDERED_RE = re.compile(r"^(\d+)[.)]\s+(.*)$")
BULLET_RE = re.compile(r"^[-*+]\s+(.*)$")
SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")


class ManuscriptError(ValueError):
    """Raised when the manuscript is structurally unusable."""


@dataclass
class FigureRef:
    id: str


@dataclass
class ImageRef:
    alt: str
    path: str


@dataclass
class Box:
    kind: str  # note | try
    text: str


@dataclass
class Table:
    header: list[str]
    rows: list[list[str]]


@dataclass
class Chapter:
    title: str
    blocks: list = field(default_factory=list)
    section: str = "body"  # front | body | back

    @property
    def figures(self) -> list[FigureRef]:
        return [b for b in self.blocks if isinstance(b, FigureRef)]

    @property
    def images(self) -> list[ImageRef]:
        return [b for b in self.blocks if isinstance(b, ImageRef)]

    @property
    def word_count(self) -> int:
        total = 0
        for block in self.blocks:
            if isinstance(block, tuple):
                kind, value = block
                if kind == "pre":
                    # A labelled fence stores (code, language); count the code.
                    code = value[0] if isinstance(value, tuple) else value
                    total += len(str(code).split())
                elif kind in {"p", "h2", "h3", "quote", "li", "ol", "note", "try"}:
                    total += len(str(value).split())
                elif kind == "table":
                    table: Table = value
                    total += sum(len(cell.split()) for cell in table.header)
                    total += sum(len(cell.split()) for row in table.rows for cell in row)
        return total


@dataclass
class Document:
    chapters: list[Chapter]
    # Things worth telling the author that are not fatal: a chapter with no
    # prose, say. Kept on the document so the builder can pass them into the
    # package report instead of a print nobody reads.
    notes: list[str] = field(default_factory=list)

    @property
    def front(self) -> list[Chapter]:
        return [c for c in self.chapters if c.section == "front"]

    @property
    def body(self) -> list[Chapter]:
        return [c for c in self.chapters if c.section == "body"]

    @property
    def back(self) -> list[Chapter]:
        return [c for c in self.chapters if c.section == "back"]

    @property
    def word_count(self) -> int:
        return sum(c.word_count for c in self.chapters)

    @property
    def figure_ids(self) -> list[str]:
        return [ref.id for c in self.chapters for ref in c.figures]


SECTION_FLIP = {"{front}": "front", "{back}": "back", "{/front}": "body", "{/back}": "body"}


def parse(text: str) -> Document:
    """Turn manuscript Markdown into a Document."""
    chapters: list[Chapter] = []
    current: Chapter | None = None
    section = "body"
    section_marker_seen = False
    lines = text.splitlines()
    index = 0

    def ensure() -> Chapter:
        """Return the chapter being written.

        Content with no heading is only legal once a section marker has opened a
        section; the marker itself is a promise that what follows belongs there.
        """
        nonlocal current
        if current is None:
            if not section_marker_seen:
                raise ManuscriptError(
                    "content appears before the first '# Chapter' heading; start "
                    "manuscript.md with a heading, or open a {front} block first."
                )
            current = Chapter(title="", section=section)
            chapters.append(current)
        return current

    while index < len(lines):
        raw = lines[index]
        line = raw.rstrip()
        stripped = line.strip()
        index += 1

        if not stripped:
            continue
        if stripped in SECTION_FLIP:
            # A section marker governs the chapters that follow it. It must
            # never retro-assign the chapter that is already open, or the last
            # body chapter silently becomes back matter.
            section = SECTION_FLIP[stripped]
            section_marker_seen = True
            continue
        if stripped == "[[toc]]":
            raise ManuscriptError(
                "the manuscript contains [[toc]]; the toolkit builds the table of "
                "contents itself, so remove the marker."
            )
        if stripped.startswith("# "):
            title = stripped[2:].strip()
            if not title:
                raise ManuscriptError(f"empty chapter heading on line {index}")
            current = Chapter(title=title, section=section)
            chapters.append(current)
            continue
        if stripped.startswith("## "):
            ensure().blocks.append(("h2", stripped[3:].strip()))
            continue
        if stripped.startswith("### "):
            ensure().blocks.append(("h3", stripped[4:].strip()))
            continue
        if stripped.startswith("```"):
            # The text after the opening fence is an info string — the language
            # of the code, as in ```python — not the first line of it. It was
            # being rendered to the reader as part of the listing.
            info = stripped[3:].strip()
            fence: list[str] = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                fence.append(lines[index].rstrip())
                index += 1
            index += 1  # closing fence
            code = "\n".join(fence)
            # Blocks are (kind, value) pairs everywhere else, so the label rides
            # inside the value rather than widening the tuple.
            ensure().blocks.append(("pre", (code, info) if info else code))
            continue

        figure = FIG_RE.match(stripped)
        if figure:
            ensure().blocks.append(FigureRef(figure.group(1)))
            continue

        note = NOTE_RE.match(stripped)
        if note:
            body = note.group(2).strip()
            if not body:
                raise ManuscriptError(
                    f"line {index}: the {note.group(1)} box is empty; a box with no "
                    "text renders as a label over nothing"
                )
            ensure().blocks.append(Box(note.group(1), body))
            continue

        image = IMAGE_RE.match(stripped)
        if image:
            ensure().blocks.append(ImageRef(image.group(1).strip(), image.group(2).strip()))
            continue

        if stripped.startswith("|"):
            table_lines = [stripped]
            while index < len(lines) and lines[index].strip().startswith("|"):
                table_lines.append(lines[index].strip())
                index += 1
            ensure().blocks.append(("table", _parse_table(table_lines, index)))
            continue

        if stripped == "---":
            ensure().blocks.append(("break", ""))
            continue

        if stripped.startswith(">"):
            quote = [stripped.lstrip(">").strip()]
            while index < len(lines) and lines[index].strip().startswith(">"):
                quote.append(lines[index].strip().lstrip(">").strip())
                index += 1
            ensure().blocks.append(("quote", " ".join(part for part in quote if part)))
            continue

        ordered = ORDERED_RE.match(stripped)
        if ordered:
            ensure().blocks.append(("ol", ordered.group(2).strip()))
            continue

        bullet = BULLET_RE.match(stripped)
        if bullet:
            ensure().blocks.append(("li", bullet.group(1).strip()))
            continue

        # A line that opens with a marker is never prose. Before this, a marker
        # the parser did not understand — a capitalised [[Note: ...]], a typo in
        # the name, a missing closing bracket — fell through to the paragraph
        # case and shipped its own syntax to the reader, brackets and all.
        if stripped.startswith("\\[["):
            # Escaped with a backslash: the author wants the brackets on the page.
            # This has to come before the check below, which raises.
            ensure().blocks.append(("p", stripped[1:]))
            continue
        if stripped.startswith("[["):
            raise ManuscriptError(
                f"line {index}: {stripped[:40]!r} looks like a marker but was not "
                f"understood. Known markers are [[figure: id]], [[note: text]] and "
                f"[[try: text]], written in lower case with both brackets closed. "
                f"If you meant this as literal text, start the line with a "
                f"backslash."
            )
        if stripped.startswith("!") and not stripped.startswith("!["):
            raise ManuscriptError(
                f"line {index}: {stripped[:40]!r} starts with '!' but is not an "
                "image. Images are ![alt text](images/file.png). Notes and action "
                "boxes are written [[note: text]] and [[try: text]]."
            )

        ensure().blocks.append(("p", stripped))

    untitled = [chapter for chapter in chapters if not chapter.title]
    for chapter in untitled:
        if chapter.blocks:
            first = chapter.blocks[0]
            detail = first[1] if isinstance(first, tuple) else type(first).__name__
            raise ManuscriptError(
                f"content appears before the first '# Chapter' heading (starting at "
                f"{detail!r}); put a heading at the top of manuscript.md so the text "
                "lands in a chapter, or place it inside a {front} block."
            )
        chapters.remove(chapter)

    if not chapters:
        raise ManuscriptError("no chapters found; expected at least one '# Heading'")

    # Two chapters with the same title share an anchor, so the in-book table of
    # contents builds two entries that both open the first one — the second
    # chapter is unreachable from the nav and the reader has no way to know.
    seen_titles: dict[str, int] = {}
    for position, chapter in enumerate(chapters, start=1):
        if not chapter.title:
            continue
        key = chapter.title.strip().casefold()
        if key in seen_titles:
            raise ManuscriptError(
                f"chapters {seen_titles[key]} and {position} are both titled "
                f"{chapter.title!r}; give them different titles so the table of "
                "contents can tell them apart."
            )
        seen_titles[key] = position

    notes: list[str] = []
    for chapter in chapters:
        if not chapter.blocks:
            notes.append(
                f"chapter '{chapter.title}' is a heading with nothing under it; "
                "the reader turns the page to a blank chapter"
            )
    return Document(chapters=chapters, notes=notes)


def _parse_table(lines: list[str], line_no: int) -> Table:
    rows = [_split_row(line) for line in lines]
    if len(rows) < 2 or not all(SEPARATOR_CELL_RE.match(cell) for cell in rows[1]):
        raise ManuscriptError(
            f"table near line {line_no} needs a separator row of --- under the header"
        )
    header = rows[0]
    body = [row for row in rows[2:] if any(cell for cell in row)]
    width = len(header)
    for row in body:
        if len(row) != width:
            raise ManuscriptError(
                f"table near line {line_no} has a row with {len(row)} cells but the "
                f"header has {width}"
            )
    return Table(header=header, rows=body)


def _split_row(line: str) -> list[str]:
    inner = line.strip().strip("|")
    return [cell.strip() for cell in inner.split("|")]
