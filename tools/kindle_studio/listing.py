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
