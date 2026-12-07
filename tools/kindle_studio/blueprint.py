"""The book as a contract, and the interviews that fill it.

A blueprint is the promise decomposed into chapters, each with what it has to
achieve, the questions only the author can answer, and the material they hold
that answers them. It is written before the manuscript, so the author writes
against a budget of 250 to 700 words per section instead of discovering halfway
through that the book is thin.

Two jobs live here:

    harvest    what concrete material exists in the drafts already written
    prompt     the interview questions, grouped, with the thin chapters first

Both are structural. `harvest` counts the things that only real experience
produces - numbers, names, specific times, remembered dialogue - and reports
where they are missing. `prompt` turns missing material into questions. Neither
writes a sentence of the book; the answers are the author's, given in their own
words, and the toolkit's job is to ask at the right moment and keep the record.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

MIN_WORDS = 250
MAX_WORDS = 700
MIN_QUESTIONS = 2

# Concrete material a reader can check or picture. Each is a regex over one
# paragraph. These are indicators, not judgements: a single number does not make
# a chapter honest, but a chapter with none of them is almost certainly advice.
CONCRETE_PATTERNS = (
    ("number", re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w])")),
    ("time", re.compile(r"\b(?:\d{1,2}(?::\d{2})?\s?(?:am|pm|a\.m\.|p\.m\.)|noon|midnight|morning|afternoon|evening)\b", re.IGNORECASE)),
    ("money", re.compile(r"[$£€]\s?\d")),
    (
        "measure",
        re.compile(
            r"\b\d+(?:\.\d+)?\s?-?\s?"
            r"(?:inches?|in|cm|mm|kg|kgs|g|grams?|lb|lbs|pounds?|oz|ounces?|ml|l|litres?|liters?"
            r"|feet|foot|ft|metres?|meters?|degrees?|°C|°F|percent|%)\b",
            re.IGNORECASE,
        ),
    ),
    ("date", re.compile(r"\b(?:19|20)\d{2}\b|\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b")),
    # Case-sensitive on purpose: without the flag, "the" and "and" at the start
    # of a sentence count as proper names and drown the signal.
    ("proper_name", re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-z]{2,}\b")),
    ("first_person", re.compile(r"\b(?:I|my|me|we|our)\b")),
    ("quoted_speech", re.compile(r"[\"“][^\"”]{3,}[\"”]")),
)

QUESTION_BANK = {
    "specifics": (
        "What exactly happened the first time you tried this? Give the day, the place and what went wrong.",
        "What did it cost you, in money or time, to learn this the hard way?",
        "What is the smallest concrete detail you remember that a reader would recognise as real?",
    ),
    "method": (
        "Walk through the steps in the order you actually do them, not the order they make sense in a book.",
        "What do you do differently from the obvious approach, and why does that matter?",
        "What is the one step people skip that ruins the result?",
    ),
    "limits": (
        "When does this method fail, and who should not use it?",
        "What is the honest cost in time or money, including the parts nobody mentions?",
        "What did you believe about this that turned out to be wrong?",
    ),
    "reader": (
        "Who is this chapter for, and what do they already know walking in?",
        "What is the reader likely to do wrong after reading only this chapter?",
    ),
}

# Which question group a chapter needs, based on what the blueprint is missing
# from it rather than what the author happens to feel like answering.
GROUP_ORDER = ("specifics", "method", "limits", "reader")


class BlueprintError(ValueError):
    """A blueprint that cannot be worked from as written."""


@dataclass
class Section:
    title: str
    words: int = MIN_WORDS
    purpose: str = ""
    questions: list[str] = field(default_factory=list)
    facts: list[str] = field(default_factory=list)


@dataclass
class ChapterPlan:
    number: int
    title: str
    promise: str
    sections: list[Section] = field(default_factory=list)

    @property
    def budget(self) -> int:
        return sum(section.words for section in self.sections)


@dataclass
class Blueprint:
    book: str
    premise: str = ""
    reader: str = ""
    transformation: str = ""
    chapters: list[ChapterPlan] = field(default_factory=list)

    @property
    def budget(self) -> int:
        return sum(chapter.budget for chapter in self.chapters)


@dataclass
class Harvest:
    """Concrete material counted per chapter, and what it is short of."""

    chapter: str
    words: int
    counts: dict[str, int]
    paragraphs: int

    @property
    def concrete_total(self) -> int:
        return sum(
            count for kind, count in self.counts.items() if kind != "first_person"
        )

    @property
    def density(self) -> float:
        """Concrete details per hundred words, which normalises for length."""
        return (self.concrete_total / self.words * 100) if self.words else 0.0

    @property
    def missing(self) -> list[str]:
        return [kind for kind, count in self.counts.items() if not count]

    def summary(self) -> str:
        found = ", ".join(f"{k} {v}" for k, v in self.counts.items() if v) or "nothing"
        return f"{self.words:,} words, {self.density:.1f} concrete details per 100 words ({found})"


def _text(value, where: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise BlueprintError(f"{where} must be a string")
    return value.strip()


def parse(data: dict) -> Blueprint:
    """Read a blueprint, refusing anything an author could not write against."""
    if not isinstance(data, dict):
        raise BlueprintError("blueprint.json must be an object")
    book = _text(data.get("book"), "book")
    if not book:
        raise BlueprintError("blueprint.json needs a 'book' title")

    raw_chapters = data.get("chapters")
    if not isinstance(raw_chapters, list) or not raw_chapters:
        raise BlueprintError("'chapters' must be a non-empty list")

    chapters: list[ChapterPlan] = []
    seen: set[str] = set()
    for index, item in enumerate(raw_chapters, start=1):
        where = f"chapters[{index}]"
        if not isinstance(item, dict):
            raise BlueprintError(f"{where} must be an object")
        title = _text(item.get("title"), f"{where}.title")
        if not title:
            # A blank chapter is an unfilled template slot, not an error. It is
            # skipped rather than invented, so the budget stays honest.
            continue
        if title.lower() in seen:
            raise BlueprintError(f"duplicate chapter title {title!r}")
        seen.add(title.lower())
        promise = _text(item.get("promise"), f"{where}.promise")
        if not promise:
            raise BlueprintError(
                f"{where} ({title!r}) needs a 'promise': one sentence on what it delivers"
            )

        raw_sections = item.get("sections")
        if not isinstance(raw_sections, list) or not raw_sections:
            raise BlueprintError(
                f"{where} ({title!r}) needs at least one section, or it has no budget"
            )
        sections: list[Section] = []
        for s_index, raw in enumerate(raw_sections, start=1):
            s_where = f"{where}.sections[{s_index}]"
            if not isinstance(raw, dict):
                raise BlueprintError(f"{s_where} must be an object")
            s_title = _text(raw.get("title"), f"{s_where}.title")
            words = raw.get("words", MIN_WORDS)
            if not isinstance(words, int):
                raise BlueprintError(f"{s_where}.words must be a whole number")
            if not MIN_WORDS <= words <= MAX_WORDS:
                raise BlueprintError(
                    f"{s_where} ({s_title!r}) budgets {words} words; keep sections "
                    f"between {MIN_WORDS} and {MAX_WORDS}"
                )
            questions = raw.get("questions") or []
            if not isinstance(questions, list):
                raise BlueprintError(f"{s_where}.questions must be a list")
            checked = [_text(q, f"{s_where}.questions") for q in questions]
            sections.append(
                Section(
                    title=s_title,
                    words=words,
                    purpose=_text(raw.get("purpose"), f"{s_where}.purpose"),
                    questions=[q for q in checked if q],
                    facts=[_text(f, f"{s_where}.facts") for f in (raw.get("facts") or []) if _text(f, "")],
                )
            )
        chapters.append(
            ChapterPlan(
                number=index,
                title=title,
                promise=promise,
                sections=sections,
            )
        )

    return Blueprint(
        book=book,
        premise=_text(data.get("premise"), "premise"),
        reader=_text(data.get("reader"), "reader"),
        transformation=_text(data.get("transformation"), "transformation"),
        chapters=chapters,
    )


def load(path) -> Blueprint:
    return parse(json.loads(path.read_text(encoding="utf-8")))


def _paragraphs(chapter) -> list[str]:
    from .manuscript import Box, FigureRef

    texts: list[str] = []
    for block in chapter.blocks:
        if isinstance(block, str):
            texts.append(block)
        elif isinstance(block, tuple):
            _, value = block
            if isinstance(value, str):
                texts.append(value)
            elif isinstance(value, list):
                texts.extend(str(item) for item in value)
        elif isinstance(block, Box):
            texts.append(block.text)
        elif isinstance(block, FigureRef):
            continue
    return [text for text in texts if text.strip()]


def harvest(document) -> list[Harvest]:
    """Count concrete material in what has been written, chapter by chapter."""
    results: list[Harvest] = []
    for chapter in document.chapters:
        paragraphs = _paragraphs(chapter)
        text = "\n".join(paragraphs)
        counts = {
            kind: len(pattern.findall(text)) for kind, pattern in CONCRETE_PATTERNS
        }
        results.append(
            Harvest(
                chapter=chapter.title,
                words=chapter.word_count,
                counts=counts,
                paragraphs=len(paragraphs),
            )
        )
    return results


def thin_chapters(blueprint: Blueprint, document) -> list[tuple[ChapterPlan, int]]:
    """Planned chapters whose written words fall short of their budget."""
    written = {chapter.title.lower(): chapter.word_count for chapter in document.chapters}
    thin: list[tuple[ChapterPlan, int]] = []
    for plan in blueprint.chapters:
        actual = written.get(plan.title.lower(), 0)
        if actual < plan.budget * 0.6:
            thin.append((plan, actual))
    return thin


def _question_groups(plan: ChapterPlan, harvests: dict[str, Harvest]) -> list[str]:
    """Which groups a chapter needs, from what its blueprint and draft lack."""
    groups: list[str] = []
    written = harvests.get(plan.title.lower())
    if written is None or written.concrete_total < 5:
        groups.append("specifics")
    if all(len(section.questions) == 0 for section in plan.sections):
        groups.append("method")
    if written is not None and not written.counts.get("number"):
        groups.append("limits")
    if not plan.sections or any(not section.purpose for section in plan.sections):
        groups.append("reader")
    return groups or ["specifics"]


def interview(blueprint: Blueprint, document=None) -> str:
    """The interview sheet: author's own questions first, then the gaps.

    The author's questions are kept in the order they wrote them, because they
    thought about their own book before the toolkit did.
    """
    harvests = {}
    lines: list[str] = [f"Interview sheet — {blueprint.book}", "=" * (18 + len(blueprint.book)), ""]

    if blueprint.premise:
        lines += [f"Premise: {blueprint.premise}", ""]
    if blueprint.reader:
        lines += [f"Reader:  {blueprint.reader}", ""]
    if blueprint.transformation:
        lines += [f"Change:  {blueprint.transformation}", ""]

    if document is not None:
        harvests = {h.chapter.lower(): h for h in harvest(document)}

    for plan in blueprint.chapters:
        lines.append(f"Chapter {plan.number}. {plan.title}  ({plan.budget} words budget)")
        lines.append(f"  Promise: {plan.promise}")
        for section in plan.sections:
            lines.append(f"    · {section.title} — {section.words} words")
            if section.purpose:
                lines.append(f"        why: {section.purpose}")
            for question in section.questions:
                lines.append(f"        Q: {question}")
            for fact in section.facts:
                lines.append(f"        fact to include: {fact}")
        for group in _question_groups(plan, harvests):
            lines.append(f"  Ask the author ({group}):")
            for question in QUESTION_BANK[group]:
                lines.append(f"    - {question}")
        written = harvests.get(plan.title.lower())
        if written is not None:
            lines.append(f"  Draft status: {written.summary()}")
            if written.missing:
                lines.append(f"  Missing: {', '.join(written.missing)}")
        else:
            lines.append("  Draft status: not written yet")
        lines.append("")

    lines.append(
        "Write the answers in your own words into drafts/. The questions are there"
    )
    lines.append("to make the material easier to remember, not to supply it.")
    return "\n".join(lines) + "\n"


def coverage(blueprint: Blueprint, document) -> tuple[int, list[str]]:
    """How much of the blueprint exists in the manuscript, and what is missing."""
    written = {chapter.title.lower(): chapter.word_count for chapter in document.chapters}
    present = 0
    gaps: list[str] = []
    for plan in blueprint.chapters:
        actual = written.get(plan.title.lower(), 0)
        if actual == 0:
            gaps.append(f"chapter {plan.number} {plan.title!r} is not in the manuscript")
        elif actual < plan.budget * 0.6:
            gaps.append(
                f"chapter {plan.number} {plan.title!r} has {actual} of {plan.budget} "
                f"budgeted words"
            )
        else:
            present += 1
    return present, gaps


def template(book: str = "your book") -> dict:
    """A blueprint skeleton with the budget rules already satisfied."""
    return {
        "book": book,
        "premise": "",
        "reader": "",
        "transformation": "",
        "chapters": [
            {
                "title": "",
                "promise": "",
                "sections": [
                    {
                        "title": "",
                        "words": 400,
                        "purpose": "",
                        "questions": [""],
                        "facts": [],
                    }
                ],
            }
        ],
    }


def markdown(plan, document=None) -> str:
    lines = [f"# Blueprint — {plan.book}", ""]
    for label, value in (
        ("Premise", plan.premise),
        ("Reader", plan.reader),
        ("Transformation", plan.transformation),
    ):
        if value:
            lines += [f"**{label}:** {value}", ""]
    lines += [f"**Budget:** {len(plan.chapters)} chapters, {plan.budget:,} words", ""]
    if document is not None:
        present, gaps = coverage(plan, document)
        lines += [
            f"**Coverage:** {present} of {len(plan.chapters)} chapters at 60% of budget or more",
            "",
        ]
        if gaps:
            lines += [f"- {gap}" for gap in gaps]
            lines += [""]
    for chapter in plan.chapters:
        lines += [f"## {chapter.number}. {chapter.title}", ""]
        lines += [f"*Promise:* {chapter.promise}", ""]
        lines += [f"Budget: {chapter.budget} words", ""]
        lines += ["| Section | Words | Purpose |", "| --- | --- | --- |"]
        for section in chapter.sections:
            lines.append(
                f"| {section.title} | {section.words} | {section.purpose.replace('|', '/')} |"
            )
        lines += [""]
        questions = [q for s in chapter.sections for q in s.questions]
        if questions:
            lines += ["**Questions for the author**", ""]
            lines += [f"- {q}" for q in questions]
            lines += [""]
        facts = [f for s in chapter.sections for f in s.facts]
        if facts:
            lines += ["**Material the chapter must contain**", ""]
            lines += [f"- {f}" for f in facts]
            lines += [""]
    return "\n".join(lines)
