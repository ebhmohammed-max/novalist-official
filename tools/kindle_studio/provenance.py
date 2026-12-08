"""Provenance log and the KDP disclosure answer sheet.

The log is the book's authorship record: one row per component, who created it,
how, and the disclosure decision that follows from that. The answer sheet is
derived from the log, so the answers written into KDP can never drift from the
record behind them.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

COLUMNS = [
    "component",
    "created_by",
    "how",
    "date",
    "evidence",
    "ai_involvement",
    "disclosure_decision",
]

CREATED_BY = ("author", "human contractor", "deterministic tool", "ai tool")
AI_INVOLVEMENT = (
    "none",
    "ai-assisted: research",
    "ai-assisted: editing suggestions",
    "ai-assisted: brainstorming",
    "ai-generated",
)


@dataclass
class Row:
    component: str
    created_by: str
    how: str
    date: str
    evidence: str
    ai_involvement: str
    disclosure_decision: str


@dataclass
class Provenance:
    rows: list[Row] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def by_kind(self, needle: str) -> list[Row]:
        return [row for row in self.rows if needle in row.component.lower()]

    @property
    def text_rows(self) -> list[Row]:
        return [
            row
            for row in self.rows
            if any(word in row.component.lower() for word in ("chapter", "text", "manuscript", "prose"))
        ]

    @property
    def image_rows(self) -> list[Row]:
        return [
            row
            for row in self.rows
            if any(word in row.component.lower() for word in ("figure", "cover", "image", "art"))
        ]


def load(path: Path) -> Provenance:
    """Read provenance.csv, reporting rather than raising on bad rows."""
    result = Provenance()
    if not path.exists():
        result.errors.append(f"{path} does not exist")
        return result
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in COLUMNS if column not in (reader.fieldnames or [])]
        if missing:
            result.errors.append(f"provenance.csv is missing columns: {', '.join(missing)}")
            return result
        for line_no, raw in enumerate(reader, start=2):
            if not any(str(value or "").strip() for value in raw.values()):
                continue
            row = Row(**{column: str(raw.get(column) or "").strip() for column in COLUMNS})
            if row.created_by not in CREATED_BY:
                result.errors.append(
                    f"line {line_no}: created_by '{row.created_by}' must be one of {', '.join(CREATED_BY)}"
                )
            if row.ai_involvement not in AI_INVOLVEMENT:
                result.errors.append(
                    f"line {line_no}: ai_involvement '{row.ai_involvement}' must be one of {', '.join(AI_INVOLVEMENT)}"
                )
            if not row.disclosure_decision:
                result.errors.append(f"line {line_no}: disclosure_decision is empty")
            result.rows.append(row)
    for row in _contradictions(result.rows):
        result.errors.append(
            f"{row.component}: says {row.ai_involvement!r} in ai_involvement but the "
            f"disclosure decision reads as no AI involvement ({row.disclosure_decision!r}). "
            "One of the two is wrong, and the answer sheet is generated from them."
        )
    if not result.rows:
        result.errors.append("provenance.csv has no filled rows")
    return result


# Phrases a disclosure decision uses when it is asserting no AI involvement.
# A phrase that asserts the author wrote the text. "No disclosure" is NOT one:
# it states the decision, which is the column's job, and a row can honestly say
# "no disclosure: mine, AI used only for spelling". The contradiction is only
# when the decision claims authorship the involvement column denies.
NO_INVOLVEMENT_PHRASES = (
    "no ai involvement",
    "no ai was used",
    "ai not used",
    "no ai used",
    "author-written",
    "written by hand",
    "human-written",
    "written entirely by the author",
    "no ai-generated",
)


def _contradictions(rows: list[Row]) -> list[Row]:
    """Rows that claim no AI in one column and AI assistance in another.

    A decision is the author's to write, so this does not overwrite it. It is
    reported, because the two columns are read by different people: the log by
    an auditor, the answer sheet by the KDP form.
    """
    out: list[Row] = []
    for row in rows:
        decision = row.disclosure_decision.lower()
        says_none = any(phrase in decision for phrase in NO_INVOLVEMENT_PHRASES)
        if says_none and row.ai_involvement not in ("none", ""):
            out.append(row)
    return out


def answer_sheet(provenance: Provenance) -> dict[str, tuple[str, str]]:
    """Derive KDP's three AI questions from the log.

    Returns {question_key: (answer, reason)}. KDP asks whether the book contains
    AI-generated text, images, and translations.
    """

    def decide(rows: list[Row], label: str) -> tuple[str, str]:
        if not rows:
            # "No" would be an answer, and there is nothing behind it. KDP does
            # not accept an unanswered question, and neither does this sheet.
            return (
                "",
                f"No {label} components are logged. KDP asks this question and will "
                "not accept a blank; add a row to provenance.csv for every component, "
                "then answer from what the log says.",
            )
        undeclared = [row for row in rows if not row.disclosure_decision.strip()]
        if undeclared:
            return (
                "",
                f"{len(undeclared)} of {len(rows)} {label} components have no "
                "disclosure_decision. The answer cannot be derived until each one says "
                "what it is and why.",
            )
        generated = [row for row in rows if row.ai_involvement == "ai-generated"]
        if generated:
            names = ", ".join(row.component for row in generated[:4])
            return (
                "Yes",
                f"{len(generated)} of {len(rows)} {label} components are logged as "
                f"AI-generated ({names}). KDP requires these to be disclosed even if "
                "heavily edited.",
            )
        assisted = [row for row in rows if row.ai_involvement != "none"]
        if assisted:
            names = ", ".join(row.component for row in assisted[:4])
            contradiction = _contradictions(rows)
            note = (
                f" {len(contradiction)} row(s) state no AI involvement in the decision "
                "while the involvement column says otherwise; check they are not "
                "claiming AI assistance and a no-disclosure decision in the same row."
                if contradiction
                else ""
            )
            return (
                "No",
                f"None of the {len(rows)} {label} components are AI-generated. "
                f"{len(assisted)} were AI-assisted ({names}: research, brainstorming or "
                "editing suggestions), which KDP's own guidance does not require you to "
                "disclose. If you think KDP is asking about that too, answer Yes: "
                "over-disclosing costs nothing and Amazon removes listings for the "
                "opposite." + note,
            )
        return (
            "No",
            f"All {len(rows)} logged {label} components show no AI involvement.",
        )

    return {
        "ai_text": decide(provenance.text_rows, "text"),
        "ai_images": decide(provenance.image_rows, "image"),
        "ai_translation": (
            "No",
            "No translated edition is in this plan; if you add one, log each translated "
            "chapter and answer again.",
        ),
    }


def write_template(path: Path, chapters: int, figures: list[str]) -> None:
    """Write a row per component with the answer columns left blank.

    An earlier version pre-filled "created_by: author", "ai-assisted: editing
    suggestions" and a no-disclosure decision on every chapter. That is the
    toolkit asserting three things about the author's process it cannot know —
    and the cheapest path to a passing log was to leave it alone. The rows here
    are a checklist of what to answer, not an answer.
    """
    import datetime

    today = datetime.date.today().isoformat()
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS)
    writer.writeheader()
    for index in range(1, chapters + 1):
        writer.writerow(
            {
                "component": f"chapter {index}",
                "created_by": "",
                "how": "",
                "date": today,
                "evidence": "",
                "ai_involvement": "",
                "disclosure_decision": "",
            }
        )
    for figure in figures:
        writer.writerow(
            {
                "component": f"figure: {figure}",
                "created_by": "",
                "how": "",
                "date": today,
                "evidence": "",
                "ai_involvement": "",
                "disclosure_decision": "",
            }
        )
    writer.writerow(
        {
            "component": "cover",
            "created_by": "",
            "how": "",
            "date": today,
            "evidence": "",
            "ai_involvement": "",
            "disclosure_decision": "",
        }
    )
    path.write_text(buffer.getvalue(), encoding="utf-8")


def render_answers(answers: dict[str, tuple[str, str]]) -> str:
    labels = {
        "ai_text": "AI-generated text",
        "ai_images": "AI-generated images",
        "ai_translation": "AI-generated translation",
    }
    lines = ["KDP Disclosure Answer Sheet", "===========================", ""]
    for key, (answer, reason) in answers.items():
        lines.append(f"{labels[key]}: {answer}")
        lines.append(f"  Why: {reason}")
        lines.append("")
    lines.append(
        "Answer these questions in KDP exactly as above. They are derived from "
        "provenance.csv, so if you change how a component was made, update the log "
        "and regenerate this sheet."
    )
    return "\n".join(lines) + "\n"
