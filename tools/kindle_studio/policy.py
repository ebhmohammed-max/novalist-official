"""The dated KDP policy snapshot, and the pre-flight that reads it.

Amazon's content policies change without notice: what was allowed at the last
revision may not be allowed at upload. This module does two things about that,
and neither of them pretends to be a live feed.

**The snapshot** is a dated set of the rules a book is judged against, with the
sentence the rule is meant to enforce and where it came from. It ships inside
the toolkit, carries the date it was written, and goes stale on a schedule. A
`preflight` run against a snapshot older than `STALE_AFTER_DAYS` fails, because
a compliance check against a stale rulebook is worse than none: it produces
confidence without evidence.

**The pre-flight** runs every gate in order and prints one verdict. It does not
re-score anything; it calls the same functions `score`, `check`, `facts` and
`provenance` call, so there is exactly one implementation of each rule. What it
adds is sequencing, a single pass/fail, and the report file a person can hand to
someone else.

The honesty rules that matter here:

    - The snapshot is model knowledge with the date it was assembled, not a
      live fetch. It says so, in the file, at the top.
    - Every rule carries a reference the reader can open and check.
    - A snapshot older than the window fails the pre-flight rather than warning.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

# A rulebook older than this many days is assumed to have drifted. Amazon's
# pages are revised far more often than this; the window is generous on purpose,
# because a stricter one would fail constantly and train people to ignore it.
STALE_AFTER_DAYS = 120

# Assembled from KDP's published help pages as understood on this date, not
# fetched. Each entry carries the page it should be checked against.
SNAPSHOT_DATE = "2026-12-07"
SNAPSHOT_NOTE = (
    "Model knowledge assembled on this date, not a live fetch. Check every rule "
    "against the linked page before you publish; the toolkit treats a snapshot "
    "older than 120 days as failed rather than merely old."
)

RULES = (
    {
        "id": "P-01",
        "area": "AI disclosure",
        "rule": "You must disclose content that an AI tool generated: text, images, "
        "or translations. Content you created yourself and only edited or "
        "brainstormed with AI is AI-assisted and needs no disclosure.",
        "check": "provenance",
        "reference": "https://kdp.amazon.com/en_US/help/topic/G200672390",
        "hard": True,
    },
    {
        "id": "P-02",
        "area": "Accuracy",
        "rule": "Content must be accurate. A nonfiction book asserting facts, "
        "figures or dates is expected to be able to say where they came from.",
        "check": "facts",
        "reference": "https://kdp.amazon.com/en_US/help/topic/G200672390",
        "hard": True,
    },
    {
        "id": "P-03",
        "area": "Public domain",
        "rule": "Public-domain content may be published, but KDP asks you to "
        "confirm the work is not simply a reprint of free content.",
        "check": "manual",
        "reference": "https://kdp.amazon.com/en_US/help/topic/G201953020",
        "hard": False,
    },
    {
        "id": "P-04",
        "area": "Metadata",
        "rule": "Titles and subtitles must not contain promotional phrases, "
        "pricing, or claims such as 'free' or 'bestseller'.",
        "check": "listing",
        "reference": "https://kdp.amazon.com/en_US/help/topic/G201834180",
        "hard": True,
    },
    {
        "id": "P-05",
        "area": "Metadata",
        "rule": "Keywords must not use another author's name, a trademark, or "
        "the words Kindle, Amazon or bestseller.",
        "check": "listing",
        "reference": "https://kdp.amazon.com/en_US/help/topic/G235301000",
        "hard": True,
    },
    {
        "id": "P-06",
        "area": "Rights",
        "rule": "You must hold the rights to everything in the book, including "
        "images, fonts and quoted material. Third-party assets need a licence.",
        "check": "licences",
        "reference": "https://kdp.amazon.com/en_US/help/topic/G200634390",
        "hard": True,
    },
    {
        "id": "P-07",
        "area": "Cover",
        "rule": "The cover must not include pricing, a website URL, or a review "
        "quote presented as if it were part of the artwork.",
        "check": "cover",
        "reference": "https://kdp.amazon.com/en_US/help/topic/G200645430",
        "hard": False,
    },
    {
        "id": "P-08",
        "area": "Reader experience",
        "rule": "A book must not be a placeholder or a stub. KDP removes titles "
        "with little or no substantive content.",
        "check": "scorecard",
        "reference": "https://kdp.amazon.com/en_US/help/topic/G200672390",
        "hard": True,
    },
)


class SnapshotError(ValueError):
    """A snapshot that cannot be trusted as written."""


@dataclass
class Rule:
    id: str
    area: str
    rule: str
    check: str
    reference: str
    hard: bool

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "area": self.area,
            "rule": self.rule,
            "check": self.check,
            "reference": self.reference,
            "hard": self.hard,
        }


@dataclass
class PolicySnapshot:
    date: str
    note: str = SNAPSHOT_NOTE
    rules: list[Rule] = field(default_factory=list)

    def age_days(self, today: date | None = None) -> int:
        try:
            taken = date.fromisoformat(self.date)
        except (TypeError, ValueError) as error:
            raise SnapshotError(f"snapshot date {self.date!r} is not YYYY-MM-DD") from error
        return ((today or date.today()) - taken).days

    def stale(self, today: date | None = None) -> bool:
        return self.age_days(today) > STALE_AFTER_DAYS

    def by_check(self, name: str) -> list[Rule]:
        return [rule for rule in self.rules if rule.check == name]

    def as_dict(self) -> dict:
        return {
            "taken": self.date,
            "note": self.note,
            "stale_after_days": STALE_AFTER_DAYS,
            "rules": [rule.as_dict() for rule in self.rules],
        }


def bundled() -> PolicySnapshot:
    """The snapshot that ships with the toolkit."""
    return PolicySnapshot(date=SNAPSHOT_DATE, rules=[Rule(**rule) for rule in RULES])


def load(path) -> PolicySnapshot:
    """Read a snapshot someone else wrote, validating its shape."""
    return parse_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def parse_dict(data) -> PolicySnapshot:
    """Validate a snapshot already parsed from JSON."""
    if not isinstance(data, dict):
        raise SnapshotError("a policy snapshot must be an object")
    taken = data.get("taken")
    if not isinstance(taken, str) or not taken:
        raise SnapshotError("a policy snapshot needs a 'taken' date")
    raw_rules = data.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        raise SnapshotError("a policy snapshot needs at least one rule")
    rules: list[Rule] = []
    for index, item in enumerate(raw_rules, start=1):
        if not isinstance(item, dict):
            raise SnapshotError(f"rules[{index}] must be an object")
        try:
            rules.append(
                Rule(
                    id=str(item["id"]),
                    area=str(item.get("area", "")),
                    rule=str(item["rule"]),
                    check=str(item.get("check", "manual")),
                    reference=str(item.get("reference", "")),
                    hard=bool(item.get("hard", True)),
                )
            )
        except KeyError as error:
            raise SnapshotError(f"rules[{index}] is missing {error}") from error
    return PolicySnapshot(date=taken, note=str(data.get("note", "")), rules=rules)


# ── pre-flight ────────────────────────────────────────────────────────────────


@dataclass
class Step:
    """One check, with the outcome and the sentence a person can act on."""

    name: str
    ok: bool
    detail: str
    blocking: bool = True

    @property
    def mark(self) -> str:
        if self.ok:
            return "PASS"
        return "FAIL" if self.blocking else "WARN"


@dataclass
class Preflight:
    book: str
    steps: list[Step] = field(default_factory=list)
    rules: list[Rule] = field(default_factory=list)
    snapshot: PolicySnapshot | None = None

    @property
    def ok(self) -> bool:
        return all(step.ok for step in self.steps if step.blocking)

    @property
    def failures(self) -> list[Step]:
        return [step for step in self.steps if not step.ok and step.blocking]

    @property
    def warnings(self) -> list[Step]:
        return [step for step in self.steps if not step.ok and not step.blocking]

    def verdict(self) -> str:
        return "READY TO UPLOAD" if self.ok else "NOT READY"

    def add(self, name: str, ok: bool, detail: str, blocking: bool = True) -> None:
        self.steps.append(Step(name, ok, detail, blocking))


def render(preflight: Preflight) -> str:
    lines = [
        f"Pre-flight — {preflight.book}",
        "=" * (12 + len(preflight.book)),
        "",
    ]
    width = max((len(step.name) for step in preflight.steps), default=10)
    for step in preflight.steps:
        lines.append(f"  {step.mark:<5} {step.name:<{width}}  {step.detail}")
    lines.append("")
    if preflight.snapshot is not None:
        age = preflight.snapshot.age_days()
        lines.append(
            f"  Policy snapshot {preflight.snapshot.date}, {age} day(s) old"
            + (" — STALE" if preflight.snapshot.stale() else "")
        )
        lines.append(f"  {len(preflight.rules)} rule(s) applied")
    lines.append("")
    lines.append(f"  Verdict: {preflight.verdict()}")
    for step in preflight.failures:
        lines.append(f"    - {step.name}: {step.detail}")
    if preflight.warnings:
        lines.append("    advisory:")
        for step in preflight.warnings:
            lines.append(f"    - {step.name}: {step.detail}")
    return "\n".join(lines) + "\n"


def markdown(preflight: Preflight) -> str:
    """The report a person hands to someone else."""
    lines = [f"# Pre-flight — {preflight.book}", ""]
    lines += [f"**Verdict: {preflight.verdict()}**", ""]
    if preflight.snapshot is not None:
        lines += [
            f"Policy snapshot taken {preflight.snapshot.date} "
            f"({preflight.snapshot.age_days()} days old), "
            f"{len(preflight.rules)} rule(s) applied.",
            "",
            f"> {preflight.snapshot.note}",
            "",
        ]
    lines += ["## Checks", "", "| Result | Check | Detail |", "| --- | --- | --- |"]
    for step in preflight.steps:
        lines.append(
            f"| **{step.mark}** | {step.name} | {step.detail.replace('|', '/')} |"
        )
    lines += [""]
    if preflight.rules:
        lines += ["## Rules applied", "", "| ID | Area | Rule | Reference |", "| --- | --- | --- | --- |"]
        for rule in preflight.rules:
            lines.append(
                f"| {rule.id} | {rule.area} | {rule.rule.replace('|', '/')} "
                f"| {rule.reference} |"
            )
        lines += [""]
    lines += [
        "## What this does not prove",
        "",
        "- It does not prove the book will be accepted. Only KDP decides that.",
        "- It does not check the rules against a live source: the snapshot is dated",
        "  and goes stale on purpose.",
        "- It does not replace reading your own book once, end to end, on a phone.",
        "",
    ]
    return "\n".join(lines)


def write(preflight: Preflight, project: Path) -> Path:
    folder = Path(project) / "build"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "preflight.md"
    out.write_text(markdown(preflight), encoding="utf-8")
    snapshot_path = folder / "policy-snapshot.json"
    if preflight.snapshot is not None:
        snapshot_path.write_text(
            json.dumps(preflight.snapshot.as_dict(), indent=2) + "\n", encoding="utf-8"
        )
    return out


def stale_example() -> PolicySnapshot:
    """A snapshot dated one day past the window, for the tests."""
    old = date.fromisoformat(SNAPSHOT_DATE) - timedelta(days=STALE_AFTER_DAYS + 1)
    return PolicySnapshot(date=old.isoformat(), rules=bundled().rules)
