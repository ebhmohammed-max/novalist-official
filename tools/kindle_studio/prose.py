"""Prose measurements a machine can make honestly.

Everything here counts things: syllables, sentence lengths, repeated openers,
phrases a reader has read a thousand times. None of it judges whether the
argument is good, and none of it rewrites a sentence. The output is a list of
places to look, with the numbers that sent you there.

The phrase lists are deliberately small and specific. A linter that flags every
adverb trains you to ignore it; one that flags "in today's fast-paced world"
does not.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

VOWELS = "aeiouy"

# Flesch and Flesch-Kincaid were fitted to English school texts. The vowel-group
# syllable counter below is an English approximation too: it has no idea that
# "Spülmaschinenbeladungsstrategie" is one word with eleven syllables, or that
# "créées" is two. The numbers are still worth reporting in another language as
# *relative* evidence — a chapter that is harder than its neighbours usually is —
# but the 7-to-9 band is an English target and is not a verdict on a German or
# Spanish manuscript.
ENGLISH = {"en", "en-gb", "en-us", "en-au", "en-ca", "eng", "english"}
BAND = (7.0, 9.0)

# Phrases that read as filler to a reader and as a tell to an editor. Kept to
# constructions that are almost never the best wording, not merely common ones.
GENERIC_PHRASES = (
    "in today's fast-paced world",
    "in today's world",
    "in this day and age",
    "at the end of the day",
    "when it comes to",
    "it is important to note",
    "it's important to note",
    "it is worth noting",
    "it's worth noting",
    "needless to say",
    "in order to",
    "the fact of the matter",
    "a testament to",
    "delve into",
    "dive deep",
    "navigate the landscape",
    "unlock the potential",
    "unlock the secrets",
    "game changer",
    "game-changer",
    "take it to the next level",
    "think outside the box",
    "the key to success",
    "in conclusion",
    "look no further",
    "whether you are a",
    "in the realm of",
    "ever-evolving",
    "ever-changing",
    "rich tapestry",
    "double-edged sword",
    "paradigm shift",
    "synergy",
    "leverage the power",
)

# Constructions that flatten a sentence into a template.
CRUTCH_PATTERNS = (
    (re.compile(r"\bnot just\b[^.]{0,60}?\bbut\b", re.IGNORECASE), "not just X but Y"),
    (re.compile(r"\bnot only\b[^.]{0,60}?\bbut also\b", re.IGNORECASE), "not only X but also Y"),
    (re.compile(r"\bisn't just\b[^.]{0,60}?\bit'?s\b", re.IGNORECASE), "isn't just X, it's Y"),
    (re.compile(r"\bmore than just\b", re.IGNORECASE), "more than just"),
    (re.compile(r"\bthis is where\b[^.]{0,40}\bcomes in\b", re.IGNORECASE), "this is where X comes in"),
    (re.compile(r"\bthe (?:secret|key) is\b", re.IGNORECASE), "the secret/key is"),
)

ABBREVIATIONS = ("mr", "mrs", "ms", "dr", "prof", "st", "vs", "etc", "e.g", "i.e", "fig", "no", "approx")

CLOSERS = "\"')\]\u00bb\u201d\u2019"
# Split on the whitespace after terminal punctuation, allowing a closing quote
# or bracket to sit between the two. Only whitespace is consumed, so quotes
# stay attached to the sentence they close.
SENTENCE_SPLIT = re.compile(rf"(?<=[.!?])\s+|(?<=[.!?][{CLOSERS}])\s+")
WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")


@dataclass
class Finding:
    code: str
    count: int
    message: str
    examples: list[str] = field(default_factory=list)


@dataclass
class ChapterStats:
    title: str
    words: int
    sentences: int
    paragraphs: int
    avg_sentence: float
    long_sentences: int
    grade: float
    ease: float


@dataclass
class ProseReport:
    chapters: list[ChapterStats]
    findings: list[Finding]
    words: int
    sentences: int
    grade: float
    ease: float
    long_ratio: float
    # A Flesch grade is only meaningful against English (or close) text; below
    # that threshold the scorecards stop treating the band as a fault.
    language: str = "en"

    @property
    def english(self) -> bool:
        """Whether the 7-9 band means what it says for this manuscript."""
        return _is_measurable(self.language)

    @property
    def worst_grade(self) -> float:
        return max((c.grade for c in self.chapters), default=0.0)

    def summary(self) -> str:
        line = (
            f"{self.words:,} words, {self.sentences:,} sentences, "
            f"grade {self.grade:.1f}, ease {self.ease:.0f}, "
            f"{self.long_ratio:.0%} of sentences over 28 words"
        )
        if not self.english:
            line += (
                f"\nThe grade and ease figures are Flesch scores, which were fitted to "
                f"English. For a manuscript in '{self.language}' the syllable count is an "
                "approximation, so read them as a comparison between chapters, not as "
                "a reading age."
            )
        return line


def syllables(word: str) -> int:
    """A vowel-group count, which is the standard approximation for Flesch."""
    word = word.lower().strip("'")
    if not word:
        return 0
    count = 0
    previous_was_vowel = False
    for char in word:
        is_vowel = char in VOWELS
        if is_vowel and not previous_was_vowel:
            count += 1
        previous_was_vowel = is_vowel
    if word.endswith("e") and count > 1 and not word.endswith(("le", "ee", "ye")):
        count -= 1
    return max(1, count)


# A dot between two digits is a decimal, a time or an ordinal, never a stop:
# German writes 18.30 Uhr, French writes 3,5 (and English 3.5), Spanish writes
# 1.000 for a thousand. Split there and every numeric sentence becomes two.
NUMERIC_DOT = re.compile(r"(?<=\d)\.(?=\d)")

# A closing guillemet, quote or bracket that opens a sentence after a split.
ORPHAN_CLOSER = re.compile(rf"^(?:[{CLOSERS}]+)\s+")


def sentences(text: str) -> list[str]:
    """Split into sentences, protected against the usual false stops."""
    guarded = NUMERIC_DOT.sub("\u2024", text)
    for abbreviation in ABBREVIATIONS:
        guarded = re.sub(
            rf"\b({re.escape(abbreviation)})\.", rf"\1<STOP>", guarded, flags=re.IGNORECASE
        )
    guarded = guarded.replace("<STOP>", "\u2024")
    parts = [part.strip() for part in SENTENCE_SPLIT.split(guarded)]
    # French and German put the closing guillemet after the stop: « c'est fini. »
    # The split leaves `»` at the head of the next piece, which then counts as a
    # sentence of its own. Give it back to the sentence it closes.
    merged: list[str] = []
    for part in parts:
        if merged and ORPHAN_CLOSER.match(part) and len(part) > 1:
            closer = ORPHAN_CLOSER.match(part).group(0).strip()
            merged[-1] = merged[-1] + closer
            rest = part[len(ORPHAN_CLOSER.match(part).group(0)) :]
            if rest.strip():
                merged.append(rest.strip())
        else:
            merged.append(part)
    return [
        part.replace("\u2024", ".") for part in merged if part and WORD.search(part)
    ]


def flesch(count_words: int, count_sentences: int, count_syllables: int) -> tuple[float, float]:
    """Reading ease (0-100) and Flesch-Kincaid grade for a whole text."""
    if not count_words or not count_sentences:
        return 0.0, 0.0
    ease = 206.835 - 1.015 * (count_words / count_sentences) - 84.6 * (count_syllables / count_words)
    grade = 0.39 * (count_words / count_sentences) + 11.8 * (count_syllables / count_words) - 15.59
    return round(ease, 1), round(grade, 1)


def _is_measurable(language: str) -> bool:
    """True when Flesch is a calibrated measure for this language.

    Only English is. Everything else is reported with a caveat rather than a
    pass, because a number that looks authoritative and is not is worse than
    no number: it invites a decision on false evidence.
    """
    tag = (language or "en").strip().lower()
    return tag in ENGLISH or tag.split("-")[0] in ENGLISH


def analyse(document, long_sentence=28, wall_of_text=140, language: str = "en") -> ProseReport:
    """Measure a parsed manuscript. Advisory only: nothing here blocks a build.

    `language` is the BCP-47 tag from book.json. It does not change the
    arithmetic — the same Flesch formula is applied — it changes what the
    report claims the numbers mean.
    """
    chapters: list[ChapterStats] = []
    findings: list[Finding] = []

    all_words = 0
    all_sentences = 0
    all_syllables = 0
    long_total = 0

    generic_hits: dict[str, list[str]] = {}
    crutch_hits: dict[str, list[str]] = {}
    openers: dict[str, int] = {}
    long_examples: list[str] = []
    wall_examples: list[str] = []
    adverb_count = 0
    em_dashes = 0

    for chapter in document.chapters:
        text = _chapter_text(chapter)
        # The filler pass sees code; the readability arithmetic does not.
        filler_text = _chapter_text(chapter, include_code=True)
        chapter_sentences = sentences(text)
        words = WORD.findall(text)
        syllables_total = sum(syllables(word) for word in words)

        long_count = 0
        for sentence in chapter_sentences:
            length = len(WORD.findall(sentence))
            if length > long_sentence:
                long_count += 1
                if len(long_examples) < 4:
                    long_examples.append(_excerpt(sentence))
            opener = " ".join(WORD.findall(sentence)[:2]).lower()
            if opener:
                openers[opener] = openers.get(opener, 0) + 1

        for paragraph in _paragraphs(chapter):
            if len(WORD.findall(paragraph)) > wall_of_text and len(wall_examples) < 3:
                wall_examples.append(_excerpt(paragraph))

        filler_lower = filler_text.lower()
        for phrase in GENERIC_PHRASES:
            if phrase in filler_lower:
                generic_hits.setdefault(phrase, []).append(chapter.title)

        for pattern, label in CRUTCH_PATTERNS:
            for match in pattern.finditer(filler_text):
                crutch_hits.setdefault(label, []).append(_excerpt(match.group(0)))

        for word in words:
            if word.lower().endswith("ly") and len(word) > 4:
                adverb_count += 1
        em_dashes += text.count("\u2014") + text.count(" - ")

        ease, grade = flesch(len(words), len(chapter_sentences), syllables_total)
        chapters.append(
            ChapterStats(
                title=chapter.title,
                words=len(words),
                sentences=len(chapter_sentences),
                paragraphs=len(_paragraphs(chapter)),
                avg_sentence=round(len(words) / len(chapter_sentences), 1) if chapter_sentences else 0.0,
                long_sentences=long_count,
                grade=grade,
                ease=ease,
            )
        )
        all_words += len(words)
        all_sentences += len(chapter_sentences)
        all_syllables += syllables_total
        long_total += long_count

    ease, grade = flesch(all_words, all_sentences, all_syllables)
    long_ratio = long_total / all_sentences if all_sentences else 0.0

    if generic_hits:
        findings.append(
            Finding(
                "prose.generic",
                sum(len(v) for v in generic_hits.values()),
                "stock phrases that read as filler: "
                + ", ".join(f"'{phrase}'" for phrase in sorted(generic_hits)),
                sorted({chapter for chapters_ in generic_hits.values() for chapter in chapters_})[:4],
            )
        )
    if crutch_hits:
        findings.append(
            Finding(
                "prose.crutch",
                sum(len(v) for v in crutch_hits.values()),
                "template constructions: " + ", ".join(sorted(crutch_hits)),
                crutch_hits[sorted(crutch_hits)[0]][:3],
            )
        )
    repeated = {opener: count for opener, count in openers.items() if count >= 4}
    if repeated:
        worst = sorted(repeated.items(), key=lambda item: -item[1])[:4]
        findings.append(
            Finding(
                "prose.repeated-openers",
                sum(repeated.values()),
                "sentences that open with the same two words: "
                + ", ".join(f"'{opener}' x{count}" for opener, count in worst),
                worst and [opener for opener, _ in worst],
            )
        )
    if long_total:
        findings.append(
            Finding(
                "prose.long-sentences",
                long_total,
                f"{long_total} sentences run past {long_sentence} words "
                f"({long_ratio:.0%} of the book)",
                long_examples,
            )
        )
    if wall_examples:
        findings.append(
            Finding(
                "prose.wall-of-text",
                0,
                f"paragraphs over {wall_of_text} words; a phone screen shows about 40",
                wall_examples,
            )
        )
    if all_words:
        adverb_ratio = adverb_count / all_words
        if adverb_ratio > 0.04:
            findings.append(
                Finding(
                    "prose.adverbs",
                    adverb_count,
                    f"{adverb_ratio:.1%} of words are -ly adverbs; a verb usually does the job",
                )
            )
        dash_ratio = em_dashes / all_words * 1000
        if dash_ratio > 3:
            findings.append(
                Finding(
                    "prose.em-dashes",
                    em_dashes,
                    f"{dash_ratio:.1f} em dashes per 1,000 words; readers and editors both notice a habit",
                )
            )
    if grade and (grade > 10.5 or grade < 5.0):
        findings.append(
            Finding(
                "prose.reading-level",
                0,
                (
                    f"reading grade {grade:.1f}; practical non-fiction sits best at 7 to 9"
                    if _is_measurable(language)
                    else (
                        f"reading grade {grade:.1f} by an English formula; treat it as a "
                        "relative measure between chapters, not an absolute level"
                    )
                )
                + (
                    (" (dense)" if grade > 10.5 else " (simpler than the audience expects)")
                    if _is_measurable(language)
                    else ""
                ),
            )
        )

    return ProseReport(
        chapters=chapters,
        findings=findings,
        words=all_words,
        sentences=all_sentences,
        grade=grade,
        ease=ease,
        long_ratio=long_ratio,
        language=language,
    )


def _chapter_text(chapter, include_code: bool = False) -> str:
    """Everything the reader reads in a chapter, as plain sentences.

    `include_code` matters. Code carries filler like any other text — a model's
    clichés turn up in the comments — so the stock-phrase count wants it. But
    the reading grade does not: a `configuration_parameters` argument is one
    enormous "word" to a syllable counter, and including code drove a sample
    chapter from grade 7 to grade 15.3. So the two measurements see different
    text, deliberately.
    """
    parts: list[str] = []
    for block in chapter.blocks:
        if isinstance(block, tuple):
            kind, value = block
            if kind in {"p", "h2", "h3", "quote", "li", "ol"}:
                parts.append(str(value))
            elif kind == "pre" and include_code:
                # A labelled fence stores (code, language); take the code only.
                code = value[0] if isinstance(value, tuple) else value
                parts.append(str(code))
            elif kind == "table":
                for cell in value.header:
                    parts.append(cell)
                for row in value.rows:
                    parts.extend(row)
        elif type(block).__name__ == "Box":
            parts.append(block.text)
    return "\n".join(parts)


def _paragraphs(chapter) -> list[str]:
    return [
        str(block[1])
        for block in chapter.blocks
        if isinstance(block, tuple) and block[0] == "p" and str(block[1]).strip()
    ]


def _excerpt(text: str, limit: int = 64) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "\u2026"


def render(report: ProseReport) -> str:
    lines = ["Prose quality", "=============", report.summary(), ""]
    if report.chapters:
        lines.append("Per chapter")
        lines.append(f"  {'chapter':<34}{'words':>7}{'avg':>6}{'long':>6}{'grade':>7}")
        for chapter in report.chapters:
            title = (chapter.title[:32] + "\u2026") if len(chapter.title) > 33 else chapter.title
            lines.append(
                f"  {title:<34}{chapter.words:>7}{chapter.avg_sentence:>6.1f}"
                f"{chapter.long_sentences:>6}{chapter.grade:>7.1f}"
            )
        lines.append("")
    if not report.findings:
        lines.append("Nothing flagged. That is a measurement, not a verdict.")
        return "\n".join(lines) + "\n"
    for finding in report.findings:
        lines.append(f"  [{finding.code}] {finding.message}")
        for example in finding.examples[:3]:
            if example and example not in finding.message:
                lines.append(f"      \"{example}\"")
    lines.append("")
    lines.append(
        "These are places to look, not edits to make. The words stay yours; "
        "rewrite the ones you agree with."
    )
    return "\n".join(lines) + "\n"
