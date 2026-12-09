"""Niche and concept research, scored against evidence the author supplies.

Nothing here invents a market number. Every claim in `niche.json` carries an
evidence label and a source, and a claim labelled VERIFIED without a source and
a date is silently demoted to INFERRED, because an unsourced number is a guess
whether or not it was typed in capitals. The score is a reading of the evidence
you collected, so a thin dossier scores low no matter how confident it sounds.

The gate is the one from the plan: 75 of 100, no criterion under half its
points, and compliance at 6 of 10 or better. A niche that clears 75 while
scoring 3 on compliance is a book that gets pulled.

The concept card is the other half of the job. A score says whether the market
will pay; the card says what the book has to be to earn it, in language plain
enough to write against.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# What an evidence label is allowed to earn. Simulated numbers are worth almost
# nothing on purpose: a modelled projection is a hypothesis, not a finding.
# Tuned so two independent estimates clear a criterion's floor and one guess
# never does. Two separate estimates are worth slightly more than a single
# verified claim, because the gate asks for corroboration, not confidence.
LABEL_POINTS = {
    "VERIFIED": 5.0,
    "ESTIMATED": 3.0,
    "INFERRED": 2.0,
    "SIMULATED": 0.5,
}
LABELS = tuple(LABEL_POINTS)

GATE_TOTAL = 75
GATE_MIN_SHARE = 0.5
GATE_COMPLIANCE = 6
TRANSFORM_MIN_WORDS = 15

# Criterion key, display name, and the question it answers. Ten criteria of ten
# points, so the total is a percentage without arithmetic.
CRITERIA = (
    ("demand", "Demand evidence", "Do buyers actually search for and pay for this?"),
    ("competition", "Competition weakness", "Are the books already selling there easy to beat?"),
    ("buyer", "Buyer clarity", "Can you name the reader, the moment they need it, and the price they expect?"),
    ("advantage", "Author advantage", "Why are you the one to write this, and what can you say that others cannot?"),
    ("difference", "Differentiation room", "Is there an angle the current top ten does not cover?"),
    ("series", "Series and back-list", "Does this book open into a set, not stand alone?"),
    ("visual", "Visual and format scope", "Can the book carry diagrams and formatting that lift its quality?"),
    ("durability", "Durability", "Will this still sell in two years, or is the moment already passing?"),
    ("reach", "Reachability", "Do you know where these readers already gather, without paid ads?"),
    ("compliance", "Compliance and risk", "What could get this pulled, and what have you done about it?"),
)
CRITERION_KEYS = tuple(key for key, _, _ in CRITERIA)


_ALIASES = {
    "demand_evidence": "demand",
    "competition_weakness": "competition",
    "buyer_clarity": "buyer",
    "author_advantage": "advantage",
    "differentiation": "difference",
    "differentiation_room": "difference",
    "series_potential": "series",
    "backlist": "series",
    "visual_scope": "visual",
    "format_scope": "visual",
    "evergreen": "durability",
    "marketing": "reach",
    "risk": "compliance",
    "compliance_risk": "compliance",
}


class NicheError(ValueError):
    """A niche file that cannot be scored as written."""


@dataclass
class Claim:
    text: str
    label: str
    source: str = ""
    date: str = ""
    demoted: bool = False

    @property
    def points(self) -> float:
        return LABEL_POINTS[self.label]


@dataclass
class Niche:
    name: str
    category: str = ""
    claims: dict[str, list[Claim]] = field(default_factory=dict)
    sources: list[dict] = field(default_factory=list)
    borrowed: dict = field(default_factory=dict)
    concept: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _text(value, where: str) -> str:
    if not isinstance(value, str):
        raise NicheError(f"{where} must be a string")
    return value.strip()


def parse(data: dict) -> Niche:
    """Read a niche dossier, validating labels and demoting unsourced claims."""
    if not isinstance(data, dict):
        raise NicheError("niche.json must be an object")
    name = _text(data.get("niche") or data.get("name") or "", "niche")
    if not name:
        raise NicheError("niche.json needs a 'niche' name")

    warnings: list[str] = []
    claims: dict[str, list[Claim]] = {}

    raw_evidence = data.get("evidence") or {}
    if not isinstance(raw_evidence, dict):
        raise NicheError("'evidence' must be an object of criterion -> claims")

    for raw_key, raw_items in raw_evidence.items():
        key = _ALIASES.get(raw_key, raw_key)
        if key not in CRITERION_KEYS:
            raise NicheError(
                f"unknown criterion {raw_key!r}; expected one of {', '.join(CRITERION_KEYS)}"
            )
        if not isinstance(raw_items, list):
            raise NicheError(f"evidence.{raw_key} must be a list of claims")
        bucket = claims.setdefault(key, [])
        for index, item in enumerate(raw_items, start=1):
            where = f"evidence.{raw_key}[{index}]"
            if not isinstance(item, dict):
                raise NicheError(f"{where} must be an object")
            text = _text(item.get("claim", ""), f"{where}.claim")
            # A blank claim is an unfilled slot in a template, not an error: the
            # file has to be readable before it is written. It earns nothing.
            if not text:
                continue
            label = _text(item.get("evidence", ""), f"{where}.evidence").upper()
            if label not in LABELS:
                raise NicheError(
                    f"{where}.evidence is {label or 'empty'!r}; use one of {', '.join(LABELS)}"
                )
            source = _text(item.get("source", ""), f"{where}.source")
            date = _text(item.get("date", ""), f"{where}.date")
            demoted = False
            if label == "VERIFIED" and not (source and date):
                label = "INFERRED"
                demoted = True
                warnings.append(
                    f"{where} was labelled VERIFIED with no source and date; "
                    f"scored as INFERRED until you add both"
                )
            bucket.append(Claim(text, label, source, date, demoted))

    sources = data.get("sources") or []
    if not isinstance(sources, list):
        raise NicheError("'sources' must be a list")
    checked_sources: list[dict] = []
    for index, item in enumerate(sources, start=1):
        if not isinstance(item, dict):
            raise NicheError(f"sources[{index}] must be an object")
        checked_sources.append(
            {
                "url": _text(item.get("url", ""), f"sources[{index}].url"),
                "checked": _text(item.get("checked", ""), f"sources[{index}].checked"),
                "notes": _text(item.get("notes", ""), f"sources[{index}].notes"),
            }
        )

    borrowed = data.get("borrowed_concept") or {}
    if not isinstance(borrowed, dict):
        raise NicheError("'borrowed_concept' must be an object")
    concept = data.get("concept") or {}
    if not isinstance(concept, dict):
        raise NicheError("'concept' must be an object")

    return Niche(
        name=name,
        category=_text(data.get("category", "") or "", "category"),
        claims=claims,
        sources=checked_sources,
        borrowed=borrowed,
        concept=concept,
        warnings=warnings,
    )


def load(path) -> Niche:
    import json

    return parse(json.loads(path.read_text(encoding="utf-8")))


def _points(items: list[Claim], maximum: int = 10) -> int:
    return min(maximum, int(round(sum(item.points for item in items))))


def _evidence_line(items: list[Claim]) -> str:
    if not items:
        return "no evidence recorded"
    counts: dict[str, int] = {}
    for item in items:
        counts[item.label] = counts.get(item.label, 0) + 1
    parts = [f"{count} {label.lower()}" for label, count in sorted(counts.items())]
    return f"{len(items)} claim(s): " + ", ".join(parts)


def score(niche: Niche):
    """Niche Scorecard out of 100, criterion by criterion, with the evidence cited."""
    from .scorecards import Scorecard

    card = Scorecard("Niche Scorecard")
    for key, label, question in CRITERIA:
        items = niche.claims.get(key, [])
        points = _points(items)
        hint = "" if items else f" — {question}"
        card.add(label, points, 10, _evidence_line(items) + hint)
    return card


def transformation_problem(niche: Niche) -> str:
    """The Transformation Test: a borrowed concept needs a stated difference."""
    source_title = _text(niche.borrowed.get("source_title", "") or "", "source_title")
    if not source_title:
        return ""
    differs = _text(niche.borrowed.get("differs_by", "") or "", "differs_by")
    words = len([word for word in differs.split() if word.strip()])
    if words < TRANSFORM_MIN_WORDS:
        return (
            f"borrowed concept from {source_title!r} has a {words}-word difference; "
            f"write at least {TRANSFORM_MIN_WORDS} words on what your book does that it does not"
        )
    return ""


def gate(card, niche: Niche) -> tuple[str, list[str]]:
    """Hard gate: 75 total, no criterion under half, compliance at 6 or better."""
    blockers: list[str] = []
    if card.total < GATE_TOTAL:
        blockers.append(f"Niche Scorecard {card.total}/{card.maximum} is below the {GATE_TOTAL} gate")
    for criterion in card.criteria:
        if criterion.share < GATE_MIN_SHARE:
            blockers.append(
                f"criterion {criterion.name!r} at {criterion.share:.0%} is under "
                f"{GATE_MIN_SHARE:.0%}"
            )
    compliance = next(
        (c for c in card.criteria if c.name == "Compliance and risk"), None
    )
    if compliance is not None and compliance.points < GATE_COMPLIANCE:
        blockers.append(
            f"Compliance and risk {compliance.points}/10 is below the "
            f"{GATE_COMPLIANCE}/10 floor"
        )
    problem = transformation_problem(niche)
    if problem:
        blockers.append(problem)
    if not niche.sources:
        blockers.append(
            "no sources logged; a dossier you cannot trace is a set of opinions"
        )
    return ("PROCEED" if not blockers else "STOP"), blockers


def concept_card(niche: Niche) -> str:
    """The one-page brief the book is written against."""
    concept = niche.concept
    rows = (
        ("Title shape", concept.get("title_shape")),
        ("Promise", concept.get("promise")),
        ("Reader", concept.get("reader")),
        ("Moment of need", concept.get("moment")),
        ("Transformation", concept.get("transformation")),
        ("Angle nobody else takes", concept.get("angle")),
        ("Deliberately not this", concept.get("not_this")),
        ("Proof the author can bring", concept.get("proof")),
    )
    lines = [f"Concept DNA — {niche.name}", "=" * (13 + len(niche.name)), ""]
    filled = 0
    for label, value in rows:
        text = (value or "").strip() if isinstance(value, str) else ""
        if text:
            filled += 1
        lines.append(f"  {label + ':':<30}{text or '— not written yet'}")
    lines.append("")
    lines.append(f"  {filled} of {len(rows)} slots written")
    if filled < len(rows):
        lines.append(
            "  A blank slot is a decision you have not made yet. Fill it before the"
        )
        lines.append("  outline, not after the draft.")
    borrowed = niche.borrowed if isinstance(niche.borrowed, dict) else {}
    if borrowed.get("source_title"):
        lines.append("")
        lines.append(f"  Borrowed from: {borrowed.get('source_title')}")
        lines.append(f"  Differs by:    {borrowed.get('differs_by') or '— not written yet'}")
    return "\n".join(lines) + "\n"


def audit(niche: Niche) -> list[str]:
    """Advisory findings about the dossier itself, separate from the score."""
    notes: list[str] = list(niche.warnings)
    if not niche.sources:
        notes.append("no sources logged")
    if len(niche.sources) < 3:
        notes.append(
            f"{len(niche.sources)} source(s) logged; three independent ones is a floor, "
            "not a target"
        )
    for item in niche.sources:
        if not item["url"]:
            notes.append("a source has no url")
        if not item["checked"]:
            notes.append(f"source {item['url'] or '(no url)'} has no check date")
    simulated = [
        claim
        for items in niche.claims.values()
        for claim in items
        if claim.label == "SIMULATED"
    ]
    if simulated:
        notes.append(
            f"{len(simulated)} claim(s) are simulated; they earn little and must not "
            "reach the listing as fact"
        )
    verified = [
        claim
        for items in niche.claims.values()
        for claim in items
        if claim.label == "VERIFIED"
    ]
    if not verified:
        notes.append(
            "nothing is labelled VERIFIED; every number in the dossier is a guess, "
            "which is allowed but should be known"
        )
    return notes


def render(niche: Niche) -> str:
    """The full console readout: score, gate, dossier notes, concept card."""
    from .scorecards import render as render_card

    card = score(niche)
    verdict, blockers = gate(card, niche)
    parts = [render_card(card).rstrip("\n"), "", f"Niche gate: {verdict}"]
    for blocker in blockers:
        parts.append(f"  - {blocker}")
    notes = audit(niche)
    if notes:
        parts.append("")
        parts.append("Dossier notes")
        for note in notes:
            parts.append(f"  · {note}")
    parts.append("")
    parts.append(concept_card(niche).rstrip("\n"))
    return "\n".join(parts) + "\n"


def template(name: str = "your niche here") -> dict:
    """An empty dossier with every criterion present, so blanks are visible."""
    return {
        "niche": name,
        "category": "",
        "concept": {
            "title_shape": "",
            "promise": "",
            "reader": "",
            "moment": "",
            "transformation": "",
            "angle": "",
            "not_this": "",
            "proof": "",
        },
        "borrowed_concept": {"source_title": "", "differs_by": ""},
        "evidence": {
            key: [
                {
                    "claim": "",
                    "evidence": "ESTIMATED",
                    "source": "",
                    "date": "",
                }
            ]
            for key in CRITERION_KEYS
        },
        "sources": [{"url": "", "checked": "", "notes": ""}],
    }


def markdown(dossier, card, verdict: str, blockers: list[str]) -> str:
    lines = [f"# Niche scorecard — {dossier.name}", ""]
    if dossier.category:
        lines += [f"Category: {dossier.category}", ""]
    lines += [f"**{verdict}** — {card.total}/{card.maximum}", ""]
    if blockers:
        lines += ["## What is blocking it", ""]
        lines += [f"- {blocker}" for blocker in blockers]
        lines += [""]
    lines += ["## Criteria", "", "| Criterion | Points | Evidence |", "| --- | --- | --- |"]
    for criterion in card.criteria:
        lines.append(
            f"| {criterion.name} | {criterion.points}/{criterion.maximum} | "
            f"{criterion.evidence.replace('|', '/')} |"
        )
    lines += ["", "## Evidence, claim by claim", ""]
    for key, label, _ in CRITERIA:
        items = dossier.claims.get(key, [])
        lines += [f"### {label}", ""]
        if not items:
            lines += ["No evidence recorded.", ""]
            continue
        for item in items:
            source = f" — {item.source}" if item.source else ""
            date = f" ({item.date})" if item.date else ""
            lines.append(f"- **[{item.label}]** {item.text}{source}{date}")
        lines += [""]
    lines += ["## Concept DNA", "", "```", concept_card(dossier).rstrip("\n"), "```", ""]
    notes = audit(dossier)
    if notes:
        lines += ["## Dossier notes", ""]
        lines += [f"- {note}" for note in notes]
        lines += [""]
    return "\n".join(lines)
