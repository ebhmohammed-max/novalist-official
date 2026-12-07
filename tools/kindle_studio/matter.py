"""Generate front matter, back matter and the navigation the author should not
have to hand-type.

Everything here is either derived from the book's own metadata or written from
fixed templates. No generative model composes prose for the manuscript; the
pages are boilerplate whose wording the author reviews and may edit through the
`overrides` block in book.json before the file is built.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass

from .manuscript import Chapter, Document


@dataclass
class BookMeta:
    title: str = ""
    subtitle: str = ""
    author: str = ""
    language: str = "en"
    book_code: str = "KAS-000"
    edition: str = "First edition"
    year: int = 0
    copyright_holder: str = ""
    website: str = ""
    isbn: str = ""
    series_name: str = ""
    series_number: str = ""
    disclaimer: str = ""
    ai_text_disclosure: str = ""
    ai_image_disclosure: str = ""
    overrides: dict[str, str] | None = None

    def __post_init__(self) -> None:
        if not self.year:
            self.year = _dt.date.today().year
        if not self.copyright_holder:
            self.copyright_holder = self.author

    def override(self, key: str) -> str | None:
        if not self.overrides:
            return None
        value = self.overrides.get(key)
        return value.strip() if isinstance(value, str) and value.strip() else None


DEFAULT_DISCLAIMER = (
    "This book is provided for general information and educational purposes only. "
    "It is not professional advice, and it is not a substitute for advice from a "
    "qualified professional who knows your situation. The author and publisher "
    "accept no liability for any loss or damage arising from the use of, or "
    "reliance on, anything in this book. Names and details in examples have been "
    "changed where needed to protect privacy, and any resemblance to a specific "
    "person is coincidental."
)


def copyright_page(meta: BookMeta) -> str:
    override = meta.override("copyright")
    if override:
        return override
    lines = [
        f"{meta.title}",
    ]
    if meta.subtitle:
        lines.append(meta.subtitle)
    lines.append("")
    lines.append(f"Copyright {meta.year} {meta.copyright_holder}. All rights reserved.")
    lines.append("")
    lines.append(
        "No part of this book may be reproduced, distributed, or transmitted in any "
        "form or by any means without the prior written permission of the copyright "
        "holder, except for brief quotations in a review or in accordance with "
        "applicable copyright law."
    )
    lines.append("")
    lines.append(f"{meta.edition}.")
    if meta.isbn:
        lines.append(f"ISBN: {meta.isbn}")
    lines.append("")
    disclaimer = meta.disclaimer or DEFAULT_DISCLAIMER
    if disclaimer:
        lines.append(disclaimer)
        lines.append("")
    if meta.ai_text_disclosure:
        lines.append(meta.ai_text_disclosure)
        lines.append("")
    if meta.ai_image_disclosure:
        lines.append(meta.ai_image_disclosure)
        lines.append("")
    if meta.website:
        lines.append(meta.website)
    return "\n\n".join(lines) + "\n"


def title_page(meta: BookMeta) -> str:
    parts = [f"# {meta.title}", meta.subtitle] if meta.subtitle else [f"# {meta.title}"]
    parts.append(meta.author)
    if meta.series_name:
        series = meta.series_name
        if meta.series_number:
            series = f"{series}, Book {meta.series_number}"
        parts.append(series)
    return "\n\n".join(part for part in parts if part) + "\n"


def chapter_html(chapter: Chapter, renderer) -> str:
    """Render one chapter's blocks to XHTML using the provided renderer."""
    body = renderer(chapter.blocks)
    return (
        f'<section epub:type="chapter" class="chapter">'
        f'<h1 class="chapter-title">{_escape(chapter.title)}</h1>{body}</section>'
    )


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def toc_entries(document: Document) -> list[tuple[str, str, int]]:
    """(label, anchor id, level) for the in-book table of contents."""
    entries: list[tuple[str, str, int]] = [("Title Page", "titlepage", 1)]
    entries.append(("Copyright", "copyright", 1))
    for chapter in document.front:
        entries.append((chapter.title, _slug(chapter.title), 1))
    entries.append(("Contents", "toc", 1))
    for chapter in document.body:
        entries.append((chapter.title, _slug(chapter.title), 1))
    for chapter in document.back:
        entries.append((chapter.title, _slug(chapter.title), 1))
    return entries


def _slug(title: str) -> str:
    keep = [ch.lower() if ch.isalnum() else "-" for ch in title]
    slug = "".join(keep)
    while "--" in slug:
        slug = slug.replace("--", "-")
    return "ch-" + slug.strip("-")[:48]
