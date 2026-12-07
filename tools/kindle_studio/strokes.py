"""A geometric display face defined as strokes, not pixels.

Cover-sized type cannot come from a 5x7 bitmap: scaled up, every glyph becomes
a stack of blocks. This module draws letters as centre-line paths in a unit box
and strokes them at any size with round caps and joints, which gives clean
geometry at 1600 px and still reads in a 100 px thumbnail.

Geometry conventions, applied to every glyph without exception:

    y = 0.0 is the cap height, y = 1.0 is the baseline, y > 1 is a descender.
    Cap height is 1.0 and the x-height is 0.5, so lower case occupies y 0.5-1.0,
    ascenders start at 0.0 and descenders reach about 1.28.
    Angles are in degrees with 0 pointing right and 90 pointing DOWN, because
    the raster's y axis points down. A positive sweep therefore runs clockwise
    on screen. Every bowl is written to that single convention, since mixing
    conventions is what turns a "c" into a "u".
"""

from __future__ import annotations

import math

Path = list[tuple[float, float]]

# Default em advance, side bearings included. Most capitals and digits are
# drawn about 0.53 wide, so 0.60 leaves a sane right bearing; 0.66 opened a
# visible hole after every capital in a heading.
ADVANCE = 0.60
XT = 0.50  # x-height, as a y coordinate


def _arc(cx: float, cy: float, rx: float, ry: float, start: float, sweep: float, steps: int = 40) -> Path:
    """Sample an elliptical arc; see the module docstring for the convention."""
    return [
        (
            cx + rx * math.cos(math.radians(start + sweep * index / steps)),
            cy + ry * math.sin(math.radians(start + sweep * index / steps)),
        )
        for index in range(steps + 1)
    ]


def _s_curve(cx: float, top: float, bottom: float, amplitude: float, terminal: float) -> list[Path]:
    """An S as one sampled curve, with horizontal terminals at both ends.

    Two mirrored half-circles do not join: the upper arc ends at mid-height on
    the left, the lower one starts there too, and any rounding error opens a
    gap that reads as two brackets. A single sine curve cannot come apart, and
    its terminals are made horizontal by extending the first and last points.
    """
    steps = 64
    points: Path = [(cx + amplitude * terminal, top)]
    for index in range(steps + 1):
        t = index / steps
        points.append(
            (cx - amplitude * math.sin(2 * math.pi * t), top + (bottom - top) * t)
        )
    points.append((cx - amplitude * terminal, bottom))
    return [points]


def _ellipse(cx: float, cy: float, rx: float, ry: float, steps: int = 56) -> Path:
    return _arc(cx, cy, rx, ry, 0, 360, steps)


def _open(cx: float, cy: float, rx: float, ry: float, opening: float, gap: float) -> Path:
    """A bowl or C-shape with a gap centred on `opening` degrees.

    Written this way, "open to the right" is `_open(..., 0, 120)` and "open to
    the left" is `_open(..., 180, 120)`, which is how these shapes are actually
    described. Deriving every curved glyph from one constructor is what stops
    the mirrors and the accidental "u"-for-"c" that hand-written angles caused.
    """
    return _arc(cx, cy, rx, ry, opening + gap / 2, 360 - gap)


# ── capitals ──────────────────────────────────────────────────────────────────

GLYPHS: dict[str, list[Path]] = {
    "A": [[(0.00, 1.00), (0.28, 0.00), (0.56, 1.00)], [(0.11, 0.66), (0.45, 0.66)]],
    "B": [
        [(0.03, 0.00), (0.03, 1.00)],
        [(0.03, 0.00), (0.28, 0.00)],
        _arc(0.28, 0.26, 0.23, 0.26, -90, 180),
        [(0.03, 0.52), (0.28, 0.52)],
        _arc(0.28, 0.74, 0.25, 0.26, -90, 180),
        [(0.03, 1.00), (0.28, 1.00)],
    ],
    "C": [_open(0.35, 0.50, 0.33, 0.50, 0, 125)],
    "D": [
        [(0.03, 0.00), (0.03, 1.00)],
        [(0.03, 0.00), (0.22, 0.00)],
        _arc(0.22, 0.50, 0.33, 0.50, -90, 180),
        [(0.03, 1.00), (0.22, 1.00)],
    ],
    "E": [
        [(0.54, 0.00), (0.03, 0.00), (0.03, 1.00), (0.54, 1.00)],
        [(0.03, 0.52), (0.44, 0.52)],
    ],
    "F": [[(0.54, 0.00), (0.03, 0.00), (0.03, 1.00)], [(0.03, 0.52), (0.44, 0.52)]],
    "G": [
        _open(0.30, 0.50, 0.28, 0.50, 0, 62),
        [(0.54, 0.78), (0.54, 0.56), (0.34, 0.56)],
    ],
    "H": [[(0.03, 0.00), (0.03, 1.00)], [(0.55, 0.00), (0.55, 1.00)], [(0.03, 0.52), (0.55, 0.52)]],
    "I": [[(0.10, 0.00), (0.10, 1.00)]],
    "J": [[(0.50, 0.00), (0.50, 0.74)] + _arc(0.27, 0.74, 0.23, 0.24, 0, 160)[1:]],
    "K": [
        [(0.03, 0.00), (0.03, 1.00)],
        [(0.54, 0.00), (0.03, 0.56)],
        [(0.20, 0.42), (0.56, 1.00)],
    ],
    "L": [[(0.03, 0.00), (0.03, 1.00), (0.52, 1.00)]],
    "M": [[(0.02, 1.00), (0.02, 0.00), (0.30, 0.64), (0.58, 0.00), (0.58, 1.00)]],
    "N": [[(0.03, 1.00), (0.03, 0.00), (0.55, 1.00), (0.55, 0.00)]],
    "O": [_ellipse(0.29, 0.50, 0.27, 0.50)],
    "P": [
        [(0.03, 0.00), (0.03, 1.00)],
        [(0.03, 0.00), (0.28, 0.00)],
        _arc(0.28, 0.29, 0.24, 0.29, -90, 180),
        [(0.03, 0.58), (0.28, 0.58)],
    ],
    "Q": [_ellipse(0.29, 0.50, 0.27, 0.50), [(0.38, 0.76), (0.58, 1.02)]],
    "R": [
        [(0.03, 0.00), (0.03, 1.00)],
        [(0.03, 0.00), (0.28, 0.00)],
        _arc(0.28, 0.29, 0.24, 0.29, -90, 180),
        [(0.03, 0.58), (0.28, 0.58)],
        [(0.26, 0.60), (0.56, 1.00)],
    ],
    "S": _s_curve(0.28, 0.01, 0.97, 0.24, 0.30),
    "T": [[(0.00, 0.00), (0.56, 0.00)], [(0.28, 0.00), (0.28, 1.00)]],
    "U": [[(0.03, 0.00), (0.03, 0.72)] + _arc(0.29, 0.72, 0.26, 0.28, 180, -180)[1:] + [(0.55, 0.00)]],
    "V": [[(0.00, 0.00), (0.28, 1.00), (0.56, 0.00)]],
    "W": [[(0.00, 0.00), (0.14, 1.00), (0.30, 0.36), (0.46, 1.00), (0.60, 0.00)]],
    "X": [[(0.02, 0.00), (0.54, 1.00)], [(0.54, 0.00), (0.02, 1.00)]],
    "Y": [[(0.01, 0.00), (0.28, 0.52), (0.55, 0.00)], [(0.28, 0.52), (0.28, 1.00)]],
    "Z": [[(0.03, 0.00), (0.54, 0.00), (0.03, 1.00), (0.54, 1.00)]],
    "0": [_ellipse(0.28, 0.50, 0.24, 0.50)],
    "1": [[(0.06, 0.16), (0.24, 0.00), (0.24, 1.00)], [(0.06, 1.00), (0.44, 1.00)]],
    "2": [
        _open(0.28, 0.31, 0.24, 0.29, 135, 110) + [(0.05, 1.00), (0.53, 1.00)]
    ],
    "3": [
        _open(0.25, 0.26, 0.26, 0.26, 180, 110),
        _open(0.25, 0.74, 0.27, 0.26, 180, 110),
    ],
    "4": [[(0.42, 1.00), (0.42, 0.00), (0.00, 0.68), (0.56, 0.68)]],
    "5": [
        [(0.52, 0.00), (0.09, 0.00), (0.06, 0.40)]
        + _open(0.28, 0.68, 0.26, 0.32, 180, 110)[1:]
    ],
    "6": [
        _arc(0.28, 0.30, 0.23, 0.30, 20, -220),
        _ellipse(0.28, 0.72, 0.25, 0.28),
    ],
    "7": [[(0.01, 0.00), (0.55, 0.00), (0.18, 1.00)]],
    "8": [
        _ellipse(0.28, 0.26, 0.22, 0.26),
        _ellipse(0.28, 0.74, 0.26, 0.26),
    ],
    "9": [
        _ellipse(0.28, 0.28, 0.25, 0.28),
        [(0.53, 0.30), (0.53, 0.64)] + _arc(0.28, 0.74, 0.25, 0.26, 0, 150)[1:],
    ],
    ".": [_ellipse(0.12, 0.94, 0.055, 0.055, 10)],
    ",": [[(0.15, 0.88), (0.08, 1.12)]],
    "-": [[(0.10, 0.58), (0.46, 0.58)]],
    ":": [_ellipse(0.12, 0.30, 0.05, 0.05, 10), _ellipse(0.12, 0.86, 0.05, 0.05, 10)],
    ";": [_ellipse(0.12, 0.34, 0.05, 0.05, 10), [(0.15, 0.80), (0.08, 1.04)]],
    # The quote marks carry their own narrow advance, so they sit near the
    # left of the box; drawn at 0.28 they left a gap in "won't" and "it's".
    "'": [[(0.09, 0.00), (0.07, 0.20)]],
    '"': [[(0.08, 0.00), (0.06, 0.20)], [(0.24, 0.00), (0.22, 0.20)]],
    "!": [[(0.12, 0.00), (0.12, 0.70)], _ellipse(0.12, 0.94, 0.055, 0.055, 10)],
    "\u00df": [
        # The eszett is a stem with a bowl at the top and a second bowl at the
        # foot, like a long s fused to a z. Borrowing B and adding a stroke read
        # as a slashed B, which is a different letter in nobody's alphabet.
        # Narrow on purpose. At 0.48 wide the upper bowl crowded the following
        # letter and "Straße" read as "StraBe" with a ligature.
        [(0.05, XT), (0.05, 1.00)],
        _arc(0.22, 0.38, 0.17, 0.23, 180, 180),
        _arc(0.19, 0.77, 0.14, 0.21, 180, 180),
        [(0.05, 1.00), (0.20, 1.00)],
    ],
    "\u00bf": [
        # The inverted question mark is the question mark turned upside down:
        # the dot sits at the top and the hook opens below the midline.
        _open(0.28, 0.76, 0.23, 0.27, 135, 110) + [(0.28, 0.30)],
        _ellipse(0.28, 0.08, 0.055, 0.055, 10),
    ],
    "¡": [
        [(0.12, 1.00), (0.12, 0.30)],
        _ellipse(0.12, 0.06, 0.055, 0.055, 10),
    ],
    "?": [
        _open(0.28, 0.27, 0.23, 0.27, 135, 110) + [(0.28, 0.74)],
        _ellipse(0.28, 0.94, 0.055, 0.055, 10),
    ],
    "&": [
        _open(0.27, 0.24, 0.21, 0.24, 300, 90),
        [(0.36, 0.44), (0.10, 0.68), (0.26, 0.80), (0.54, 0.62)],
        [(0.26, 0.80), (0.50, 1.00)],
    ],
    "/": [[(0.05, 1.00), (0.47, 0.00)]],
    # Parens are narrow. An arc bowing 0.38 outside a 0.32 box collides with
    # the glyphs on either side, so the bow is 0.22 and the advance 0.42.
    # The closing paren is the 240-degree mirror of the opening one; the old
    # 120-degree sweep drew only a stub and the pair looked mismatched.
    "(": [_arc(0.29, 0.50, 0.22, 0.60, -60, -240)],
    ")": [_arc(0.13, 0.50, 0.22, 0.60, 240, 240)],
    "+": [[(0.28, 0.30), (0.28, 0.82)], [(0.03, 0.56), (0.53, 0.56)]],
    "*": [[(0.28, 0.02), (0.28, 0.30)], [(0.06, 0.10), (0.50, 0.22)], [(0.50, 0.10), (0.06, 0.22)]],
    "_": [[(0.02, 1.06), (0.54, 1.06)]],
    "=": [[(0.06, 0.44), (0.50, 0.44)], [(0.06, 0.66), (0.50, 0.66)]],
    " ": [],
}

# ── lower case ────────────────────────────────────────────────────────────────

GLYPHS.update(
    {
        "a": [
            _ellipse(0.25, 0.75, 0.20, 0.25),
            [(0.45, XT), (0.45, 1.00)],
        ],
        "b": [
            [(0.04, 0.02), (0.04, 1.00)],
            _ellipse(0.27, 0.75, 0.21, 0.25),
        ],
        "c": [_open(0.26, 0.75, 0.22, 0.25, 0, 125)],
        "d": [
            [(0.48, 0.02), (0.48, 1.00)],
            _ellipse(0.25, 0.75, 0.21, 0.25),
        ],
        "e": [
            [(0.05, 0.72), (0.48, 0.72)],
            _open(0.27, 0.75, 0.21, 0.25, 35, 120),
        ],
        "f": [
            [(0.44, 0.12), (0.34, 0.02), (0.24, 0.06), (0.22, 0.14), (0.22, 1.00)],
            [(0.05, 0.52), (0.42, 0.52)],
        ],
        "g": [
            _ellipse(0.26, 0.75, 0.21, 0.25),
            [(0.47, XT), (0.47, 1.12), (0.37, 1.26), (0.15, 1.24)],
        ],
        "h": [
            [(0.04, 0.02), (0.04, 1.00)],
            _arc(0.25, 0.72, 0.21, 0.22, 180, 180),
            [(0.46, 0.72), (0.46, 1.00)],
        ],
        "i": [
            [(0.10, 0.56), (0.10, 1.00)],
            _ellipse(0.10, 0.30, 0.05, 0.05, 10),
        ],
        "j": [
            [(0.15, 0.56), (0.15, 1.14), (0.05, 1.26), (0.00, 1.20)],
            _ellipse(0.15, 0.30, 0.05, 0.05, 10),
        ],
        "k": [
            [(0.04, 0.02), (0.04, 1.00)],
            [(0.44, 0.54), (0.06, 0.80)],
            [(0.22, 0.72), (0.48, 1.00)],
        ],
        "l": [[(0.06, 0.02), (0.06, 0.96), (0.18, 1.00)]],
        "m": [
            [(0.04, XT), (0.04, 1.00)],
            _arc(0.19, 0.72, 0.15, 0.22, 180, 180),
            _arc(0.43, 0.72, 0.15, 0.22, 180, 180),
            [(0.34, 0.72), (0.34, 0.94)],
            [(0.58, 0.72), (0.58, 1.00)],
        ],
        "n": [
            [(0.04, XT), (0.04, 1.00)],
            _arc(0.25, 0.72, 0.21, 0.22, 180, 180),
            [(0.46, 0.72), (0.46, 1.00)],
        ],
        "o": [_ellipse(0.26, 0.75, 0.22, 0.25)],
        "p": [
            [(0.04, XT), (0.04, 1.28)],
            _ellipse(0.27, 0.75, 0.21, 0.25),
        ],
        "q": [
            [(0.48, XT), (0.48, 1.28)],
            _ellipse(0.25, 0.75, 0.21, 0.25),
        ],
        "r": [
            [(0.05, XT), (0.05, 1.00)],
            # The shoulder rises from the stem and turns over to the right, then
            # drops a little for the terminal. Sweeping down instead (the old
            # -86) built a bowl bottom and read as a tap symbol.
            _arc(0.24, 0.72, 0.19, 0.22, 180, 150),
        ],
        "s": _s_curve(0.26, 0.51, 0.99, 0.21, 0.30),
        "t": [
            [(0.24, 0.14), (0.24, 0.94), (0.36, 1.00)],
            [(0.05, 0.52), (0.44, 0.52)],
        ],
        "u": [
            [(0.05, XT), (0.05, 0.78)] + _arc(0.25, 0.78, 0.20, 0.22, 180, -180)[1:] + [(0.45, XT)],
            [(0.45, 1.00), (0.45, 1.00)],
        ],
        "v": [[(0.03, XT), (0.27, 1.00), (0.51, XT)]],
        "w": [[(0.01, XT), (0.15, 1.00), (0.29, 0.62), (0.43, 1.00), (0.57, XT)]],
        "x": [[(0.04, XT), (0.48, 1.00)], [(0.48, XT), (0.04, 1.00)]],
        "y": [[(0.03, XT), (0.28, 1.00)], [(0.50, XT), (0.20, 1.10), (0.10, 1.24)]],
        "z": [[(0.05, XT), (0.46, XT), (0.05, 1.00), (0.46, 1.00)]],
    }
)

# Advance widths in em. Narrow letters are set tight so a word reads as a word
# rather than as a row of letters.
ADVANCES: dict[str, float] = {
    "i": 0.22, "j": 0.30, "l": 0.26, "t": 0.44, "f": 0.42, "r": 0.43,
    "m": 0.66, "w": 0.62, " ": 0.34, ".": 0.24, ",": 0.24, ":": 0.24,
    ";": 0.24, "\u00bf": 0.56, "\u00a1": 0.24, "\u00df": 0.45, "'": 0.20, '"': 0.42, "!": 0.24, "I": 0.22, "M": 0.66,
    "W": 0.68, "-": 0.44, "(": 0.42, ")": 0.42, "/": 0.54, "1": 0.50,
    "c": 0.46, "s": 0.50, "z": 0.50, "a": 0.54, "e": 0.54, "o": 0.54,
    "b": 0.54, "d": 0.54, "g": 0.54, "p": 0.54, "q": 0.54, "n": 0.54,
    "u": 0.54, "h": 0.52, "k": 0.50, "v": 0.54, "y": 0.52, "x": 0.50,
}

MISSING: list[Path] = [
    [(0.03, 0.00), (0.53, 0.00), (0.53, 1.00), (0.03, 1.00), (0.03, 0.00)]
]


# Typographic characters that map onto a glyph this face already draws, so a
# manuscript or a title with curly quotes and dashes still sets cleanly.
SUBSTITUTES = {
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"',
    "\u2013": "-", "\u2014": "-", "\u2212": "-",
    "\u00b7": ".", "\u2022": "-",
}


# ── accents ───────────────────────────────────────────────────────────────────
# A book titled "café" or "Straße" must not render a box. Rather than draw every
# accented letter, the mark is composed over a base glyph it already has, which
# is also how a type designer would describe it. Marks overwrite the base's
# original dot where one exists.

# mark: (centre x, half-width). The y is derived from the base glyph: an accent
# sits just above the x-height on a lowercase letter and just above the cap
# height on a capital, which is where a type designer would put it.
ACCENT_MARKS: dict[str, tuple[float, float]] = {
    "acute": (0.24, 0.055),
    "grave": (0.24, 0.055),
    "circumflex": (0.24, 0.065),
    "diaeresis": (0.24, 0.075),
    "tilde": (0.24, 0.075),
    "ring": (0.24, 0.040),
}

ACCENT_GAP = 0.13  # clearance between the base's height and the mark's centre

# (base character, mark) for each precomposed letter this face can build.
# Ø, Ł and ß are drawn rather than composed: they are not a base plus a mark.
ACCENTED: dict[str, str] = {
    "á": ("a", "acute"), "à": ("a", "grave"), "â": ("a", "circumflex"),
    "ä": ("a", "diaeresis"), "ã": ("a", "tilde"), "å": ("a", "ring"),
    "é": ("e", "acute"), "è": ("e", "grave"), "ê": ("e", "circumflex"),
    "ë": ("e", "diaeresis"),
    "í": ("i", "acute"), "ì": ("i", "grave"), "î": ("i", "circumflex"),
    "ï": ("i", "diaeresis"),
    "ó": ("o", "acute"), "ò": ("o", "grave"), "ô": ("o", "circumflex"),
    "ö": ("o", "diaeresis"), "õ": ("o", "tilde"),
    "ú": ("u", "acute"), "ù": ("u", "grave"), "û": ("u", "circumflex"),
    "ü": ("u", "diaeresis"),
    "ý": ("y", "acute"), "ÿ": ("y", "diaeresis"),
    "ñ": ("n", "tilde"), "ç": ("c", "acute"),
    "Á": ("A", "acute"), "À": ("A", "grave"), "Â": ("A", "circumflex"),
    "Ä": ("A", "diaeresis"), "Ã": ("A", "tilde"), "Å": ("A", "ring"),
    "É": ("E", "acute"), "È": ("E", "grave"), "Ê": ("E", "circumflex"),
    "Ë": ("E", "diaeresis"),
    "Í": ("I", "acute"), "Ì": ("I", "grave"), "Î": ("I", "circumflex"),
    "Ï": ("I", "diaeresis"),
    "Ó": ("O", "acute"), "Ò": ("O", "grave"), "Ô": ("O", "circumflex"),
    "Ö": ("O", "diaeresis"), "Õ": ("O", "tilde"),
    "Ú": ("U", "acute"), "Ù": ("U", "grave"), "Û": ("U", "circumflex"),
    "Ü": ("U", "diaeresis"),
    "Ý": ("Y", "acute"),
    "Ñ": ("N", "tilde"),
    # Polish and Croatian diacritics are a base with a stroke through it rather
    # than a mark above, so they get their own small constructor below.
}


def _mark(kind: str, cx: float, cy: float, half: float) -> list[Path]:
    """The accent itself, drawn above the base glyph's cap line."""
    if kind == "acute":
        return [[(cx - half, cy + half), (cx + half, cy - half * 0.6)]]
    if kind == "grave":
        return [[(cx - half, cy - half * 0.6), (cx + half, cy + half)]]
    if kind == "circumflex":
        return [[(cx - half, cy + half * 0.8), (cx, cy - half), (cx + half, cy + half * 0.8)]]
    if kind == "diaeresis":
        r = half * 0.42
        return [
            _ellipse(cx - half * 0.55, cy, r, r, 8),
            _ellipse(cx + half * 0.55, cy, r, r, 8),
        ]
    if kind == "tilde":
        # A sine wave with real amplitude: at 0.030 it read as a macron, which
        # is a different accent in Portuguese and a different letter in Spanish.
        steps = 28
        return [
            [
                (
                    cx - half + 2 * half * i / steps,
                    cy - 0.075 * math.sin(math.pi * 2.0 * i / steps),
                )
                for i in range(steps + 1)
            ]
        ]
    if kind == "ring":
        return [_ellipse(cx, cy, half, half * 0.75, 14)]
    return []


def accented_paths(char: str) -> list[Path] | None:
    """A base glyph with its accent composed above it, or None if unsupported."""
    spec = ACCENTED.get(char)
    if spec is None:
        return None
    base_char, mark = spec
    base = GLYPHS.get(base_char)
    if base is None:
        return None
    cx, half = ACCENT_MARKS[mark]
    # Lowercase letters are accented over the x-height, capitals over the cap.
    top = XT if base_char.islower() else 0.0
    cy = top - ACCENT_GAP
    # Drop the dot of i or j: it would collide with the accent.
    paths = [path for path in base if not _is_dot(path, base_char)]
    return list(paths) + _mark(mark, cx, cy, half)


STROKED: dict[str, tuple[str, str]] = {
    "ź": ("z", "acute"),
    "ł": ("l", "bar"), "Ł": ("L", "bar"),
    "ø": ("o", "slash"), "Ø": ("O", "slash"),
    "đ": ("d", "bar"), "Đ": ("D", "bar"),
}


def stroked_paths(char: str) -> list[Path] | None:
    """A base glyph with a stroke through it, for the letters accents stack."""
    spec = STROKED.get(char)
    if spec is None:
        return None
    base_char, kind = spec
    base = GLYPHS.get(base_char)
    if base is None:
        return None
    if kind == "bar":
        return list(base) + [[(0.02, 0.46), (0.40, 0.46)]]
    if kind == "acute":
        # A lowercase base with an accent above, the same way ACCENTED works.
        cx, half = ACCENT_MARKS["acute"]
        return list(base) + _mark("acute", cx, XT - ACCENT_GAP, half)
    # A slash runs the height of the bowl at the same angle as "/".
    return list(base) + [[(0.48, 0.28), (0.04, 1.24)]]


def _is_dot(path: Path, base_char: str) -> bool:
    """True for the tittle of an i or a j, which an accent replaces.

    Matched by position rather than point count: the dot is an ellipse sampled
    into eleven points, and any letter with every point above the x-height is a
    dot, whatever it was built from.
    """
    if base_char not in {"i", "j"}:
        return False
    # The tittle is a small closed ring: tightly bounded in both axes. Accent
    # marks share its height but span much wider, so measuring the box tells
    # them apart where counting points does not.
    xs = [point[0] for point in path]
    ys = [point[1] for point in path]
    return (
        max(ys) < XT
        and (max(xs) - min(xs)) < 0.18
        and (max(ys) - min(ys)) < 0.18
    )


def paths(char: str) -> list[Path]:
    """Centre-line paths for one character, case preserved."""
    if char in GLYPHS:
        return GLYPHS[char]
    if char in SUBSTITUTES:
        return GLYPHS[SUBSTITUTES[char]]
    composed = accented_paths(char)
    if composed is not None:
        return composed
    stroked = stroked_paths(char)
    if stroked is not None:
        return stroked
    return GLYPHS.get(char.upper(), MISSING)


def advance(char: str) -> float:
    """Em advance for one character."""
    if char in ADVANCES:
        return ADVANCES[char]
    composed = ACCENTED.get(char)
    if composed is not None:
        return advance(composed[0])
    if char == "\u00df":
        return 0.45
    stroked = STROKED.get(char)
    if stroked is not None:
        return advance(stroked[0])
    if char.islower():
        return 0.56
    return ADVANCE


def measure(text: str, size: float, tracking: float, condense: float = 1.0) -> float:
    """Width of a string, in the same units as `size`."""
    if not text:
        return 0.0
    total = sum(advance(char) * condense + tracking for char in text)
    return total * size - tracking * size


def covers(chars: str) -> str:
    """Characters in `chars` this face cannot draw, for a build-time check."""
    return "".join(
        sorted(
            {
                char
                for char in chars
                if char not in GLYPHS
                and char not in SUBSTITUTES
                and char not in ACCENTED
                and char not in STROKED
                and not char.isspace()
            }
        )
    )
