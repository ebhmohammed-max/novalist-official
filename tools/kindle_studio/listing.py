"""KDP listing kit: description assembly, keyword audit, royalty maths.

The description is assembled from slots the author fills with their own claims,
so nothing is invented here. Template sentences are connective only. Every
number in the royalty maths comes from figures you pass in, and the defaults
carry the date they were checked against, because KDP changes them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

DESCRIPTION_LIMIT = 4000

# Verified against KDP's published royalty pages on the date below. Re-check
# before you act on them; they are the one part of this file that can go stale.
ROYALTY_BAND = (2.99, 9.99)
ROYALTY_CHECKED = "2026-12-07"
DELIVERY_FEE_PER_MB = 0.15  # US marketplace, 70% plan

BANNED_CLAIMS = (
    "bestseller",
    "#1",
    "guaranteed",
    "guarantee",
    "proven to make",
    "six figures",
    "passive income",
    "get rich",
    "cure",
    "miracle",
    "secret method",
)


class ListingError(ValueError):
    pass


@dataclass
class Description:
    label: str
    html: str
    plain: str
    words: int
    problems: list[str] = field(default_factory=list)


def build_descriptions(slots: dict) -> list[Description]:
    """Assemble three description variants from author-supplied slots.

    Required slots: hook, promise, inside (list), for_who, not_for, credibility,
    action. Variants change emphasis, not substance, so none of them can claim
    more than the others.
    """
    required = ("hook", "promise", "inside", "for_who", "not_for", "credibility", "action")
    for key in required:
        value = slots.get(key)
        if isinstance(value, list):
            if not value:
                raise ListingError(f"description slot '{key}' is empty")
        elif not isinstance(value, str) or not value.strip():
            raise ListingError(f"description slot '{key}' is empty")

    inside = [str(item).strip() for item in slots["inside"] if str(item).strip()]
    variants = [
        Description(
            label="Problem-first",
            html=_render(
                opening=slots["hook"],
                lead=slots["promise"],
                bullets=inside,
                middle=[f"Who it is for: {slots['for_who']}", f"Who it is not for: {slots['not_for']}"],
                close=[slots["credibility"], slots["action"]],
            ),
            plain="",
            words=0,
        ),
        Description(
            label="Outcome-first",
            html=_render(
                opening=slots["promise"],
                lead=slots["hook"],
                bullets=inside,
                middle=[slots["credibility"], f"Who it is for: {slots['for_who']}"],
                close=[f"Who it is not for: {slots['not_for']}", slots["action"]],
            ),
            plain="",
            words=0,
        ),
        Description(
            label="Inside-the-book",
            html=_render(
                opening=slots["hook"],
                lead="What is inside:",
                bullets=inside,
                middle=[slots["promise"], f"Who it is for: {slots['for_who']}"],
                close=[slots["credibility"], slots["action"]],
            ),
            plain="",
            words=0,
        ),
    ]
    for variant in variants:
        variant.plain = _plain(variant.html)
        variant.words = len(variant.plain.split())
        variant.problems = audit_text(variant.plain)
        if len(variant.html) > DESCRIPTION_LIMIT:
            variant.problems.append(
                f"{len(variant.html)} characters, over KDP's {DESCRIPTION_LIMIT} limit"
            )
    return variants


def _render(opening: str, lead: str, bullets: list[str], middle: list[str], close: list[str]) -> str:
    parts = [f"<p><b>{_esc(lead)}</b></p>", f"<p>{_esc(opening)}</p>", "<ul>"]
    parts.extend(f"<li>{_esc(item)}</li>" for item in bullets)
    parts.append("</ul>")
    parts.extend(f"<p>{_esc(item)}</p>" for item in middle)
    parts.extend(f"<p>{_esc(item)}</p>" for item in close)
    return "".join(parts)


def _esc(text: str) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _plain(html: str) -> str:
    text = re.sub(r"<li>", "- ", html)
    text = re.sub(r"<[^>]+>", "\n", text)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "\n".join(lines)


def audit_text(text: str) -> list[str]:
    """Flag claims KDP's metadata rules and consumer-protection law punish."""
    problems: list[str] = []
    lower = text.lower()
    for claim in BANNED_CLAIMS:
        if claim in lower:
            problems.append(f"contains the unearned or unverifiable claim '{claim}'")
    if re.search(r"\b\d+\s*(day|week)\s*guarantee", lower):
        problems.append("promises a timed guarantee")
    if "free" in lower and "review" in lower:
        problems.append("ties 'free' to reviews, which reads as an incentivised-review offer")
    return problems


def keyword_report(title: str, subtitle: str, keywords: list[str]) -> tuple[list[str], list[str]]:
    """Audit the seven keyword slots. Returns (errors, advice)."""
    errors: list[str] = []
    advice: list[str] = []
    cleaned = [k.strip() for k in keywords if k and k.strip()]
    if len(cleaned) > 7:
        errors.append(f"{len(cleaned)} keywords given; KDP allows seven slots")
    if len(cleaned) < 7:
        advice.append(f"{7 - len(cleaned)} keyword slot(s) empty; each one is free reach")
    title_words = set(re.findall(r"[a-z]{4,}", (title + " " + subtitle).lower()))
    seen: set[str] = set()
    for keyword in cleaned:
        words = set(re.findall(r"[a-z]{4,}", keyword.lower()))
        if keyword.lower() in seen:
            errors.append(f"duplicate keyword '{keyword}'")
        seen.add(keyword.lower())
        if not words:
            errors.append(f"keyword '{keyword}' has no searchable word")
        overlap = words & title_words
        if words and len(overlap) == len(words):
            advice.append(
                f"'{keyword}' repeats only words already in the title; KDP already indexes those"
            )
        if len(keyword) > 50:
            advice.append(f"'{keyword}' is long; buyers type shorter phrases")
        if "," in keyword:
            errors.append(f"'{keyword}' contains a comma; put one phrase per slot")
        for banned in ("kindle", "amazon", "bestseller", "free", "new"):
            if banned in keyword.lower():
                errors.append(f"'{keyword}' uses '{banned}', which KDP forbids in metadata")
    return errors, advice


@dataclass
class Royalty:
    price: float
    plan: int
    list_royalty: float
    delivery: float
    net: float
    eligible: bool
    note: str


def royalty(price: float, file_mb: float, plan: int = 70, delivery_per_mb: float = DELIVERY_FEE_PER_MB) -> Royalty:
    """Royalty for one sale, on the plan you choose."""
    if price < 0:
        raise ListingError("price cannot be negative")
    if plan not in (35, 70):
        raise ListingError("plan must be 35 or 70")
    if plan == 70:
        eligible = ROYALTY_BAND[0] <= price <= ROYALTY_BAND[1]
        if not eligible:
            return Royalty(
                price=price,
                plan=plan,
                list_royalty=0.0,
                delivery=0.0,
                net=0.0,
                eligible=False,
                note=(
                    f"outside the {ROYALTY_BAND[0]:.2f}-{ROYALTY_BAND[1]:.2f} band for the 70% plan "
                    f"(checked {ROYALTY_CHECKED}); KDP pays 35% instead"
                ),
            )
        list_royalty = price * 0.70
        delivery = file_mb * delivery_per_mb
        return Royalty(
            price=price,
            plan=plan,
            list_royalty=round(list_royalty, 2),
            delivery=round(delivery, 2),
            net=round(list_royalty - delivery, 2),
            eligible=True,
            note=f"70% of list minus {file_mb:.2f} MB at ${delivery_per_mb:.2f}/MB delivery",
        )
    return Royalty(
        price=price,
        plan=35,
        list_royalty=round(price * 0.35, 2),
        delivery=0.0,
        net=round(price * 0.35, 2),
        eligible=True,
        note="35% of list, no delivery fee",
    )


def price_scenarios(price: float, file_mb: float) -> str:
    lines = [f"Price ${price:.2f}, file {file_mb:.2f} MB"]
    for plan in (70, 35):
        result = royalty(price, file_mb, plan)
        lines.append(
            f"  {plan}% plan: net ${result.net:.2f} per sale  ({result.note})"
        )
    lines.append(
        f"  Rates checked {ROYALTY_CHECKED}; KDP changes them, so confirm before pricing."
    )
    return "\n".join(lines)


def render_variants(variants: list[Description]) -> str:
    lines = ["KDP Description Variants", "========================", ""]
    for variant in variants:
        lines.append(f"--- {variant.label} ({variant.words} words, {len(variant.html)} chars) ---")
        if variant.problems:
            lines.append("PROBLEMS:")
            lines.extend(f"  - {problem}" for problem in variant.problems)
        lines.append("")
        lines.append(variant.plain)
        lines.append("")
    lines.append("Paste the chosen variant's HTML into KDP's description field, which accepts <p>, <b>, <ul>, <li> and <h4>.")
    return "\n".join(lines) + "\n"


# ── the metadata workbook ────────────────────────────────────────────────────
#
# `listing.json` holds the author's claims. This section turns them into the two
# things KDP actually asks for, and refuses to finish the job for them:
#
#   - the seven keyword slots and the description, checked against the rules;
#   - a copy-paste sheet of KDP's metadata fields, filled only where the project
#     already holds the answer.
#
# Nothing here writes a word of the description. Where a field is unknown it is
# written as [[NEEDED: ...]] so the author sees it and KDP cannot.

SLOTS = (
    ("hook", "The problem, in the reader's words"),
    ("promise", "What changes for the reader, stated plainly"),
    ("inside", "What is inside, as a list"),
    ("for_who", "Who this book is for"),
    ("not_for", "Who it is not for"),
    ("credibility", "Why you are the one telling it"),
    ("action", "The first action the reader can take"),
)

KEYWORD_SLOTS = 7


class ListingReport:
    """How complete the listing is, and what still has no answer.

    A slot counts as answered when it holds text the author wrote. A slot that
    holds a question is not answered: the init scaffold leaves the slots blank,
    and a blank field is the honest state of a listing nobody has written yet.
    """

    def __init__(self, spec: dict, title: str = "", subtitle: str = "") -> None:
        self.spec = spec or {}
        self.title = title
        self.subtitle = subtitle
        description = self.spec.get("description")
        self.slots = description if isinstance(description, dict) else {}
        raw_keywords = self.spec.get("keywords") or []
        self.keywords = [str(k).strip() for k in raw_keywords if str(k).strip()]

    # ── description ──

    def filled_slots(self) -> list[str]:
        out = []
        for name, _label in SLOTS:
            value = self.slots.get(name)
            if isinstance(value, list):
                if any(str(item).strip() for item in value):
                    out.append(name)
            elif isinstance(value, str) and value.strip():
                out.append(name)
        return out

    def missing_slots(self) -> list[str]:
        return [name for name, _label in SLOTS if name not in self.filled_slots()]

    def descriptions(self) -> tuple[list[Description], str]:
        """The three variants, or the reason they cannot be built yet."""
        missing = self.missing_slots()
        if missing:
            return [], (
                f"{len(missing)} description slot(s) still empty: "
                + ", ".join(missing)
                + ". The toolkit assembles your claims into three variants; it "
                "cannot supply the claims."
            )
        try:
            return build_descriptions(self.slots), ""
        except ListingError as error:
            return [], str(error)

    # ── keywords ──

    def keyword_errors(self) -> list[str]:
        errors, _advice = keyword_report(self.title, self.subtitle, self.keywords)
        return errors

    def keyword_advice(self) -> list[str]:
        _errors, advice = keyword_report(self.title, self.subtitle, self.keywords)
        return advice

    # ── the whole listing ──

    def blockers(self) -> list[str]:
        """Reasons this listing cannot be pasted into KDP yet. Empty means ready."""
        blockers: list[str] = []
        missing = self.missing_slots()
        if missing:
            blockers.append(
                f"{len(missing)} of {len(SLOTS)} description slots are empty: "
                + ", ".join(missing)
            )
        variants, problem = self.descriptions()
        if problem and not missing:
            blockers.append(problem)
        # The three variants are arrangements of the same slots, so one bad
        # claim appears in all of them. Report the claim once, not three times.
        for item in dict.fromkeys(item for variant in variants for item in variant.problems):
            blockers.append(f"description: {item}")
        if len(self.keywords) < KEYWORD_SLOTS:
            blockers.append(
                f"{len(self.keywords)} of {KEYWORD_SLOTS} keyword slots are filled; "
                "an empty slot is reach you are giving away"
            )
        for error in self.keyword_errors():
            blockers.append(f"keyword: {error}")
        return blockers

    def warnings(self) -> list[str]:
        return list(self.keyword_advice())

    @property
    def ready(self) -> bool:
        return not self.blockers()

    def summary(self) -> str:
        return (
            f"{len(self.filled_slots())}/{len(SLOTS)} description slots, "
            f"{len(self.keywords)}/{KEYWORD_SLOTS} keywords"
        )


def _cell(value: str) -> str:
    """One table cell, safe against pipes and newlines."""
    text = " ".join(str(value).split())
    return text.replace("|", "\\|") or "—"


def metadata_sheet(
    report: ListingReport,
    meta,
    *,
    price: float | None = None,
    file_mb: float | None = None,
    category: str = "",
) -> str:
    """A copy-paste sheet of KDP's metadata fields.

    Every value here comes from `book.json`, `listing.json` or the built EPUB.
    A field the project cannot fill is marked `[[NEEDED: ...]]`, which is
    visible in the browser, obvious in a diff, and impossible to paste into KDP
    by accident without noticing.
    """
    needs = "[[NEEDED: {}]]"
    rows: list[tuple[str, str, str]] = []

    rows.append(
        (
            "Title",
            meta.title or needs.format("the book's title"),
            "book.json",
        )
    )
    rows.append(
        (
            "Subtitle",
            meta.subtitle or needs.format("a subtitle, or leave this field empty in KDP"),
            "book.json",
        )
    )
    rows.append(("Author", meta.author or needs.format("your name or pen name"), "book.json"))
    if meta.series_name:
        series = meta.series_name
        if meta.series_number:
            series += f", book {meta.series_number}"
        rows.append(("Series", series, "book.json"))
    else:
        rows.append(("Series", "leave empty unless this is part of one", "—"))
    rows.append(
        (
            "Language",
            meta.language or "en",
            "book.json",
        )
    )
    rows.append(
        (
            "Categories",
            category or needs.format("one or two KDP categories, chosen from KDP's own list"),
            "your choice — KDP offers three",
        )
    )
    rows.append(
        (
            "Keywords",
            ", ".join(report.keywords) if report.keywords else needs.format("seven keyword phrases"),
            "listing.json",
        )
    )
    if price is None:
        rows.append(("Price", needs.format("a list price"), "listing.json / KDP"))
    else:
        rows.append(("Price", f"${price:.2f}", "listing.json"))
    if file_mb is not None:
        rows.append(("Delivery size", f"{file_mb:.2f} MB", "build/book.epub"))
    rows.append(
        (
            "Description",
            "paste one variant from the section below",
            "description slots",
        )
    )

    lines = [
        "# KDP metadata sheet",
        "",
        "Paste each value into the matching field in KDP's paperback or eBook",
        "setup. Anything marked `[[NEEDED: ...]]` is a question the toolkit will",
        "not answer for you: it is the one part of the listing that is a claim",
        "about your book, and a claim has to be yours.",
        "",
        "| Field | Value | Source |",
        "| --- | --- | --- |",
    ]
    for field_name, value, source in rows:
        lines.append(f"| {field_name} | {_cell(value)} | {_cell(source)} |")
    lines += ["", f"_{report.summary()}_", ""]
    return "\n".join(lines)


def sheet_markdown(
    report: ListingReport,
    meta,
    *,
    price: float | None = None,
    file_mb: float | None = None,
    category: str = "",
) -> str:
    """The whole deliverable: sheet, variants, keywords, royalties, blockers."""
    lines = [metadata_sheet(report, meta, price=price, file_mb=file_mb, category=category)]
    lines += ["---", "", "## Readiness", ""]
    blockers = report.blockers()
    warnings = report.warnings()
    if blockers:
        lines.append("**Not ready to paste.** The listing is missing or breaks the rules:")
        lines.append("")
        lines.extend(f"- {item}" for item in blockers)
    else:
        lines.append(
            "**Ready to paste.** Every slot is filled, seven keywords are set, and no "
            "claim in the description is one KDP or a trading-standards body would "
            "challenge. Whether the listing *sells* the book is not something this "
            "check can tell you."
        )
    if warnings:
        lines += ["", "Advisory:", ""]
        lines.extend(f"- {item}" for item in warnings)

    variants, problem = report.descriptions()
    lines += ["", "---", "", "## Description variants", ""]
    if problem:
        lines += [f"_{problem}_", ""]
        lines += ["", "### What each slot needs", ""]
        for name, label in SLOTS:
            value = report.slots.get(name)
            done = bool(value) if not isinstance(value, list) else bool(value)
            mark = "filled" if done else "**empty**"
            lines.append(f"- `{name}` — {label} ({mark})")
    else:
        lines += [
            "Three arrangements of your own claims. They differ in order and emphasis,",
            "never in substance, so none promises more than the others. Paste the",
            "chosen variant's HTML into KDP's description field.",
            "",
        ]
        for variant in variants:
            lines.append(f"### {variant.label} — {variant.words} words, {len(variant.html)} characters")
            if variant.problems:
                lines.append("")
                lines.extend(f"- {item}" for item in variant.problems)
            lines += ["", "```html", variant.html, "```", ""]

    lines += ["", "---", "", "## Keywords", ""]
    if report.keywords:
        for index, keyword in enumerate(report.keywords, start=1):
            lines.append(f"{index}. {keyword}")
    else:
        lines.append("_No keywords set._")
    empty = KEYWORD_SLOTS - len(report.keywords)
    if empty > 0:
        lines += [
            "",
            f"{empty} slot(s) empty. Each is a phrase a buyer might type; leaving",
            "one blank is reach given away, not caution.",
        ]

    if price is not None:
        lines += ["", "---", "", "## Royalties", "", "```"]
        lines.append(price_scenarios(price, file_mb if file_mb is not None else 1.0))
        lines.append("```")
        lines += [
            "",
            "These are arithmetic on the rates published on the date above, not a",
            "forecast. They say nothing about how many copies sell.",
            "",
        ]
    return "\n".join(lines)
