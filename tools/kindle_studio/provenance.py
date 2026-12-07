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
    if not result.rows:
        result.errors.append("provenance.csv has no filled rows")
    return result


def answer_sheet(provenance: Provenance) -> dict[str, tuple[str, str]]:
    """Derive KDP's three AI questions from the log.

    Returns {question_key: (answer, reason)}. KDP asks whether the book contains
    AI-generated text, images, and translations.
    """

    def decide(rows: list[Row], label: str) -> tuple[str, str]:
        if not rows:
            return (
                "No",
                f"No {label} components are logged, so nothing was declared as AI-generated. "
                "Add a row to provenance.csv for every component before you answer in KDP.",
            )
        generated = [row for row in rows if row.ai_involvement == "ai-generated"]
        if generated:
            names = ", ".join(row.component for row in generated[:4])
            return (
                "Yes",
                f"{len(generated)} of {len(rows)} {label} components are logged as AI-generated "
                f"({names}). KDP requires these to be disclosed even if heavily edited.",
            )
        assisted = [row for row in rows if row.ai_involvement != "none"]
        if assisted:
            return (
                "No",
                f"All {len(rows)} {label} components were created by the author or a deterministic "
                f"tool; {len(assisted)} were AI-assisted (research, brainstorming or editing "
                "suggestions), which KDP does not require you to disclose.",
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
    """Write a provenance.csv the author fills in as they write."""
    import datetime

    today = datetime.date.today().isoformat()
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS)
    writer.writeheader()
    for index in range(1, chapters + 1):
        writer.writerow(
            {
                "component": f"chapter {index}",
                "created_by": "author",
                "how": "written from my own notes, recorded and typed",
                "date": today,
                "evidence": f"drafts/ch{index:02d}-*.md plus voice notes",
                "ai_involvement": "ai-assisted: editing suggestions",
                "disclosure_decision": "No disclosure: author-written, AI used only for feedback",
            }
        )
    for figure in figures:
        writer.writerow(
            {
                "component": f"figure: {figure}",
                "created_by": "deterministic tool",
                "how": "generated from a figure spec by tools/kindle_studio",
                "date": today,
                "evidence": f"figures/{figure}.json and the generated PNG",
                "ai_involvement": "none",
                "disclosure_decision": "No disclosure: drawn by code, not generated by an AI tool",
            }
        )
    writer.writerow(
        {
            "component": "cover",
            "created_by": "deterministic tool",
            "how": "typographic cover rendered by tools/kindle_studio from my title and palette",
            "date": today,
            "evidence": "cover/*.png and cover/concepts.json",
            "ai_involvement": "none",
            "disclosure_decision": "No disclosure: drawn by code, not generated by an AI tool",
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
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
