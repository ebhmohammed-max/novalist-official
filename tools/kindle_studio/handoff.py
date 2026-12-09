"""Assemble the numbered deliverable set from whatever the project holds.

A book project accumulates files: a niche dossier, a blueprint, a provenance
log, an EPUB, a report. Anyone picking the project up - the author in six
months, a collaborator, an editor - needs them in the order the work happens,
not in the order the tools wrote them.

This module writes that set as numbered documents in a `handoff/` folder, with a
README that says which parts are finished, which are drafts, and which cannot be
written at all yet. The last part matters: a folder whose 06_Formatted_EPUB is
missing is more honest than one where the gap is hidden.

Nothing here generates new claims. Every document is assembled from files that
already exist, and a section steps it cannot fill says so by name.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

# The blank `cli.py init` writes for the two files that belong to the author.
# They live here, and `cli.py` imports them, because this module is also what
# judges the result: written and judged from one constant, a blank can never come
# back as `ready` merely because it is not empty.
LAUNCH_SCAFFOLD = (
    "# Launch plan\n\nWrite this yourself. `cli.py handoff` lists the checks that\n"
    "are mechanical; the rest is a judgement about your readers.\n"
)
TRACKER_SCAFFOLD = (
    "# Book tracker\n\n| Book | Stage | Gate | What failed | What to change |\n"
    "| --- | --- | --- | --- | --- |\n| | | | | |\n"
)

# The numbered set from the spec, in the order the work happens. `source` is the
# file that would fill it; a missing source produces a placeholder that names it.
DELIVERABLES = (
    ("01_Niche_Research", "Niche research dossier", "niche.json"),
    ("02_Winning_Book_Analysis", "Winning book analysis and concept DNA", "niche.json"),
    ("03_Pen_Name_and_Brand", "Pen name and brand kit", "book.json"),
    ("04_Book_Blueprint", "Book blueprint", "blueprint.json"),
    ("05_Fact_Ledger", "Fact ledger", "facts.csv"),
    ("06_Formatted_EPUB", "Formatted EPUB", "build/book.epub"),
    ("07_KDP_Listing_Kit", "KDP listing kit", "listing.json"),
    ("08_Cover_Concepts", "Cover concepts", "cover/cover.png"),
    ("09_Visuals_and_Style", "Visuals and style guide", "figures/specs.json"),
    ("10_Launch_Plan", "Launch plan", "launch.md"),
    ("11_Book_Tracker", "Book tracker", "tracker.md"),
    ("12_Compliance_and_Provenance", "Compliance and provenance", "provenance.csv"),
)


@dataclass
class Item:
    key: str
    title: str
    path: str
    status: str  # ready | draft | template | missing
    detail: str = ""

    @property
    def filename(self) -> str:
        return f"{self.key}.md"


@dataclass
class Handoff:
    book: str
    folder: Path
    items: list[Item] = field(default_factory=list)

    @property
    def ready(self) -> list[Item]:
        return [item for item in self.items if item.status == "ready"]

    @property
    def missing(self) -> list[Item]:
        return [item for item in self.items if item.status == "missing"]

    def summary(self) -> str:
        counts: dict[str, int] = {}
        for item in self.items:
            counts[item.status] = counts.get(item.status, 0) + 1
        parts = [f"{count} {status}" for status, count in sorted(counts.items())]
        return f"{len(self.items)} deliverables: " + ", ".join(parts)


def _read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _csv_rows(path: Path) -> list[dict]:
    import csv
    import io

    if not path.exists():
        return []
    reader = csv.DictReader(io.StringIO(path.read_text(encoding="utf-8")))
    return [row for row in reader if any((value or "").strip() for value in row.values())]


def _words(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


# ── document builders ─────────────────────────────────────────────────────────
# Each returns (markdown, status). Status is about the source, not the writing:
# `template` means the file exists but is unfilled, which is different from
# `missing` and must read differently.


def _d_niche(project: Path) -> tuple[str, str]:
    from . import niche

    path = project / "niche.json"
    if not path.exists():
        return _absent("niche.json", "run 'cli.py niche --template'"), "missing"
    try:
        dossier = niche.load(path)
    except Exception as error:  # noqa: BLE001 - the dossier is the user's file
        return f"# Niche research\n\nThe dossier could not be read: {error}\n", "draft"
    if not dossier.claims or not any(dossier.claims.values()):
        return niche.markdown(dossier, niche.score(dossier), "STOP", ["no evidence recorded"]), "template"
    card = niche.score(dossier)
    verdict, blockers = niche.gate(card, dossier)
    return niche.markdown(dossier, card, verdict, blockers), (
        "ready" if verdict == "PROCEED" else "draft"
    )


def _d_concept(project: Path) -> tuple[str, str]:
    from . import niche

    path = project / "niche.json"
    if not path.exists():
        return _absent("niche.json", "the concept card is built from the niche dossier"), "missing"
    try:
        dossier = niche.load(path)
    except Exception as error:  # noqa: BLE001
        return f"# Concept DNA\n\nThe dossier could not be read: {error}\n", "draft"
    written = sum(
        1
        for value in (dossier.concept or {}).values()
        if isinstance(value, str) and value.strip()
    )
    body = niche.concept_card(dossier)
    header = "# Winning book analysis and concept DNA\n\n"
    return header + "```\n" + body.rstrip("\n") + "\n```\n", (
        "ready" if written >= 6 else "draft"
    )


def _d_brand(project: Path) -> tuple[str, str]:
    data = _read_json(project / "book.json") or {}
    book = data.get("book") or {}
    if not book:
        return _absent("book.json", "run 'cli.py init'"), "missing"
    title = book.get("title") or ""
    author = book.get("author") or ""
    lines = [
        f"# Pen name and brand kit — {author or 'unnamed author'}",
        "",
        "## The author name",
        "",
        f"**{author or 'not set'}**",
        "",
        "A pen name has to survive three things: it must be searchable as a unique",
        "phrase, it must not collide with an existing author in the category, and it",
        "must not imply an authority the author does not have. Check the first two by",
        "searching the name in the store's books, not the web.",
        "",
        "## Series identity",
        "",
        f"- Series: {book.get('series_name') or 'none set'}",
        f"- Book number: {book.get('series_number') or 'n/a'}",
        f"- Book code: {book.get('book_code') or 'not set'}",
        "",
        "## The promise, in one line",
        "",
        f"{book.get('subtitle') or book.get('title') or 'not written yet'}",
        "",
        "## Cover and type",
        "",
        "- Colours, type and layout decisions live in `cover/concepts.json`.",
        "- The chosen concept and its rationale: see `08_Cover_Concepts.md`.",
        "",
    ]
    return "\n".join(lines), "ready" if author and title else "draft"


def _d_blueprint(project: Path, document) -> tuple[str, str]:
    from . import blueprint

    path = project / "blueprint.json"
    if not path.exists():
        return _absent("blueprint.json", "run 'cli.py blueprint --template'"), "missing"
    try:
        plan = blueprint.load(path)
    except Exception as error:  # noqa: BLE001
        return f"# Blueprint\n\nThe blueprint could not be read: {error}\n", "draft"
    if not plan.chapters:
        return "# Book blueprint\n\nThe blueprint has no chapters yet.\n", "template"
    body = blueprint.markdown(plan, document)
    present, gaps = blueprint.coverage(plan, document) if document else (0, [])
    return body, "ready" if document and not gaps else "draft"


def _d_facts(project: Path, document) -> tuple[str, str]:
    from . import facts

    path = project / "facts.csv"
    if not path.exists():
        return _absent("facts.csv", "run 'cli.py facts --template'"), "missing"
    try:
        rows = facts.parse(path.read_text(encoding="utf-8"))
    except facts.FactError as error:
        return f"# Fact ledger\n\nThe ledger could not be read: {error}\n", "draft"
    if document is None:
        lines = ["# Fact ledger", "", f"{len(rows)} row(s). No manuscript to check them against.", ""]
    else:
        ledger = facts.audit(document, rows)
        lines = [
            "# Fact ledger",
            "",
            f"**{ledger.summary()}**",
            "",
            "```",
            facts.render(ledger).rstrip("\n"),
            "```",
            "",
            "## Rows",
            "",
            "| ID | Claim | Basis | Reference | Checked |",
            "| --- | --- | --- | --- | --- |",
        ]
        for row in ledger.rows:
            lines.append(
                f"| {row.id} | {row.claim} | {row.basis or '—'} | "
                f"{row.reference or '—'} | {row.checked or '—'} |"
            )
        lines.append("")
        return "\n".join(lines), "ready" if ledger.clean else "draft"
    return "\n".join(lines), "draft"


def _d_epub(project: Path) -> tuple[str, str]:
    path = project / "build" / "book.epub"
    if not path.exists():
        return (
            _absent("build/book.epub", "run 'cli.py build'"),
            "missing",
        )
    size = path.stat().st_size
    return (
        f"# Formatted EPUB\n\n`build/book.epub`, {size:,} bytes.\n\n"
        "Sealed separately: an EPUB is a binary, not a document. Run "
        "`cli.py check` and open it in Kindle Previewer before uploading.\n",
        "ready",
    )


def _d_listing(project: Path) -> tuple[str, str]:
    from . import listing

    data = _read_json(project / "listing.json")
    if data is None:
        return _absent("listing.json", "run 'cli.py init'"), "missing"
    slots = data.get("description") or {}
    keywords = [k for k in (data.get("keywords") or []) if k]
    lines = ["# KDP listing kit", ""]
    report = listing.ListingReport(data)
    lines += [f"{report.summary()}.", ""]
    for item in report.blockers():
        lines.append(f"- not ready: {item}")
    if report.blockers():
        lines.append("")
    filled = len(report.filled_slots())
    if filled:
        try:
            variants = listing.build_descriptions(slots)
            lines += ["## Draft descriptions", "", listing.render_variants(variants), ""]
        except listing.ListingError as error:
            lines += [f"Description could not be assembled: {error}", ""]
    else:
        lines += [
            "Fill the description slots in `listing.json`: hook, promise, inside,",
            "for_who, not_for, credibility and action. The toolkit assembles the",
            "variants; the claims have to be yours.",
            "",
        ]
    if keywords:
        lines += ["## Keywords", ""]
        lines += [f"{i}. {keyword}" for i, keyword in enumerate(keywords, start=1)]
        lines += [""]
    return "\n".join(lines), "ready" if report.ready else "draft"


def _d_cover(project: Path) -> tuple[str, str]:
    data = _read_json(project / "cover" / "concepts.json")
    folder = project / "cover"
    files = sorted(folder.glob("*.png")) if folder.exists() else []
    if not files:
        return _absent("cover/*.png", "run 'cli.py cover'"), "missing"
    lines = [
        "# Cover concepts",
        "",
        f"{len(files)} image(s) in `cover/`. Chosen: {((data or {}).get('chosen') or 'not set')}.",
        "",
        "| File | Note |",
        "| --- | --- |",
    ]
    for file in files:
        lines.append(f"| {file.name} | {file.stat().st_size:,} bytes |")
    lines += [
        "",
        "A cover is judged at 100 px wide, not at 1600. The grayscale copy is the",
        "e-ink check: if the title disappears there, the contrast is carried by",
        "colour alone and the cover has not been finished.",
        "",
    ]
    return "\n".join(lines), "ready" if (data or {}).get("chosen") else "draft"


def _d_visuals(project: Path) -> tuple[str, str]:
    data = _read_json(project / "figures" / "specs.json")
    folder = project / "figures"
    images = sorted(folder.glob("*.png")) if folder.exists() else []
    if not data:
        return _absent("figures/specs.json", "run 'cli.py init' then edit the specs"), "missing"
    figures = data.get("figures") if isinstance(data, dict) else data
    figures = figures or []
    lines = [
        "# Visuals and style guide",
        "",
        f"{len(figures)} figure spec(s), {len(images)} rendered image(s).",
        "",
    ]
    if figures:
        lines += ["| ID | Kind | Palette | Alt text |", "| --- | --- | --- | --- |"]
        for spec in figures:
            alt = (spec.get("alt") or "").replace("|", "/")
            lines.append(
                f"| {spec.get('id', '—')} | {spec.get('kind', '—')} | "
                f"{spec.get('palette', 'slate')} | {alt[:70]} |"
            )
        lines += [""]
        lines += [
            "## Rules the figures already follow",
            "",
            "- Every figure needs alt text of at least 20 characters, or the build",
            "  stops.",
            "- Text on ground must clear a 4.5:1 contrast ratio, or the render stops.",
            "- Colour carries meaning only alongside text, never alone.",
            "- Figures are drawn by code from these specs; no photograph and no",
            "  generated image is used, which is why the image disclosure can be 'No'.",
            "",
        ]
    return "\n".join(lines), "ready" if images else "draft"


def _author_written(path: Path, scaffold: str) -> str | None:
    """The body of an author's own file, or None while it is still the blank.

    A filled file counts as written once it says anything the scaffold did not.
    Comparing against the scaffold rather than testing for non-blank text is the
    point: the scaffold is not blank, and a set that calls it `ready` is telling
    the author their plan is done because the toolkit typed three lines.
    """
    if not path.exists():
        return None
    body = path.read_text(encoding="utf-8")
    if not body.strip():
        return None
    leftovers = "\n".join(
        line.strip()
        for line in body.splitlines()
        if line.strip() and line.strip() not in scaffold
    ).strip()
    if not leftovers.strip("-|# ").strip():
        return None
    return body


def _without_heading(body: str, heading: str) -> str:
    """Drop the file's own H1 when the numbered document already supplies one.

    The author's `launch.md` starts with `# Launch plan`, and so does the
    assembled document, because the numbered document owns its title. Pasting
    the two together gave every launch-plan document two H1s.
    """
    trimmed = body.lstrip("\n")
    first, _, rest = trimmed.partition("\n")
    text = first.strip().lstrip("#").strip().lower()
    if first.strip().startswith("#") and text == heading.lower():
        return rest.lstrip("\n")
    return body


def _d_launch(project: Path) -> tuple[str, str]:
    body = _author_written(project / "launch.md", LAUNCH_SCAFFOLD)
    if body is not None:
        return "# Launch plan\n\n" + _without_heading(body, "Launch plan"), "ready"
    data = _read_json(project / "book.json") or {}
    book = data.get("book") or {}
    lines = [
        f"# Launch plan — {book.get('title') or 'untitled'}",
        "",
        "This file is yours to write; the toolkit will not invent a plan for you.",
        "What it will do is hold you to the parts that are checkable.",
        "",
        "## Before release",
        "",
        "- [ ] `cli.py facts` passes with no unbacked claim",
        "- [ ] `cli.py score` reports PUBLISH READY",
        "- [ ] `cli.py check` passes and the EPUB opens in Kindle Previewer at",
        "      phone, tablet and e-reader settings",
        "- [ ] The description in `listing.json` has no claim the book cannot keep",
        "- [ ] The seven keyword slots are full and none repeats the title",
        "",
        "## Release week",
        "",
        "- [ ] Upload, then open the previewer from KDP itself, not from the local file",
        "- [ ] Answer the AI-disclosure questions from `provenance.csv`, not from memory",
        "- [ ] Ask the first ten readers for an honest review, and tell them not to",
        "      review if they did not finish it",
        "",
        "## First ninety days",
        "",
        "- [ ] Read the negative reviews and write down what they agree on",
        "- [ ] Check whether the cover survives at thumbnail size on a phone",
        "- [ ] Decide whether the next book in the series is the one you planned",
        "",
        "No sales figure, rank or income promise belongs in this plan. None can be",
        "honestly made before publication.",
        "",
    ]
    return "\n".join(lines), "template"


def _d_tracker(project: Path) -> tuple[str, str]:
    path = project / "tracker.md"
    body = _author_written(path, TRACKER_SCAFFOLD)
    if body is not None:
        return "# Book tracker\n\n" + _without_heading(body, "Book tracker"), "ready"
    return (
        "# Book tracker\n\n"
        "One row per book in the series. The toolkit has no opinion on sales; it\n"
        "records what you learned so the next book is cheaper to write. Table\n"
        "columns are book, stage, gate, what failed, and what to change.\n\n"
        "| Book | Stage | Gate | What failed | What to change |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| | | | | |\n",
        "template",
    )


def _d_compliance(project: Path) -> tuple[str, str]:
    from . import provenance as provenance_mod

    path = project / "provenance.csv"
    licences = project / "LICENCES.md"
    if not path.exists():
        return _absent("provenance.csv", "run 'cli.py provenance --template'"), "missing"
    try:
        log = provenance_mod.load(path)
        answers = provenance_mod.answer_sheet(log)
    except Exception as error:  # noqa: BLE001
        return f"# Compliance and provenance\n\nThe log could not be read: {error}\n", "draft"
    lines = ["# Compliance and provenance", "", "## Disclosure answers", ""]
    for question, (answer, basis) in answers.items():
        lines.append(f"- **{question}: {answer}** — {basis}")
    lines += ["", "## Answer sheet", "", "```", provenance_mod.render_answers(answers).rstrip("\n"), "```", ""]
    if licences.exists():
        lines += ["## Licence log", "", licences.read_text(encoding="utf-8"), ""]
    else:
        lines += [
            "## Licence log",
            "",
            "No `LICENCES.md`. Every image, font and quotation you did not make",
            "yourself must be listed with its licence before the gate will pass.",
            "",
        ]
    return "\n".join(lines), "ready" if licences.exists() else "draft"


def _absent(source: str, how: str) -> str:
    return f"# Not available yet\n\nThis document needs `{source}`, which does not exist.\n\n{how}.\n"


# ── assembly ─────────────────────────────────────────────────────────────────


def build(project: Path) -> Handoff:
    """Assemble every deliverable and record its status, without writing files."""
    from . import manuscript

    project = Path(project)
    book_data = _read_json(project / "book.json") or {}
    book = (book_data.get("book") or {}).get("title") or "untitled book"

    document = None
    manuscript_path = project / "manuscript.md"
    if manuscript_path.exists():
        try:
            document = manuscript.parse(manuscript_path.read_text(encoding="utf-8"))
        except manuscript.ManuscriptError:
            document = None

    builders = {
        "01_Niche_Research": lambda: _d_niche(project),
        "02_Winning_Book_Analysis": lambda: _d_concept(project),
        "03_Pen_Name_and_Brand": lambda: _d_brand(project),
        "04_Book_Blueprint": lambda: _d_blueprint(project, document),
        "05_Fact_Ledger": lambda: _d_facts(project, document),
        "06_Formatted_EPUB": lambda: _d_epub(project),
        "07_KDP_Listing_Kit": lambda: _d_listing(project),
        "08_Cover_Concepts": lambda: _d_cover(project),
        "09_Visuals_and_Style": lambda: _d_visuals(project),
        "10_Launch_Plan": lambda: _d_launch(project),
        "11_Book_Tracker": lambda: _d_tracker(project),
        "12_Compliance_and_Provenance": lambda: _d_compliance(project),
    }

    items: list[Item] = []
    for key, title, source in DELIVERABLES:
        body, status = builders[key]()
        items.append(
            Item(
                key=key,
                title=title,
                path=source,
                status=status,
                detail=body,
            )
        )
    return Handoff(book=book, folder=project / "handoff", items=items)


def readme(handoff: Handoff) -> str:
    """The index: what is finished, what is a draft, and what does not exist."""
    lines = [
        f"# {handoff.book} — deliverable set",
        "",
        handoff.summary(),
        "",
        "| # | Deliverable | Status | Built from |",
        "| --- | --- | --- | --- |",
    ]
    for item in handoff.items:
        lines.append(f"| {item.key[:2]} | {item.title} | **{item.status}** | `{item.path}` |")
    lines += [""]
    if handoff.missing:
        lines += ["## Missing", ""]
        lines += [
            f"- **{item.title}** — there is no `{item.path}` yet." for item in handoff.missing
        ]
        lines += [""]
    unfinished = [item for item in handoff.items if item.status == "draft"]
    if unfinished:
        lines += ["## Not finished", ""]
        lines += [
            f"- **{item.title}** — `{item.path}` exists but does not pass its own check."
            for item in unfinished
        ]
        lines += [""]
    blanks = [item for item in handoff.items if item.status == "template"]
    if blanks:
        # A template is not a failure, so it does not belong in a list of them.
        # Saying "does not pass its own check" about the toolkit's own blank
        # blames the author for a file they have not been asked to write yet.
        lines += ["## Still blank", ""]
        lines += [
            f"- **{item.title}** — `{item.path}` is the blank `cli.py init` wrote; "
            "fill it in."
            for item in blanks
        ]
        lines += [""]
    lines += [
        "## How to read this set",
        "",
        "`ready` means the source file exists and passes the check the toolkit",
        "applies to it. `draft` means the file exists and does not. `template`",
        "means the file is the blank the toolkit wrote for you. `missing` means",
        "there is no source at all, and the document in this folder says so rather",
        "than pretending.",
        "",
        "Nothing in this folder was invented to fill a gap. A numbered document",
        "marked missing is the honest state of the project.",
        "",
    ]
    return "\n".join(lines)


def write(handoff: Handoff) -> list[Path]:
    """Write the set to `handoff/`, one file per deliverable plus the README."""
    folder = handoff.folder
    folder.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for item in handoff.items:
        path = folder / item.filename
        path.write_text(item.detail.rstrip("\n") + "\n", encoding="utf-8")
        written.append(path)
    index = folder / "README.md"
    index.write_text(readme(handoff), encoding="utf-8")
    written.append(index)
    return written
