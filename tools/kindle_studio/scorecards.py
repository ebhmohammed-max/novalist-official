"""Scorecards and the publish gate, computed from evidence rather than opinion.

Each scorecard returns criterion-by-criterion points plus the evidence that
earned them, so a low score always names the file or count behind it. Gates are
hard: `evaluate` returns a verdict the CLI can exit on.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Criterion:
    name: str
    points: int
    maximum: int
    evidence: str

    @property
    def share(self) -> float:
        return self.points / self.maximum if self.maximum else 1.0


@dataclass
class Scorecard:
    name: str
    criteria: list[Criterion] = field(default_factory=list)

    def add(self, name: str, points: int, maximum: int, evidence: str) -> None:
        self.criteria.append(Criterion(name, max(0, min(points, maximum)), maximum, evidence))

    @property
    def total(self) -> int:
        return sum(c.points for c in self.criteria)

    @property
    def maximum(self) -> int:
        return sum(c.maximum for c in self.criteria)

    def weakest(self, count: int = 3) -> list[Criterion]:
        return sorted(self.criteria, key=lambda c: c.share)[:count]


# What counts is work the author did that a competitor cannot repeat by reading
# the same sources. Writing your own words is authorship, not first-hand
# material, so "my notes" and "recorded" deliberately do not appear here.
ORIGINAL_ASSET_MARKERS = (
    "test", "tested", "testing", "experiment", "measured", "measurement",
    "timed", "counted", "interview", "interviewed", "survey", "questionnaire",
    "photograph", "photographed", "sketch", "observation", "observed",
    "fieldwork", "dataset", "data set", "diary study", "pilot",
)


def original_assets_in(rows) -> tuple[int, list[str]]:
    """First-hand material as the provenance log actually records it.

    The scorecard used to take this from a `scorecard.json` box while claiming
    it was "documented in the provenance log". A box can be ticked by someone
    who has done nothing, which is the exact failure this toolkit exists to
    prevent, so the count is now derived: a logged component counts only when
    the author states evidence *and* names first-hand material in `how`.

    Returns (count, components) so the scorecard can say which components
    earned the points instead of only how many.
    """
    counted: list[str] = []
    for row in rows:
        if str(getattr(row, "created_by", "")).strip() != "author":
            continue
        evidence = str(getattr(row, "evidence", "")).strip()
        how = str(getattr(row, "how", "")).lower()
        if not evidence:
            continue
        if any(marker in how for marker in ORIGINAL_ASSET_MARKERS):
            counted.append(str(getattr(row, "component", "")))
    return min(5, len(counted)), counted[:5]


def _assets(scores: dict, rows) -> tuple[int, list[str]]:
    """The log decides when it has rows; the box is a fallback for a project
    with no log at all, and says so when used."""
    if rows:
        return original_assets_in(rows)
    return min(5, int(scores.get("original_assets", 0) or 0)), []


def book_quality(
    document,
    package_report,
    figures: list,
    cover_png: bytes | None,
    scores: dict,
    prose_report=None,
    fact_ledger=None,
    rows=None,
) -> Scorecard:
    """Book Quality Index, 100 points.

    Criteria that can be measured from the build are measured. Criteria that
    only a human can judge (voice, promise payoff) are read from the
    scorecard.json the author fills in, and stay unscored until they do.
    """
    card = Scorecard("Book Quality Index")
    body = document.body
    words = document.word_count
    figures_per_chapter = (
        sum(1 for c in body if c.figures) / len(body) if body else 0.0
    )

    card.add(
        "Structure and flow",
        min(10, 2 + len(body) // 2 + (1 if document.front else 0) + (1 if document.back else 0)),
        10,
        f"{len(body)} body chapters, {len(document.front)} front, {len(document.back)} back",
    )
    card.add(
        "Visual quality and function",
        min(10, round(figures_per_chapter * 8) + (1 if figures else 0) + (1 if cover_png else 0)),
        10,
        f"{len(figures)} figures, {figures_per_chapter:.0%} of chapters illustrated",
    )
    readability = scores.get("readability_pass")
    grade = getattr(prose_report, "grade", 0.0)
    # The 7-to-9 band is an English target, computed with an English syllable
    # count. Applying it as a penalty to a Spanish or German manuscript would be
    # a deduction on evidence that does not measure the thing it claims to.
    measurable = getattr(prose_report, "english", True) if prose_report is not None else True
    language = getattr(prose_report, "language", "en") if prose_report is not None else "en"
    level_fits = 7.0 <= grade <= 9.0
    if prose_report is None:
        voice_points, note = (10 if readability else 4), ""
    elif measurable:
        voice_points = (6 if readability else 2) + (4 if level_fits else 1)
        note = (
            f"reading grade {grade:.1f} is inside the 7-9 band; "
            if level_fits
            else (f"reading grade {grade:.1f} is outside the 7-9 band; " if grade else "")
        )
    else:
        # A Flesch score is still real evidence of relative difficulty, so it is
        # worth the same as being in the band, not the same as failing it.
        voice_points = (6 if readability else 2) + 4
        note = (
            f"no reading-grade band applied: the Flesch formula was fitted to "
            f"English and this manuscript is '{language}' (measured grade {grade:.1f}, "
            "comparable between chapters only); "
        )
    card.add(
        "Readability and voice",
        min(10, voice_points),
        10,
        note
        + ("author confirmed the read-aloud pass" if readability else "no read-aloud pass recorded yet"),
    )
    # A measured ledger beats a ticked box. The checkbox is only the fallback
    # for a project that has no facts.csv, and it is worth less than half.
    ledger = scores.get("fact_ledger_clean")
    if fact_ledger is not None:
        if fact_ledger.clean:
            points, evidence = 10, f"fact ledger clean, {fact_ledger.summary()}"
        else:
            blocking = fact_ledger.blocking()
            points = 0 if fact_ledger.unbacked else 3
            first = blocking[0] if blocking else "unknown problem"
            evidence = (
                f"fact ledger has {len(blocking)} problem(s), first: {first}"
                if blocking
                else "fact ledger is not clean"
            )
    elif ledger:
        points, evidence = 6, (
            "fact ledger marked clean in scorecard.json, but there is no facts.csv "
            "to check it against"
        )
    else:
        points, evidence = 3, "no fact ledger: nothing is backing your numbers yet"
    card.add("Accuracy and sourcing", points, 10, evidence)
    card.add(
        "Formatting and technical polish",
        5 if package_report.ok else 0,
        5,
        f"package validation verdict {package_report.verdict()}",
    )
    card.add(
        "Look Inside strength",
        int(scores.get("look_inside_pass", 0)) * 5,
        5,
        "first 10% reviewed by the author" if scores.get("look_inside_pass") else "not yet reviewed",
    )
    card.add(
        "Packaging quality",
        int(scores.get("packaging_pass", 0)) * 10,
        10,
        "cover, title, subtitle and description approved" if scores.get("packaging_pass") else "not yet approved",
    )
    card.add(
        "Promise clarity and payoff",
        (int(scores.get("promise_pass", 0)) * 15) if "promise_pass" in scores else 0,
        15,
        "author confirmed the book delivers the cover promise" if scores.get("promise_pass") else "not yet confirmed",
    )
    card.add(
        "Usefulness",
        min(15, 5 + sum(min(2, c.word_count // 2500) for c in body)),
        15,
        f"{words:,} words with concrete steps; raise by deepening thin chapters",
    )
    assets, asset_names = _assets(scores, rows)
    card.add(
        "Originality and first-hand contribution",
        assets * 2,
        10,
        f"{assets} of 5 first-hand components documented in the provenance log"
        + (f": {', '.join(asset_names)}" if asset_names else ""),
    )
    return card


def human_authenticity(rows, scores: dict) -> Scorecard:
    """Human Authenticity Index, 100 points, scored from the provenance log.

    `rows` are provenance Row records. Nothing here reads a detector score or
    guesses: every point traces to a logged row or to a fact the author recorded
    in scorecard.json.
    """
    card = Scorecard("Human Authenticity Index")
    total = len(rows) or 1
    authored = [r for r in rows if r.created_by == "author"]
    assisted = [r for r in rows if r.ai_involvement != "none"]
    generated = [r for r in rows if r.ai_involvement == "ai-generated"]
    declared = [r for r in rows if r.disclosure_decision.strip()]

    card.add(
        "Text written by the human",
        round(25 * len(authored) / total),
        25,
        f"{len(authored)} of {len(rows)} logged components created by the author",
    )
    assets, asset_names = _assets(scores, rows)
    card.add(
        "First-hand material",
        min(20, assets * 4),
        20,
        (
            f"{assets} first-hand component(s) in the log"
            + (f": {', '.join(asset_names)}" if asset_names else "")
            if assets
            else "no logged component names first-hand material (a test, a measurement, "
            "an interview, a survey, your own photograph)"
        ),
    )
    card.add(
        "Distinct author voice",
        15 if scores.get("voice_profile_pass") else 5,
        15,
        "voice profile checked against the drafts"
        if scores.get("voice_profile_pass")
        else "voice profile not yet checked",
    )
    card.add(
        "Concrete specifics",
        10 if scores.get("concrete_detail_pass") else 4,
        10,
        "names, places and numbers spot-checked in every chapter"
        if scores.get("concrete_detail_pass")
        else "not yet spot-checked",
    )
    card.add(
        "Original frameworks and opinions",
        10 if scores.get("original_framework") else 4,
        10,
        "a named framework and a stated position are documented"
        if scores.get("original_framework")
        else "no named framework recorded",
    )
    card.add(
        "Absence of generic filler",
        10 if scores.get("filler_check_pass") else 3,
        10,
        "the anti-generic list was run over every chapter"
        if scores.get("filler_check_pass")
        else "filler pass not run",
    )
    card.add(
        "Honest disclosure decisions documented",
        round(10 * len(declared) / total),
        10,
        f"{len(declared)} of {len(rows)} components carry a written disclosure decision "
        f"({len(assisted)} AI-assisted, {len(generated)} AI-generated)",
    )
    return card


def gate(bqi: Scorecard, hai: Scorecard, package_report, licence_ok: bool) -> tuple[str, list[str]]:
    """Publish-readiness decision. Returns verdict and blocking reasons."""
    blockers: list[str] = []
    if bqi.total < 90:
        blockers.append(f"Book Quality Index {bqi.total}/100 is below the 90 gate")
    weak = [c for c in bqi.criteria if c.share < 0.7]
    for criterion in weak:
        blockers.append(f"BQI criterion '{criterion.name}' at {criterion.share:.0%} is under 70%")
    if hai.total < 90:
        blockers.append(f"Human Authenticity Index {hai.total}/100 is below the 90 gate")
    if not package_report.ok:
        blockers.append(f"package validation returned {package_report.verdict()}")
    if not licence_ok:
        blockers.append("the licence log has unresolved assets")
    if blockers:
        return "NOT READY", blockers
    return "PUBLISH READY", []


def render(card: Scorecard) -> str:
    lines = [f"{card.name}: {card.total}/{card.maximum}", "-" * (len(card.name) + 12)]
    for criterion in card.criteria:
        bar = "".join(
            "#" if i < round(criterion.share * 10) else "." for i in range(10)
        )
        lines.append(
            f"  {bar}  {criterion.points:>3}/{criterion.maximum:<3} {criterion.name}"
        )
        lines.append(f"            {criterion.evidence}")
    return "\n".join(lines) + "\n"


def render_weakest(card: Scorecard, count: int = 3) -> str:
    lines = [f"Lowest-scoring criteria in {card.name}:"]
    for criterion in card.weakest(count):
        lines.append(
            f"  {criterion.name} ({criterion.share:.0%}): {criterion.evidence}"
        )
    return "\n".join(lines) + "\n"
