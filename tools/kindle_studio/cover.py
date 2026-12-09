"""Cover forge: typographic ebook covers at KDP's exact 1.6:1 ratio.

Everything is drawn from text and geometry on the same raster canvas used for
figures, so a cover ships with no font licence, no stock-image licence, and no
AI-generated imagery to disclose.

The composition is zone-based rather than flowed, because a cover is a poster:
a fixed grid places the kicker, the title block, the graphic field and the
author line, so the design holds at any title length instead of leaving a hole
in the middle. Three concepts are produced per run so the author compares them.

This is a deterministic concept-and-test engine, not a substitute for a human
designer. It gives an author with no budget a launch-ready typographic cover,
plus the two tests that actually predict cover failure: the 100 px thumbnail and
the grayscale e-ink view. docs/kindle-studio.md says plainly when to hand the
chosen concept to a designer instead.
"""

from __future__ import annotations

from dataclasses import dataclass

from .raster import RGB, Canvas, contrast_ratio, hex_rgb, mix

KDP_WIDTH = 1600
KDP_HEIGHT = 2560
MARGIN = 150

COVER_PALETTES: dict[str, dict[str, str]] = {
    "midnight": {
        "ground": "#111a2e",
        "text": "#f6f1e4",
        "accent": "#d8a33c",
        "accent_text": "#111a2e",
        "muted": "#9aa7bd",
    },
    "paper": {
        "ground": "#f4efe3",
        "text": "#1d1a15",
        "accent": "#8a3b2a",
        "accent_text": "#f4efe3",
        "muted": "#6b6355",
    },
    "jade": {
        "ground": "#0f2a26",
        "text": "#eef6f2",
        "accent": "#7fc4a8",
        "accent_text": "#0f2a26",
        "muted": "#9dbfb2",
    },
    "graphite": {
        "ground": "#20232a",
        "text": "#f2f2f2",
        "accent": "#e0533d",
        "accent_text": "#20232a",
        "muted": "#a8adb8",
    },
    "cobalt": {
        "ground": "#12347a",
        "text": "#f4f7ff",
        "accent": "#ffd24a",
        "accent_text": "#12347a",
        "muted": "#a9bbe6",
    },
}

LAYOUTS = ("bar", "frame", "stack", "grid", "band")


class CoverError(ValueError):
    """Raised when a cover spec cannot produce a legible, compliant cover."""


@dataclass
class Cover:
    concept: str
    layout: str
    palette: str
    png: bytes
    title_scale: float
    title_lines: list[str]
    min_contrast: float
    thumbnail: bytes = b""


@dataclass
class _Spec:
    concept: str
    layout: str
    palette: str
    title_lines: list[str]
    subtitle: str
    author: str
    kicker: str
    tagline: str


def _spec_from(name: str, data: dict) -> _Spec:
    layout = data.get("layout")
    if layout not in LAYOUTS:
        raise CoverError(f"{name}: layout must be one of {', '.join(LAYOUTS)}")
    palette = data.get("palette")
    if palette not in COVER_PALETTES:
        from .figures import PALETTES as FIGURE_PALETTES

        hint = ""
        if palette in FIGURE_PALETTES:
            hint = f"; {palette!r} is a figure palette, and covers have their own. "
        else:
            hint = "; "
        raise CoverError(
            f"{name}: unknown palette {palette!r}{hint}"
            f"cover palettes are {', '.join(sorted(COVER_PALETTES))}"
        )
    lines = data.get("title_lines")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 4:
        raise CoverError(f"{name}: title_lines must be a list of 1 to 4 lines")
    for line in lines:
        if not isinstance(line, str) or not line.strip():
            raise CoverError(f"{name}: every title line needs text")
        if len(line.strip()) > 24:
            raise CoverError(
                f"{name}: '{line.strip()}' is over 24 characters; split it across "
                "title_lines so the title still reads in a 100 px thumbnail"
            )
    author = data.get("author")
    if not isinstance(author, str) or not author.strip():
        raise CoverError(f"{name}: author is required and must match the KDP metadata")
    return _Spec(
        concept=name,
        layout=layout,
        palette=palette,
        title_lines=[line.strip() for line in lines],
        subtitle=str(data.get("subtitle", "")).strip(),
        author=author.strip(),
        kicker=str(data.get("kicker", "")).strip(),
        tagline=str(data.get("tagline", "")).strip(),
    )


def _title_geometry(lines: list[str], zone_height: int) -> tuple[int, float]:
    """Largest size and leading that fit the longest line in the title zone."""
    from . import strokes

    usable = KDP_WIDTH - MARGIN * 2
    longest = max(len(line) for line in lines)
    for size in range(360, 60, -6):
        if strokes.measure(longest * "H", size, TRACKING) * CONDENSE <= usable:
            leading = size * 0.26
            if len(lines) * (size + leading) - leading <= zone_height:
                return size, leading
    raise CoverError(
        "the title cannot be set large enough to read in a thumbnail; shorten the "
        "title or split it across more title_lines"
    )


def prepare(specs: list[dict]) -> list[Cover]:
    """Render every concept."""
    if not specs:
        raise CoverError("no cover concepts given")
    return [
        _render(_spec_from(str(spec.get("concept") or f"concept-{i}"), spec))
        for i, spec in enumerate(specs, 1)
    ]


# Fixed vertical grid, in pixels, of the 2560-high cover. Baselines, not tops.
BAND_TOP = 360
ZONE_KICKER = 268
ZONE_SUBTITLE_GAP = 96
ZONE_GRAPHIC = (1760, 2160)
ZONE_AUTHOR = 2340
TITLE_GAP_ABOVE = 62
TITLE_GAP_BELOW = 64


def _render(spec: _Spec) -> Cover:
    colors = COVER_PALETTES[spec.palette]
    ground = hex_rgb(colors["ground"])
    text = hex_rgb(colors["text"])
    accent = hex_rgb(colors["accent"])
    accent_text = hex_rgb(colors["accent_text"])
    muted = hex_rgb(colors["muted"])

    inverted = spec.layout in {"stack", "band"}
    kicker_in_band = bool(spec.kicker) and inverted

    # Title geometry is fitted to the space between the band top and the
    # subtitle, so a long title never pushes the subtitle into the artwork.
    if kicker_in_band:
        title_top = BAND_TOP + 96
    else:
        title_top = BAND_TOP + (58 if spec.kicker else 0)
    available = ZONE_GRAPHIC[0] - 40 - title_top - TITLE_GAP_BELOW
    if spec.subtitle:
        available -= 120
    size, leading = _title_geometry(spec.title_lines, available)
    title_height = len(spec.title_lines) * (size + leading) - leading

    band_bottom = int(title_top + title_height + TITLE_GAP_BELOW)
    usable = KDP_WIDTH - MARGIN * 2
    canvas = Canvas(KDP_WIDTH, KDP_HEIGHT, background=ground, scale=2)
    if inverted:
        canvas.rect(0, BAND_TOP, KDP_WIDTH, band_bottom - BAND_TOP, accent)
        if spec.layout == "band":
            notch = 54
            canvas.polygon(
                [
                    (0, band_bottom),
                    (KDP_WIDTH, band_bottom),
                    (KDP_WIDTH, band_bottom + notch * 2),
                    (0, band_bottom + notch),
                ],
                mix(accent, ground, 0.42),
            )

    _graphic(canvas, spec, ground, accent, muted, band_bottom if inverted else None)

    title_color = accent_text if inverted else text
    if spec.kicker:
        kicker_color = accent_text if kicker_in_band else accent
        _kicker(canvas, spec.kicker, kicker_color, ZONE_KICKER if not inverted else BAND_TOP + 96 - size - 10)

    baseline = int(title_top + size)
    for line in spec.title_lines:
        canvas.display_text(
            MARGIN, baseline, line, size, title_color, TRACKING, weight=0.088, condense=CONDENSE
        )
        baseline += size + leading

    y = int(band_bottom + ZONE_SUBTITLE_GAP)
    if spec.subtitle:
        lines = _wrap_display(canvas, spec.subtitle, KDP_WIDTH - MARGIN * 2, SUB_SIZE, SUB_TRACKING)
        if len(lines) > 2:
            raise CoverError(
                f"{spec.concept}: the subtitle needs more than two lines at this size; shorten it"
            )
        for line in lines:
            canvas.display_text(MARGIN, y, line, SUB_SIZE, muted, SUB_TRACKING, weight=0.1, condense=0.86)
            y += int(SUB_SIZE * 1.34)
        y += 34
    canvas.rect(MARGIN, int(y), KDP_WIDTH - MARGIN * 2, 3, mix(text, ground, 0.55))

    # The tagline used to be set as one line with no width limit, so anything
    # longer than the canvas was cut mid-word at the trim edge. It wraps now,
    # and it may not grow up into the subtitle's rule or down into the author's
    # lane.
    if spec.tagline:
        _tagline(canvas, spec.concept, spec.tagline, accent, usable, y + 24)

    canvas.rect(MARGIN, ZONE_AUTHOR - 78, 120, 6, accent)
    _author_line(canvas, spec.author.upper(), text, usable)

    pairs = [
        (title_color, accent if inverted else ground, "title"),
        (text, ground, "author line"),
        (accent, ground, "accent on ground"),
    ]
    if spec.kicker:
        pairs.append((accent_text if kicker_in_band else accent, accent if kicker_in_band else ground, "kicker"))
    min_contrast = 99.0
    for fg, bg, label in pairs:
        ratio = contrast_ratio(fg, bg)
        min_contrast = min(min_contrast, ratio)
        if ratio < 4.5:
            raise CoverError(f"{spec.concept}: {label} contrast {ratio:.2f}:1 is below 4.5:1")

    return Cover(
        concept=spec.concept,
        layout=spec.layout,
        palette=spec.palette,
        png=canvas.to_png(),
        thumbnail=thumbnail(canvas, badge_width=100),
        title_scale=size,
        title_lines=spec.title_lines,
        min_contrast=min_contrast,
    )


TRACKING = 0.02
CONDENSE = 0.80
SUB_SIZE = 44.0
SUB_TRACKING = 0.03
TAGLINE_SIZE = 30.0
TAGLINE_TRACKING = 0.18
TAGLINE_BASELINE = ZONE_AUTHOR - 150
TAGLINE_MIN_SIZE = 20.0
# ZONE_GRAPHIC's lower rule in the bar layout: bottom - 8, eight pixels tall.
GRAPHIC_BOTTOM_RULE_Y = ZONE_GRAPHIC[1] - 8
TAGLINE_MAX_LINES = 3
AUTHOR_SIZE = 44.0
AUTHOR_MIN_SIZE = 28.0
AUTHOR_TRACKING = 0.15


def _kicker(canvas: Canvas, label: str, color: RGB, baseline: float) -> None:
    """A small display-type line, set wide, with a rule beneath it."""
    size = 30.0
    tracking = 0.22
    canvas.display_text(MARGIN, baseline, label.upper(), size, color, tracking, weight=0.12)
    width = canvas.display_width(label.upper(), size, tracking)
    canvas.rect(MARGIN, baseline + 26, min(width, 300), 5, color)


def _graphic(
    canvas: Canvas, spec: _Spec, ground: RGB, accent: RGB, muted: RGB, band_bottom: int | None
) -> None:
    """The graphic field, always in the lower third, never behind the title."""
    top, bottom = ZONE_GRAPHIC
    inner = KDP_WIDTH - MARGIN * 2
    faint = mix(accent, ground, 0.58)

    if spec.layout == "bar":
        canvas.rect(0, 0, 26, KDP_HEIGHT, accent)
        # Three heavy bars of decreasing length: still legible as a mark at
        # 100 px, where hairlines disappear entirely.
        for index, weight in enumerate((34, 22, 14)):
            canvas.rect(MARGIN, top + index * 74, int(inner * (1 - index * 0.26)), weight, accent)
        canvas.rect(MARGIN, bottom - 8, inner, 8, faint)
        return

    if spec.layout == "frame":
        canvas.stroke_rect(MARGIN - 46, 96, KDP_WIDTH - (MARGIN - 46) * 2, KDP_HEIGHT - 192, faint, 4)
        for corner_x in (MARGIN - 46, KDP_WIDTH - MARGIN + 46 - 60):
            for corner_y in (96, KDP_HEIGHT - 96 - 60):
                canvas.rect(corner_x, corner_y, 60, 60, accent)
        return

    if spec.layout in {"stack", "band"}:
        canvas.rect(MARGIN, top, inner, 5, faint)
        canvas.rect(MARGIN, top, 150, 150, accent)
        canvas.rect(MARGIN + 210, top + 132, inner - 210, 3, mix(faint, ground, 0.3))
        canvas.rect(MARGIN, bottom - 5, inner, 5, faint)
        return

    if spec.layout == "grid":
        canvas.stroke_rect(MARGIN - 46, 96, KDP_WIDTH - (MARGIN - 46) * 2, KDP_HEIGHT - 192, faint, 4)
        cell = (inner - 5 * 26) // 6
        for row in range(3):
            for col in range(6):
                x = MARGIN + col * (cell + 26)
                yy = top + row * (cell + 26)
                if (row * 6 + col) % 4 in (0, 1):
                    canvas.rect(x, yy, cell, cell, accent, radius=6)
                else:
                    canvas.stroke_rect(x, yy, cell, cell, faint, 3, radius=6)
        return

    raise CoverError(f"unknown layout {spec.layout!r}")


def _tagline(
    canvas: Canvas,
    concept: str,
    text: str,
    color: RGB,
    max_width: float,
    top_limit: float,
) -> None:
    """Set the tagline above the author's rule, shrinking it until it fits.

    It used to be drawn as a single line at a fixed size with nothing measuring
    its width, so a long tagline was cut mid-word at the trim edge — the
    author's own words, silently truncated, on the cover. It wraps now, and the
    type shrinks if the wrapped block will not clear the rule below it or the
    subtitle above it.
    """
    # Below the tagline sits the author's accent rule, and below that the
    # bottom edge of the graphic field. Both are drawn, so the tagline has to
    # clear them: it used to sit directly on top of the graphic's closing rule.
    # The block is anchored to the bottom of its lane and grows upward, so it
    # never drifts into the author's rule no matter how many lines it takes.
    bottom_limit = min(ZONE_AUTHOR - 78 - 18, GRAPHIC_BOTTOM_RULE_Y - 16)
    size = TAGLINE_SIZE
    while size >= TAGLINE_MIN_SIZE:
        leading = int(size * 1.3)
        lines = _wrap_display(canvas, text.upper(), max_width, size, TAGLINE_TRACKING)
        first = bottom_limit - (len(lines) - 1) * leading
        if len(lines) <= TAGLINE_MAX_LINES and first >= top_limit:
            baseline = first
            for line in lines:
                canvas.display_text(MARGIN, baseline, line, size, color, TAGLINE_TRACKING, weight=0.12)
                baseline += leading
            return
        size -= 2
    raise CoverError(
        f"{concept}: the tagline does not fit the cover at a legible size, even "
        f"at {TAGLINE_MIN_SIZE:.0f}px in {TAGLINE_MAX_LINES} lines; shorten it or "
        "drop it"
    )


def _author_line(canvas: Canvas, author: str, color: RGB, max_width: float) -> None:
    """Set the author's name on one line, shrinking until it fits.

    44px is the house size. A long name — or a pen name with two surnames —
    used to run off the canvas at that size with no error, because nothing
    measured it before drawing. Below 28px the name is no longer legible in a
    thumbnail, so past that point the author is asked to shorten it.
    """
    size = AUTHOR_SIZE
    while size > AUTHOR_MIN_SIZE:
        if canvas.display_width(author, size, AUTHOR_TRACKING) <= max_width:
            break
        size -= 2
    else:
        raise CoverError(
            f"the author name {author.title()!r} does not fit on the cover at a "
            f"legible size ({AUTHOR_MIN_SIZE:.0f}px minimum); use a shorter name "
            "or a pen name"
        )
    canvas.display_text(MARGIN, ZONE_AUTHOR, author, size, color, AUTHOR_TRACKING, weight=0.105)


def _wrap_display(canvas: Canvas, text: str, max_width: float, size: float, tracking: float) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if canvas.display_width(candidate, size, tracking) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def thumbnail(canvas: Canvas, badge_width: int = 100) -> bytes:
    """The cover as a shopper first sees it: a badge in a search result.

    Sampling the supersampled buffer on a grid is both the correct downscale
    (each sample is already an average of the pixels around it) and the honest
    test, because it shows what survives when the cover is 100 px wide.
    """
    width, height, pixels = canvas.downsample()
    step = max(1, width // badge_width)
    out_w = width // step
    out_h = height // step
    out = bytearray(out_w * out_h * 3)
    for y in range(out_h):
        for x in range(out_w):
            i = ((y * step) * width + x * step) * 3
            o = (y * out_w + x) * 3
            out[o : o + 3] = pixels[i : i + 3]
    return _png_bytes(out_w, out_h, _filtered(out_w, out_h, bytes(out)))


def _filtered(width: int, height: int, pixels: bytes) -> bytes:
    """Prefix each scanline with filter type 0, as PNG requires."""
    stride = width * 3
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        raw += pixels[y * stride : (y + 1) * stride]
    return bytes(raw)


def grayscale(png: bytes) -> bytes:
    """Return a grayscale copy of a PNG produced by this package."""
    import struct
    import zlib

    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise CoverError("grayscale expects a PNG produced by this toolkit")
    width, height = struct.unpack(">II", png[16:24])
    pos = 8
    idat = bytearray()
    while pos < len(png):
        length = struct.unpack(">I", png[pos : pos + 4])[0]
        kind = png[pos + 4 : pos + 8]
        if kind == b"IDAT":
            idat += png[pos + 8 : pos + 8 + length]
        pos += 12 + length
    raw = zlib.decompress(bytes(idat))
    stride = width * 3
    out = bytearray()
    previous = bytearray(stride)
    offset = 0
    for _y in range(height):
        filter_type = raw[offset]
        offset += 1
        line = bytearray(raw[offset : offset + stride])
        offset += stride
        _unfilter(line, previous, filter_type, 3)
        for x in range(0, stride, 3):
            lum = (line[x] * 77 + line[x + 1] * 150 + line[x + 2] * 29) >> 8
            line[x] = line[x + 1] = line[x + 2] = lum
        out.append(0)
        out += line
        previous = line
    return _png_bytes(width, height, bytes(out))


def _unfilter(line: bytearray, previous: bytearray, filter_type: int, bpp: int) -> None:
    if filter_type == 0:
        return
    if filter_type == 1:
        for i in range(bpp, len(line)):
            line[i] = (line[i] + line[i - bpp]) & 0xFF
    elif filter_type == 2:
        for i in range(len(line)):
            line[i] = (line[i] + previous[i]) & 0xFF
    elif filter_type == 3:
        for i in range(len(line)):
            left = line[i - bpp] if i >= bpp else 0
            line[i] = (line[i] + ((left + previous[i]) >> 1)) & 0xFF
    elif filter_type == 4:
        for i in range(len(line)):
            a = line[i - bpp] if i >= bpp else 0
            b = previous[i]
            c = previous[i - bpp] if i >= bpp else 0
            p = a + b - c
            pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
            line[i] = (line[i] + pred) & 0xFF


def _png_bytes(width: int, height: int, raw: bytes) -> bytes:
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )
