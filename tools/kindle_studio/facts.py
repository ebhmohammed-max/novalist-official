"""Fact ledger: every checkable claim, and what backs it.

This is the file that keeps "Accuracy and sourcing" from being a self-reported
checkbox. A reader can check a number, a date, a price, a quantity and a name;
what they cannot check is assurance. So the ledger extracts those things from
the manuscript, demands a basis for each one, and reports what is unbacked.

The rule is deliberately blunt:

    A checkable claim with no basis is UNVERIFIED and blocks the build.

Nothing here decides whether a claim is *true*. It records whether the author
can say where it came from, when it was checked, and what it applies to. A book
full of UNVERIFIED numbers is not necessarily wrong; it is uncheckable, and
that is the state a reviewer finds it in.

Three kinds of entry, so the ledger is not all-or-nothing:

    claim     a number, date, price or quantity found in the manuscript
    name      a person, product or place that is presented as fact
    citation  a work the book relies on, with its own source
"""

from __future__ import annotations

import csv
import datetime
import io
import re
from dataclasses import dataclass, field

BASIS_OK = ("source", "measured", "witnessed", "derived")
BASIS_LABELS = {
    "source": "you read it somewhere and can name where",
    "measured": "you measured or counted it yourself",
    "witnessed": "you saw it happen",
    "derived": "it follows arithmetically from other claims in this book",
}
UNVERIFIED = "unverified"

# A date the ledger can be held to. "soon", "last year" and "TBC" all used to
# pass as a check date, which let a row look dated while saying nothing.
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# References that point at nothing. A row marked `source` with "see above" in
# the reference column has a source the way a blank page has a citation.
EMPTY_REFERENCES = {
    "see above",
    "see below",
    "same",
    "as above",
    "ibid",
    "ibid.",
    "n/a",
    "na",
    "none",
    "tbc",
    "tbd",
    "?",
    "-",
}

LEDGER_COLUMNS = (
    "id",
    "claim",
    "chapter",
    "kind",
    "basis",
    "reference",
    "checked",
    "applies_to",
    "note",
)

# What a reader can check. Deliberately narrow: each pattern targets a claim
# that is cheap to state and expensive to be wrong about.
CLAIM_PATTERNS = (
    ("money", re.compile(r"[$£€]\s?\d[\d,]*(?:\.\d+)?")),
    # "%" is not a word character, so a trailing \b never matches "12%.".
    ("percentage", re.compile(r"\b\d[\d,]*(?:\.\d+)?\s?(?:%|percent\b)", re.IGNORECASE)),
    ("date", re.compile(r"\b(?:19|20)\d{2}\b|\b\d{1,2}\s(?:January|February|March|April|May|June|July|August|September|October|November|December)\b")),
    (
        "quantity",
        re.compile(
            r"\b\d[\d,]*(?:\.\d+)?\s?-?\s?"
            # Abbreviations matter as much as words: a recipe says "18 min",
            # not "18 minutes", and a claim nobody is asked about is a claim
            # nobody checks.
            r"(?:million|billion|thousand|percent\b|%|hours?|hrs?|minutes?|mins?|seconds?|secs?"
            r"|days?|weeks?|months?|years?|people|users|customers|copies|readers)\b",
            re.IGNORECASE,
        ),
    ),
    ("measure", re.compile(r"\b\d[\d,]*(?:\.\d+)?\s?-?\s?(?:inches?|cm|mm|kg|kgs|grams?|lb|lbs|pounds?|oz|ml|litres?|liters?|feet|ft|metres?|meters?|degrees?|°C|°F)\b", re.IGNORECASE)),
)

# A bare number with no unit is usually a step number, not a claim, so it is
# only treated as one when it is written out in words or given a unit above.

STOPWORDS = {
    "the", "and", "but", "for", "with", "this", "that", "these", "those", "from",
    "they", "their", "there", "then", "when", "what", "which", "who", "why", "how",
    "you", "your", "she", "her", "him", "his", "its", "our", "not", "are", "was",
    "were", "have", "has", "had", "will", "would", "can", "could", "should", "may",
    "might", "must", "one", "two", "three", "first", "second", "third", "after",
    "before", "because", "while", "about", "just", "only", "also", "very", "more",
    "most", "some", "any", "all", "each", "every", "both", "much", "many", "such",
    "than", "into", "over", "under", "between", "through", "during", "without",
    "chapter", "book", "note", "try", "step",
}

# Words that can sit between a full stop and the next sentence-start capital
# without making that capital a name: "Then Ada arrived" keeps Ada.
LEAD_IN_WORDS = {
    "the", "a", "an", "then", "and", "but", "so", "yet", "or", "when", "while",
    "after", "before", "if", "because", "however", "instead", "next", "now",
    "later", "first", "finally", "still", "even", "once", "until", "though",
}

NAME_PATTERN = re.compile(r"\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})*\b")


class FactError(ValueError):
    """A ledger row that cannot be read as written."""


@dataclass
class Row:
    id: str
    claim: str
    chapter: str = ""
    kind: str = "claim"  # claim | name | citation
    basis: str = ""
    reference: str = ""
    checked: str = ""
    applies_to: str = ""
    note: str = ""
    line: int = 0

    @property
    def backed(self) -> bool:
        return self.basis in BASIS_OK

    @property
    def reference_required(self) -> bool:
        """A derived claim points at other rows; every other basis needs a source."""
        return self.basis in {"source", "witnessed", "measured", "derived"}

    @property
    def reference_is_empty_phrase(self) -> bool:
        """The reference column is filled in, but with something that names nothing."""
        return normalize(self.reference) in EMPTY_REFERENCES

    @property
    def date_invalid(self) -> bool:
        return bool(self.checked) and not DATE_RE.match(self.checked)


@dataclass
class Claim:
    """A checkable thing found in the manuscript that may have no ledger row."""

    text: str
    kind: str
    chapter: str
    line: int

    def key(self) -> str:
        return normalize(self.text)


def normalize(text: str) -> str:
    """Compare claims by their digits and words, not their spacing."""
    return re.sub(r"\s+", " ", text.strip().lower())


def _paragraphs(chapter) -> list[str]:
    from .manuscript import Box, Table

    texts: list[str] = []
    for block in chapter.blocks:
        if isinstance(block, str):
            texts.append(block)
        elif isinstance(block, tuple):
            kind, value = block
            if isinstance(value, str):
                texts.append(value)
            elif isinstance(value, list):
                texts.extend(str(item) for item in value)
            elif isinstance(value, Table):
                texts.extend(" | ".join(row) for row in value.rows)
        elif isinstance(block, Box):
            texts.append(block.text)
    return [text for text in texts if text.strip()]


def claims_in(document) -> list[Claim]:
    """Every checkable claim in the manuscript, in reading order."""
    found: list[Claim] = []
    for chapter in document.chapters:
        line = 0
        for paragraph in _paragraphs(chapter):
            line += 1
            for kind, pattern in CLAIM_PATTERNS:
                for match in pattern.finditer(paragraph):
                    found.append(
                        Claim(
                            text=match.group(0).strip(),
                            kind=kind,
                            chapter=chapter.title,
                            line=line,
                        )
                    )
    return found


def names_in(document, limit: int = 200) -> list[Claim]:
    """Capitalised names presented as fact, with sentence starts excluded."""
    found: list[Claim] = []
    seen: set[str] = set()
    for chapter in document.chapters:
        line = 0
        for paragraph in _paragraphs(chapter):
            line += 1
            for match in NAME_PATTERN.finditer(paragraph):
                # A capital opens a sentence when it is the paragraph's first
                # word, when it follows a full stop, or when only joining words
                # sit between it and that stop. "Then Ada arrived" keeps Ada.
                before = paragraph[: match.start()].rstrip()
                if not before or before[-1] == ":":
                    continue
                tail = before
                for mark in (". ", "! ", "? "):
                    if mark in tail:
                        tail = tail.rsplit(mark, 1)[-1]
                if all(word.lower() in LEAD_IN_WORDS for word in tail.split()):
                    continue

                name = match.group(0)
                # "Then Ada" is one regex hit: strip leading joining words so
                # the name that survives is Ada, not the sentence opener.
                words = name.split()
                while len(words) > 1 and words[0].lower() in LEAD_IN_WORDS:
                    words.pop(0)
                name = " ".join(words)
                if name.lower() in STOPWORDS or name in seen:
                    continue
                seen.add(name)
                found.append(
                    Claim(text=name, kind="name", chapter=chapter.title, line=line)
                )
                if len(found) >= limit:
                    return found
    return found


def parse(text: str) -> list[Row]:
    """Read provenance-style CSV rows, validating the basis vocabulary."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise FactError("the fact ledger is empty")
    missing = [c for c in ("claim", "basis") if c not in reader.fieldnames]
    if missing:
        raise FactError(f"the fact ledger is missing column(s): {', '.join(missing)}")

    rows: list[Row] = []
    seen: set[str] = set()
    for index, raw in enumerate(reader, start=2):
        claim = (raw.get("claim") or "").strip()
        if not claim:
            continue
        basis = (raw.get("basis") or "").strip().lower()
        if basis and basis not in BASIS_OK:
            raise FactError(
                f"row {index}: basis is {basis!r}; use one of {', '.join(BASIS_OK)}"
            )
        ident = (raw.get("id") or "").strip() or f"F{len(rows) + 1:03d}"
        if ident in seen:
            raise FactError(f"row {index}: duplicate id {ident!r}")
        seen.add(ident)
        rows.append(
            Row(
                id=ident,
                claim=claim,
                chapter=(raw.get("chapter") or "").strip(),
                kind=(raw.get("kind") or "claim").strip().lower() or "claim",
                basis=basis,
                reference=(raw.get("reference") or "").strip(),
                checked=(raw.get("checked") or "").strip(),
                applies_to=(raw.get("applies_to") or "").strip(),
                note=(raw.get("note") or "").strip(),
                line=index,
            )
        )
    return rows


class Ledger:
    """Rows plus the manuscript they describe."""

    def __init__(self, rows: list[Row], claims: list[Claim], names: list[Claim]):
        self.rows = rows
        self.claims = claims
        self.names = names

    # ── lookups ────────────────────────────────────────────────────────────

    def row_for(self, claim: Claim) -> Row | None:
        """Match a found claim to its row, by normalized text or containment."""
        key = claim.key()
        for row in self.rows:
            row_key = normalize(row.claim)
            if row_key == key:
                return row
            if len(key) >= 3 and (key in row_key or row_key in key):
                return row
        return None

    # ── findings ───────────────────────────────────────────────────────────

    @property
    def unbacked(self) -> list[Row]:
        return [row for row in self.rows if not row.backed]

    @property
    def unsourced(self) -> list[Row]:
        """Backed claims that do not actually say where they came from."""
        return [
            row
            for row in self.rows
            if row.backed and row.basis != "derived" and not row.reference
        ]

    @property
    def undated(self) -> list[Row]:
        return [row for row in self.rows if row.basis == "source" and not row.checked]

    @property
    def placeholder_sources(self) -> list[Row]:
        """Rows whose reference is a phrase that points at nothing in particular."""
        return [row for row in self.rows if row.backed and row.reference_is_empty_phrase]

    @property
    def bad_dates(self) -> list[Row]:
        """Rows whose check date is not a date, or is in the future.

        A check performed in 2099 has not happened yet. The ledger is the one
        place that can notice, and it used to report "every claim has a date"
        for a column reading "soon".
        """
        today = datetime.date.today().isoformat()
        return [
            row
            for row in self.rows
            if row.date_invalid or (DATE_RE.match(row.checked) and row.checked > today)
        ]

    @property
    def misd(self) -> list[Row]:
        """Rows with a check date that cannot be read as a date."""
        return [row for row in self.rows if row.date_invalid]

    @property
    def unmatched_rows(self) -> list[Row]:
        """Rows describing text that is no longer in the manuscript."""
        keys = {claim.key() for claim in self.claims}
        names = {claim.key() for claim in self.names}
        missing: list[Row] = []
        for row in self.rows:
            key = normalize(row.claim)
            if key in keys or key in names:
                continue
            if any(key in k or k in key for k in keys | names):
                continue
            missing.append(row)
        return missing

    @property
    def unlogged(self) -> list[Claim]:
        """Checkable claims in the manuscript with no row at all.

        Numbers found as part of a longer backed claim count as logged, because
        the author has already vouched for the sentence they sit in.
        """
        missing: list[Claim] = []
        keys = [normalize(row.claim) for row in self.rows]
        for claim in self.claims:
            key = claim.key()
            if any(key == k or key in k or k in key for k in keys):
                continue
            missing.append(claim)
        return missing

    def blocking(self) -> list[str]:
        problems: list[str] = []
        for row in self.unbacked:
            problems.append(f"{row.id}: {row.claim!r} has no basis")
        for row in self.unsourced:
            problems.append(
                f"{row.id}: {row.claim!r} is marked {row.basis} but names no reference"
            )
        for row in self.placeholder_sources:
            problems.append(
                f"{row.id}: {row.claim!r} says its reference is {row.reference!r}, "
                "which names no source"
            )
        for row in self.undated:
            problems.append(f"{row.id}: {row.claim!r} has no check date")
        for row in self.bad_dates:
            if DATE_RE.match(row.checked):
                problems.append(
                    f"{row.id}: {row.claim!r} is dated {row.checked!r}, which has "
                    "not happened yet; a check you have not made is not a check"
                )
            else:
                problems.append(
                    f"{row.id}: {row.claim!r} was checked on {row.checked!r}; a "
                    "check date must be written YYYY-MM-DD"
                )
        for claim in self.unlogged:
            problems.append(
                f"unlogged {claim.kind} in {claim.chapter!r}: {claim.text!r}"
            )
        return problems

    @property
    def clean(self) -> bool:
        return not self.blocking()

    def summary(self) -> str:
        backed = len(self.rows) - len(self.unbacked)
        return (
            f"{len(self.rows)} ledger row(s), {backed} backed, "
            f"{len(self.unbacked)} unverified, {len(self.unlogged)} unlogged claim(s)"
        )


def audit(document, rows: list[Row]) -> Ledger:
    return Ledger(rows, claims_in(document), names_in(document))


def template(document=None) -> str:
    """A ledger with a row per claim found in the manuscript, basis left blank."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(LEDGER_COLUMNS)
    if document is None:
        writer.writerow(["F001", "", "", "claim", "", "", "", "", ""])
        return buffer.getvalue()
    number = 0
    for claim in claims_in(document):
        number += 1
        writer.writerow(
            [
                f"F{number:03d}",
                claim.text,
                claim.chapter,
                claim.kind,
                "",
                "",
                "",
                "",
                "",
            ]
        )
    if not number:
        writer.writerow(["F001", "", "", "claim", "", "", "", "", ""])
    return buffer.getvalue()


def render(ledger: Ledger) -> str:
    """Console readout, worst first: what cannot be checked comes before what can."""
    lines = [f"Fact ledger: {ledger.summary()}", "-" * (len(ledger.summary()) + 14)]
    if ledger.clean:
        lines.append("  Every checkable claim has a basis, a reference and a date.")
        return "\n".join(lines) + "\n"

    if ledger.unbacked:
        lines.append("")
        lines.append("No basis recorded (these block the build)")
        for row in ledger.unbacked:
            lines.append(f"  {row.id}  {row.claim!r}  [{row.chapter or 'no chapter'}]")
    if ledger.unsourced:
        lines.append("")
        lines.append("Basis claimed but no reference given")
        for row in ledger.unsourced:
            lines.append(f"  {row.id}  {row.claim!r}  ({row.basis})")
    if ledger.undated:
        lines.append("")
        lines.append("Sourced but never dated")
        for row in ledger.undated:
            lines.append(f"  {row.id}  {row.claim!r}")
    if ledger.unlogged:
        lines.append("")
        lines.append("In the manuscript but not in the ledger")
        for claim in ledger.unlogged:
            lines.append(f"  {claim.kind:<8} {claim.text!r}  [{claim.chapter}]")
    if ledger.unmatched_rows:
        lines.append("")
        lines.append("In the ledger but no longer in the manuscript")
        for row in ledger.unmatched_rows:
            lines.append(f"  {row.id}  {row.claim!r}")
    lines.append("")
    lines.append("Basis is one of:")
    for basis, meaning in BASIS_LABELS.items():
        lines.append(f"  {basis:<10} {meaning}")
    return "\n".join(lines) + "\n"
