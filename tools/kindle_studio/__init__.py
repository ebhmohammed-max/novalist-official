"""Kindle Author Studio: deterministic ebook production for a Kindle launch.

Nothing in this package writes prose for the author. It builds the parts of a
book that can be built from the author's own material: figures, a cover, the
EPUB container, front and back matter, validation, scorecards, the provenance
log and the KDP listing kit.
"""

__all__ = [
    "cover",
    "epub",
    "figures",
    "listing",
    "manuscript",
    "matter",
    "provenance",
    "report",
    "scorecards",
    "validate",
]
