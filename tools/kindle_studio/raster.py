"""A tiny pure-stdlib raster canvas and PNG writer.

Images are built at a supersampled resolution and box-filtered down on save,
which gives antialiased type and edges without pulling in an imaging library.
Only the PNG subset Kindle needs is produced: 8-bit truecolour, no alpha,
non-interlaced.

All type goes through the stroke face in strokes.py at `display_text`; there is
no bitmap text, so nothing in a figure or a cover can render as pixel blocks.
"""

from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass


RGB = tuple[int, int, int]


def hex_rgb(value: str) -> RGB:
    """'#1b2440' -> (27, 36, 64)."""
    text = value.lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6:
        raise ValueError(f"not a hex colour: {value!r}")
    return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))


def mix(a: RGB, b: RGB, t: float) -> RGB:
    """Blend two colours; t=0 gives a, t=1 gives b."""
    t = max(0.0, min(1.0, t))
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def luminance(color: RGB) -> float:
    """Perceptual luminance 0-255 (Rec. 601), used for contrast checks."""
    r, g, b = color
    return 0.299 * r + 0.587 * g + 0.114 * b


def contrast_ratio(a: RGB, b: RGB) -> float:
    """WCAG contrast ratio between two colours; 1.0 to 21.0."""

    def channel(c: int) -> float:
        value = c / 255.0
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    la = 0.2126 * channel(a[0]) + 0.7152 * channel(a[1]) + 0.0722 * channel(a[2])
    lb = 0.2126 * channel(b[0]) + 0.7152 * channel(b[1]) + 0.0722 * channel(b[2])
    lighter, darker = max(la, lb), min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


@dataclass
class Canvas:
    """An RGB pixel buffer drawn at `scale` times the logical size."""

    width: int
    height: int
    scale: int = 3
    background: RGB = (255, 255, 255)

    def __post_init__(self) -> None:
        self.pw = self.width * self.scale
        self.ph = self.height * self.scale
        self.pixels = bytearray(bytes(self.background) * (self.pw * self.ph))

    # ── primitives (all take logical coordinates) ─────────────────────────────

    def _put(self, x: int, y: int, color: RGB) -> None:
        if 0 <= x < self.pw and 0 <= y < self.ph:
            i = (y * self.pw + x) * 3
            self.pixels[i : i + 3] = bytes(color)

    def rect(self, x: int, y: int, w: int, h: int, color: RGB, radius: int = 0) -> None:
        """Fill a rectangle, optionally with rounded corners.

        A rounded rectangle is the union of three horizontal bands, and each
        row of a corner band is one run of pixels centred on the box. Testing
        pixels against the corner circles one at a time is not the same shape:
        the middle of the band belongs to neither circle, so the corners were
        cut and the ends bulged into caps.
        """
        s = self.scale
        x0, y0 = int(x * s), int(y * s)
        x1, y1 = int((x + w) * s), int((y + h) * s)
        if x1 <= x0 or y1 <= y0:
            return
        r = min(radius * s, (x1 - x0) / 2, (y1 - y0) / 2)
        rgb = bytes(color)

        def span(py: int, left: int, right: int) -> None:
            start = max(left, 0)
            end = min(right, self.pw)
            if end <= start:
                return
            i = (py * self.pw + start) * 3
            self.pixels[i : i + (end - start) * 3] = rgb * (end - start)

        if r < 1:
            for py in range(max(y0, 0), min(y1, self.ph)):
                span(py, x0, x1)
            return

        top_end = y0 + r
        bottom_start = y1 - r
        for py in range(max(y0, 0), min(y1, self.ph)):
            if py < top_end:
                dy = top_end - py
            elif py >= bottom_start:
                dy = py - bottom_start + 1
            else:
                dy = 0
            if dy <= 0:
                inset = 0
            elif dy >= r:
                inset = int(r)
            else:
                inset = int(round(r - math.sqrt(max(0.0, r * r - dy * dy))))
            span(py, x0 + inset, x1 - inset)

    def stroke_rect(
        self, x: int, y: int, w: int, h: int, color: RGB, thickness: int = 1, radius: int = 0
    ) -> None:
        t = thickness
        self.rect(x, y, w, t, color, radius)
        self.rect(x, y + h - t, w, t, color, radius)
        self.rect(x, y + t, t, h - 2 * t, color, radius)
        self.rect(x + w - t, y + t, t, h - 2 * t, color, radius)

    def hline(self, x: int, y: int, w: int, color: RGB, thickness: int = 1) -> None:
        self.rect(x, y, w, thickness, color)

    def line(self, x0: int, y0: int, x1: int, y1: int, color: RGB, thickness: int = 1) -> None:
        """Bresenham line widened to `thickness` logical pixels."""
        s = self.scale
        X0, Y0, X1, Y1 = x0 * s, y0 * s, x1 * s, y1 * s
        half = max(0, (thickness * s) // 2)
        steps = max(abs(X1 - X0), abs(Y1 - Y0), 1)
        for step in range(steps + 1):
            t = step / steps
            cx = round(X0 + (X1 - X0) * t)
            cy = round(Y0 + (Y1 - Y0) * t)
            for dy in range(-half, half + 1):
                for dx in range(-half, half + 1):
                    self._put(cx + dx, cy + dy, color)

    def arrow(
        self, x0: int, y0: int, x1: int, y1: int, color: RGB, thickness: int = 2, head: int = 7
    ) -> None:
        self.line(x0, y0, x1, y1, color, thickness)
        import math

        angle = math.atan2(y1 - y0, x1 - x0)
        for side in (2.5, -2.5):
            self.line(
                x1,
                y1,
                round(x1 - head * math.cos(angle + side / 2.6)),
                round(y1 - head * math.sin(angle + side / 2.6)),
                color,
                thickness,
            )

    def polygon(self, points: list[tuple[int, int]], color: RGB) -> None:
        s = self.scale
        pts = [(x * s, y * s) for x, y in points]
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        for py in range(max(0, min(ys)), min(self.ph, max(ys) + 1)):
            crossings: list[float] = []
            for i in range(len(pts)):
                ax, ay = pts[i]
                bx, by = pts[(i + 1) % len(pts)]
                if ay == by:
                    continue
                if min(ay, by) <= py < max(ay, by):
                    crossings.append(ax + (py - ay) * (bx - ax) / (by - ay))
            crossings.sort()
            for start, end in zip(crossings[0::2], crossings[1::2]):
                for px in range(max(0, round(start)), min(self.pw, round(end) + 1)):
                    i = (py * self.pw + px) * 3
                    self.pixels[i : i + 3] = bytes(color)

    def circle(self, cx: int, cy: int, r: int, color: RGB, filled: bool = True) -> None:
        s = self.scale
        cx, cy, r = cx * s, cy * s, r * s
        inner = (r - s) ** 2
        for py in range(max(0, cy - r), min(self.ph, cy + r + 1)):
            for px in range(max(0, cx - r), min(self.pw, cx + r + 1)):
                d = (px - cx) ** 2 + (py - cy) ** 2
                if d <= r * r and (filled or d >= inner):
                    i = (py * self.pw + px) * 3
                    self.pixels[i : i + 3] = bytes(color)

    # ── display type ──────────────────────────────────────────────────────────

    def stroke_paths(
        self, paths: list[list[tuple[float, float]]], thickness: float, color: RGB
    ) -> None:
        """Draw centre-line paths in pixel coordinates, with round caps and joins.

        Round ends matter: butt ends make every terminal look clipped at display
        sizes, which is the tell of type drawn by something that does not know
        it is drawing letters. Each segment is stamped independently and culled
        against the buffer, which keeps a 1600 px cover to a few seconds.
        """
        s = self.scale
        radius = max(1, round(thickness * s / 2))
        offsets = _disc(radius)
        pw, ph, pixels = self.pw, self.ph, self.pixels
        rgb = bytes(color)
        for path in paths:
            points = [(x * s, y * s) for x, y in path]
            for (ax, ay), (bx, by) in zip(points, points[1:]):
                steps = max(2, int(max(abs(bx - ax), abs(by - ay))))
                for step in range(steps + 1):
                    t = step / steps
                    cx = round(ax + (bx - ax) * t)
                    cy = round(ay + (by - ay) * t)
                    if cx < -radius or cy < -radius or cx - radius >= pw or cy - radius >= ph:
                        continue
                    for dx, dy in offsets:
                        px, py = cx + dx, cy + dy
                        if 0 <= px < pw and 0 <= py < ph:
                            i = (py * pw + px) * 3
                            pixels[i : i + 3] = rgb

    def display_text(
        self,
        x: float,
        baseline: float,
        text: str,
        size: float,
        color: RGB,
        tracking: float = 0.06,
        weight: float = 0.085,
        condense: float = 1.0,
    ) -> float:
        """Draw text in the stroke face. Returns the advance width.

        Cap height is `size`; lower case sits on an x-height of half that. Each
        word is painted as one stroke so round caps do not bead at every joint,
        and glyph placement comes from `glyph_origins`, the same calculation
        `display_width` measures with. One source for both is what keeps a
        centred line actually centred.
        """
        from . import strokes

        thickness = max(1.6, size * weight)
        word: list[list[tuple[float, float]]] = []

        def flush() -> None:
            if word:
                self.stroke_paths(word, thickness, color)
                word.clear()

        for offset, char in self.glyph_origins(text, size, tracking, condense):
            if char == " ":
                flush()
                continue
            word.extend(
                [
                    (x + offset + px * size * condense, baseline - (1.0 - py) * size)
                    for px, py in path
                ]
                for path in strokes.paths(char)
            )
        flush()
        return self.display_width(text, size, tracking, condense)

    def glyph_origins(
        self, text: str, size: float, tracking: float = 0.06, condense: float = 1.0
    ) -> list[tuple[float, str]]:
        """The x offset of every glyph, which is the whole width calculation."""
        from . import strokes

        origins: list[tuple[float, str]] = []
        cursor = 0.0
        for char in text:
            origins.append((cursor, char))
            cursor += (strokes.advance(char) * condense + tracking) * size
        return origins

    def display_width(self, text: str, size: float, tracking: float = 0.06, condense: float = 1.0) -> float:
        from . import strokes

        return strokes.measure(text, size, tracking, condense)

    # ── output ────────────────────────────────────────────────────────────────

    def downsample(self) -> tuple[int, int, bytearray]:
        """Box-filter from the supersampled buffer to logical size."""
        s = self.scale
        out = bytearray(self.width * self.height * 3)
        area = s * s
        pw = self.pw
        pix = self.pixels
        for y in range(self.height):
            for x in range(self.width):
                r = g = b = 0
                base_y = y * s
                base_x = x * s
                for dy in range(s):
                    row = (base_y + dy) * pw + base_x
                    for dx in range(s):
                        i = (row + dx) * 3
                        r += pix[i]
                        g += pix[i + 1]
                        b += pix[i + 2]
                o = (y * self.width + x) * 3
                out[o] = r // area
                out[o + 1] = g // area
                out[o + 2] = b // area
        return self.width, self.height, out

    def to_png(self) -> bytes:
        width, height, pixels = self.downsample()
        raw = bytearray()
        stride = width * 3
        for y in range(height):
            raw.append(0)  # filter type 0 (None)
            raw += pixels[y * stride : (y + 1) * stride]
        return _png(width, height, bytes(raw))

    def write_png(self, path) -> None:
        from pathlib import Path

        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.to_png())


def _disc(radius: int) -> list[tuple[int, int]]:
    """Pixel offsets of a filled disc, computed once per stroke width."""
    return [
        (dx, dy)
        for dy in range(-radius, radius + 1)
        for dx in range(-radius, radius + 1)
        if dx * dx + dy * dy <= radius * radius + radius
    ]


def _in_rounded(px: int, py: int, x0: int, y0: int, x1: int, y1: int, r: int) -> bool:
    """True when a pixel lies inside a rectangle with rounded corners."""
    if x0 + r <= px < x1 - r or y0 + r <= py < y1 - r:
        return True
    cx = x0 + r if px < x0 + r else x1 - r - 1
    cy = y0 + r if py < y0 + r else y1 - r - 1
    return (px - cx) ** 2 + (py - cy) ** 2 <= r * r


def _png(width: int, height: int, raw: bytes) -> bytes:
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


def png_size(data: bytes) -> tuple[int, int]:
    """Read width and height back out of a PNG header."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    width, height = struct.unpack(">II", data[16:24])
    return width, height
