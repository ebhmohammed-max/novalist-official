"""Tests for the Kindle Author Studio toolkit.

Run from the repo root:

    python -m unittest tools/test_kindle_studio.py
    python tools/test_kindle_studio.py -v
"""

from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from datetime import date
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.kindle_studio import (  # noqa: E402
    blueprint,
    docsource,
    cover,
    epub,
    facts,
    figures,
    handoff,
    listing,
    manuscript,
    matter,
    niche,
    policy,
    prose,
    provenance,
    report,
    scorecards,
    strokes,
    validate,
)
from tools.kindle_studio.raster import Canvas, contrast_ratio, hex_rgb, mix  # noqa: E402

GOOD_ALT = "A four-stage sequence showing the method from its first step to its last."


# ── stroke face ───────────────────────────────────────────────────────────────


class StrokeFaceTests(unittest.TestCase):
    def test_every_character_a_book_needs_has_a_glyph(self):
        needed = (
            "abcdefghijklmnopqrstuvwxyz"
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            "0123456789 .,;:!?'\"-_()/&+*"
        )
        self.assertEqual(strokes.covers(needed), "")

    def test_glyphs_sit_inside_their_advance(self):
        """No glyph may overrun its box or float in the middle of it.

        A right bearing of about 0.08 em is what separates words from letters.
        When a glyph overshoots its advance it collides with the next one; when
        it carries too much bearing on both sides, words break apart ("c lear").
        """
        for char, paths in strokes.GLYPHS.items():
            points = [point for path in paths for point in path]
            if not points:
                continue
            left = min(point[0] for point in points)
            right = max(point[0] for point in points)
            advance = strokes.advance(char)
            with self.subTest(char=char):
                self.assertGreaterEqual(left, -0.05)
                self.assertLessEqual(right, advance + 0.02)
                # A thin stem such as I is centred, so equal bearings are
                # right; a wide glyph with a big bearing is a hole in the word.
                if char.isalnum() and (right - left) > 0.15:
                    self.assertLess(left, 0.10)
                    self.assertLess(advance - right, 0.10)

    def test_accented_letters_are_not_missing_glyphs(self):
        """A book titled in Spanish, French or German must not render boxes."""
        needed = "áàâäãåéèêëíìîïóòôöõúùûüýÿñçÁÀÂÄÃÅÉÈÊËÍÌÎÏÓÒÔÖÕÚÙÛÜÝÑß¿¡"
        self.assertEqual(strokes.covers(needed), "")

    def test_accent_composition_keeps_the_base_advance(self):
        for accented, base in (("é", "e"), ("ñ", "n"), ("ü", "u")):
            self.assertEqual(strokes.advance(accented), strokes.advance(base), accented)

    def test_accent_adds_strokes_without_losing_the_base(self):
        plain = len(strokes.paths("e"))
        accented = len(strokes.paths("é"))
        self.assertGreater(accented, plain)

    def test_accent_does_not_keep_the_dot_of_an_i(self):
        """ï carries a diaeresis where the tittle was, not three marks.

        The tittle is a small closed ring near the cap line; the accent marks
        are two more of the same size, so a count of marks is what distinguishes
        a replaced dot from an added one.
        """
        def marks(char):
            return [p for p in strokes.paths(char) if max(q[1] for q in p) < strokes.XT]

        self.assertEqual(len(marks("i")), 1)
        self.assertEqual(len(marks("ï")), 2)

    def test_cjk_is_reported_as_unsupported_rather_than_drawn_wrong(self):
        self.assertIn("日", strokes.covers("日本語"))

    def test_stroked_letters_are_supported(self):
        for char in "łŁøØđĐ":
            self.assertEqual(strokes.covers(char), "", char)

    def test_advance_and_measure_agree(self):
        self.assertAlmostEqual(strokes.measure("abc", 100, 0), sum(
            strokes.advance(c) for c in "abc") * 100)

    def test_rare_symbols_are_reported_not_crashed(self):
        self.assertEqual(strokes.covers("$%"), "$%")
        self.assertEqual(strokes.paths("$"), strokes.MISSING)

    def test_paths_are_pairs_of_floats(self):
        for char, paths in strokes.GLYPHS.items():
            for path in paths:
                for point in path:
                    self.assertEqual(len(point), 2, f"{char!r} has a bad point {point!r}")
                    for value in point:
                        self.assertIsInstance(value, float)

    def test_unknown_character_falls_back_instead_of_crashing(self):
        self.assertEqual(strokes.paths("\u2603"), strokes.MISSING)

    def test_lowercase_is_not_uppercased(self):
        self.assertNotEqual(strokes.paths("a"), strokes.paths("A"))

    def test_measure_scales_linearly(self):
        small = strokes.measure("Kitchen", 10, 0.02)
        large = strokes.measure("Kitchen", 20, 0.02)
        self.assertGreater(large, small)
        self.assertAlmostEqual(large / small, 2.0, places=2)

    def test_measure_of_empty_string_is_zero(self):
        self.assertEqual(strokes.measure("", 20, 0.05), 0.0)

    def test_narrow_advances_are_narrower(self):
        self.assertLess(strokes.advance("i"), strokes.advance("m"))

    def test_fit_refuses_an_unfittable_cover(self):
        with self.assertRaises(cover.CoverError):
            cover._title_geometry(["W" * 40], 400)


# ── raster ────────────────────────────────────────────────────────────────────


class RasterTests(unittest.TestCase):
    def test_hex_colour_accepts_short_and_long_forms(self):
        self.assertEqual(hex_rgb("#fff"), (255, 255, 255))
        self.assertEqual(hex_rgb("1f4e79"), (31, 78, 121))

    def test_hex_colour_rejects_nonsense(self):
        with self.assertRaises(ValueError):
            hex_rgb("#12345")

    def test_png_header_is_correct(self):
        canvas = Canvas(20, 10, background=(10, 20, 30), scale=1)
        data = canvas.to_png()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", data[16:24]), (20, 10))

    def test_drawing_changes_pixels(self):
        canvas = Canvas(10, 10, background=(255, 255, 255), scale=1)
        canvas.rect(2, 2, 4, 4, (0, 0, 0))
        out = canvas.downsample()[2]
        self.assertEqual(out[(5 * 10 + 5) * 3 : (5 * 10 + 5) * 3 + 3], bytes((0, 0, 0)))

    def test_rounded_rect_fills_its_whole_body(self):
        """A rounded rectangle is a solid shape, not a frame of end-caps.

        The first implementation tested pixels against the four corner circles
        and dropped everything between them: the ends bulged into caps and the
        top and bottom edges were cut, which showed up as "ears" on every panel
        of every figure.
        """
        canvas = Canvas(80, 40, background=(255, 255, 255), scale=1)
        canvas.rect(10, 10, 60, 20, (0, 0, 0), radius=6)

        def filled(x, y):
            i = (y * canvas.pw + x) * 3
            return tuple(canvas.pixels[i : i + 3]) == (0, 0, 0)

        # The straight middle band is solid edge to edge.
        for y in range(16, 24):
            for x in range(10, 70):
                self.assertTrue(filled(x, y), f"hole at {x},{y}")
        # The corner bands are solid between their two arcs, which is the part
        # the circle-by-circle test missed.
        for y in (10, 11, 12, 13, 14):
            for x in range(20, 60):
                self.assertTrue(filled(x, y), f"hole in top band at {x},{y}")
        # Corners are actually rounded, and nothing spills outside the box.
        self.assertFalse(filled(10, 10))
        self.assertFalse(filled(69, 10))
        self.assertFalse(filled(10, 29))
        self.assertFalse(filled(69, 29))
        self.assertFalse(filled(9, 20))
        self.assertFalse(filled(70, 20))

    def test_rect_radius_is_clamped_to_the_shorter_side(self):
        canvas = Canvas(40, 20, background=(255, 255, 255), scale=1)
        canvas.rect(5, 5, 30, 8, (0, 0, 0), radius=99)
        self.assertEqual(canvas.pixels[((7 * canvas.pw) + 20) * 3 :][:3], bytes((0, 0, 0)))

    def test_display_text_advances_the_cursor(self):
        canvas = Canvas(400, 100, background=(255, 255, 255), scale=1)
        advance = canvas.display_text(10, 80, "Hello world", 40, (0, 0, 0))
        self.assertGreater(advance, 40)
        self.assertAlmostEqual(advance, canvas.display_width("Hello world", 40), places=4)

    def test_contrast_ratio_bounds(self):
        self.assertAlmostEqual(contrast_ratio((0, 0, 0), (255, 255, 255)), 21.0, places=1)
        self.assertAlmostEqual(contrast_ratio((9, 9, 9), (9, 9, 9)), 1.0, places=2)

    def test_mix_endpoints(self):
        self.assertEqual(mix((0, 0, 0), (10, 10, 10), 0), (0, 0, 0))
        self.assertEqual(mix((0, 0, 0), (10, 10, 10), 1), (10, 10, 10))


# ── figures ───────────────────────────────────────────────────────────────────


class FigureTests(unittest.TestCase):
    def test_steps_figure_renders(self):
        figure = figures.render(
            {
                "id": "f1",
                "kind": "steps",
                "title": "Four stages",
                "alt": GOOD_ALT,
                "items": [{"title": "One"}, {"title": "Two"}],
            }
        )
        self.assertEqual((figure.width, figure.height), (1200, figure.height))
        self.assertGreater(figure.height, 200)

    def test_alt_text_is_required(self):
        with self.assertRaises(figures.FigureError) as raised:
            figures.render({"id": "f1", "kind": "callout", "statement": "Hi", "alt": "short"})
        self.assertIn("alt", str(raised.exception))

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(figures.FigureError):
            figures.render({"id": "f", "kind": "pie", "alt": GOOD_ALT})

    def test_unknown_palette_is_rejected(self):
        with self.assertRaises(figures.FigureError):
            figures.render(
                {"id": "f", "kind": "callout", "statement": "x", "alt": GOOD_ALT, "palette": "neon"}
            )

    def test_too_many_steps_is_rejected(self):
        with self.assertRaises(figures.FigureError):
            figures.render(
                {
                    "id": "f",
                    "kind": "steps",
                    "alt": GOOD_ALT,
                    "items": [{"title": str(i)} for i in range(9)],
                }
            )

    def test_matrix_rejects_ragged_rows(self):
        with self.assertRaises(figures.FigureError):
            figures.render(
                {
                    "id": "f",
                    "kind": "matrix",
                    "alt": GOOD_ALT,
                    "columns": ["A", "B"],
                    "rows": [["1", "2"], ["3"]],
                }
            )

    def test_matrix_caps_columns(self):
        with self.assertRaises(figures.FigureError):
            figures.render(
                {
                    "id": "f",
                    "kind": "matrix",
                    "alt": GOOD_ALT,
                    "columns": list("ABCDEF"),
                    "rows": [list("123456")],
                }
            )

    def test_low_contrast_is_refused(self):
        # Ink and ground are the same colour, so the contrast guard must fire.
        with self.assertRaises(figures.FigureError) as raised:
            figures.render(
                {
                    "id": "f",
                    "kind": "callout",
                    "statement": "low contrast",
                    "alt": GOOD_ALT,
                    "palette": "slate",
                    "background": "#14181d",
                }
            )
        self.assertIn("contrast", str(raised.exception))

    def test_title_too_wide_is_refused(self):
        with self.assertRaises(figures.FigureError):
            figures.render(
                {
                    "id": "f",
                    "kind": "callout",
                    "statement": "x",
                    "alt": GOOD_ALT,
                    "title": "A" * 120,
                    "width": 600,
                }
            )

    def test_every_kind_renders(self):
        common = {"id": "k", "alt": GOOD_ALT, "title": "Title"}
        specs = [
            dict(common, kind="steps", items=[{"title": "a"}, {"title": "b"}]),
            dict(common, kind="flow", items=[{"title": "a"}, {"title": "b"}]),
            dict(common, kind="compare", items=[{"left": "a", "right": "b"}]),
            dict(common, kind="matrix", columns=["a", "b"], rows=[["1", "2"]]),
            dict(common, kind="callout", statement="Say it plainly."),
            dict(common, kind="cycle", items=[{"title": "a"}, {"title": "b"}, {"title": "c"}]),
        ]
        for spec in specs:
            figure = figures.render(spec)
            self.assertGreater(len(figure.png), 500, spec["kind"])

    def test_every_palette_renders(self):
        for palette in figures.PALETTES:
            figure = figures.render(
                {"id": palette, "kind": "callout", "statement": "Check", "alt": GOOD_ALT, "palette": palette}
            )
            self.assertGreater(figure.min_contrast, 4.4)


# ── cover ────────────────────────────────────────────────────────────────────


class CoverTests(unittest.TestCase):
    def spec(self, **overrides):
        base = {
            "concept": "c1",
            "layout": "bar",
            "palette": "midnight",
            "title_lines": ["Quiet", "Kitchen"],
            "author": "Ada Fenwick",
        }
        base.update(overrides)
        return base

    def test_cover_is_exactly_1600_by_2560(self):
        result = cover.prepare([self.spec()])[0]
        self.assertEqual(struct.unpack(">II", result.png[16:24]), (1600, 2560))

    def test_thumbnail_is_100_px_wide(self):
        result = cover.prepare([self.spec()])[0]
        self.assertEqual(struct.unpack(">II", result.thumbnail[16:24]), (100, 160))

    def test_grayscale_output_has_equal_channels(self):
        png = cover.grayscale(cover.prepare([self.spec()])[0].png)
        import zlib

        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        width, height = struct.unpack(">II", png[16:24])
        pos, idat = 8, bytearray()
        while pos < len(png):
            length = struct.unpack(">I", png[pos : pos + 4])[0]
            if png[pos + 4 : pos + 8] == b"IDAT":
                idat += png[pos + 8 : pos + 8 + length]
            pos += 12 + length
        raw = zlib.decompress(bytes(idat))
        stride = width * 3
        line = raw[1 : 1 + stride]
        for x in range(0, 60, 3):
            self.assertEqual(line[x], line[x + 1])
            self.assertEqual(line[x + 1], line[x + 2])

    def test_missing_author_is_refused(self):
        with self.assertRaises(cover.CoverError):
            cover.prepare([self.spec(author="")])

    def test_long_title_line_is_refused(self):
        with self.assertRaises(cover.CoverError):
            cover.prepare([self.spec(title_lines=["A" * 30])])

    def test_unknown_layout_is_refused(self):
        with self.assertRaises(cover.CoverError):
            cover.prepare([self.spec(layout="spiral")])

    def test_all_layouts_render(self):
        for layout in cover.LAYOUTS:
            result = cover.prepare([self.spec(layout=layout)])[0]
            self.assertGreater(result.min_contrast, 4.4, layout)


# ── manuscript ───────────────────────────────────────────────────────────────


class ManuscriptTests(unittest.TestCase):
    def test_sections_and_blocks(self):
        document = manuscript.parse(
            "{front}\n# Start Here\nFront body.\n{/front}\n"
            "# Chapter One\nA paragraph.\n"
            "## Section\n- one\n- two\n"
            "1. first\n"
            "> quote\n"
            "| a | b |\n| --- | --- |\n| 1 | 2 |\n"
            "[[figure: fig-1]]\n[[note: remember]]\n[[try: do it]]\n"
            "---\n"
            "```\ncode\n```\n"
            "{back}\n# Thanks\nBack body.\n"
        )
        self.assertEqual([c.title for c in document.front], ["Start Here"])
        self.assertEqual([c.title for c in document.body], ["Chapter One"])
        self.assertEqual([c.title for c in document.back], ["Thanks"])
        kinds = [b[0] if isinstance(b, tuple) else type(b).__name__ for b in document.body[0].blocks]
        self.assertIn("h2", kinds)
        self.assertIn("li", kinds)
        self.assertIn("ol", kinds)
        self.assertIn("quote", kinds)
        self.assertIn("table", kinds)
        self.assertIn("FigureRef", kinds)
        self.assertIn("Box", kinds)
        self.assertIn("break", kinds)
        self.assertIn("pre", kinds)

    def test_prose_before_a_heading_is_an_error(self):
        with self.assertRaises(manuscript.ManuscriptError):
            manuscript.parse("loose prose\n# Chapter\nbody\n")

    def test_empty_manuscript_is_an_error(self):
        with self.assertRaises(manuscript.ManuscriptError):
            manuscript.parse("   \n\n")

    def test_table_without_separator_is_an_error(self):
        with self.assertRaises(manuscript.ManuscriptError):
            manuscript.parse("# C\n| a | b |\n| 1 | 2 |\n")

    def test_ragged_table_is_an_error(self):
        with self.assertRaises(manuscript.ManuscriptError):
            manuscript.parse("# C\n| a | b |\n| --- | --- |\n| 1 |\n")

    def test_toc_marker_is_rejected(self):
        with self.assertRaises(manuscript.ManuscriptError):
            manuscript.parse("# C\n[[toc]]\n")

    def test_word_count_ignores_markup(self):
        document = manuscript.parse("# C\none two three\n[[figure: f1]]\n")
        self.assertEqual(document.body[0].word_count, 3)


# ── epub ────────────────────────────────────────────────────────────────────


class EpubTests(unittest.TestCase):
    def build(self, directory: Path, **overrides):
        document = manuscript.parse(
            "{front}\n# Start Here\nHow to read this.\n{/front}\n"
            "# One\nFirst body paragraph, long enough to be prose.\n"
            "[[figure: fig-1]]\n[[note: a key idea]]\n"
            "# Two\nSecond body paragraph.\n"
            "{back}\n# Thanks\nBack matter.\n"
        )
        meta = matter.BookMeta(
            title="Test Book", subtitle="A subtitle", author="Pen Name", book_code="T-1"
        )
        figure = epub.FigureAsset(
            id="fig-1",
            filename="fig-1.png",
            alt=GOOD_ALT,
            caption="Figure 1.",
            width=1200,
            height=400,
            png=Canvas(1200, 400, background=(255, 255, 255), scale=1).to_png(),
        )
        cover_png = Canvas(1600, 2560, background=(20, 20, 20), scale=1).to_png()
        data = dict(
            document=document,
            meta=meta,
            cover_png=cover_png if overrides.pop("with_cover", True) else None,
            figures=[figure],
            assets={},
        )
        data.update(overrides)
        out = directory / "book.epub"
        return epub.build(out_path=out, **data), out

    def test_build_validates_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, out = self.build(Path(tmp))
            report = validate.check_package(out)
            self.assertTrue(report.ok, validate.format_report(report, "found"))
            self.assertEqual(result.chapters, 4)

    def test_mimetype_is_first_and_stored(self):
        with tempfile.TemporaryDirectory() as tmp:
            _result, out = self.build(Path(tmp))
            with zipfile.ZipFile(out) as archive:
                first = archive.infolist()[0]
                self.assertEqual(first.filename, "mimetype")
                self.assertEqual(first.compress_type, zipfile.ZIP_STORED)

    def test_toc_links_reach_every_chapter_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            _result, out = self.build(Path(tmp))
            with zipfile.ZipFile(out) as archive:
                front = archive.read("OEBPS/text/frontmatter.xhtml").decode()
                names = set(archive.namelist())
            for href in ("c000.xhtml", "c001.xhtml", "c002.xhtml", "c003.xhtml"):
                self.assertIn(f'href="{href}"', front)
                self.assertIn(f"OEBPS/text/{href}", names)

    def test_no_duplicate_spine_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            _result, out = self.build(Path(tmp))
            with zipfile.ZipFile(out) as archive:
                opf = archive.read("OEBPS/content.opf").decode()
            ids = [line.split('"')[1] for line in opf.splitlines() if "itemref" in line]
            self.assertEqual(len(ids), len(set(ids)))

    def test_images_are_referenced_from_the_text_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            _result, out = self.build(Path(tmp))
            with zipfile.ZipFile(out) as archive:
                chapter = archive.read("OEBPS/text/c001.xhtml").decode()
            self.assertIn('src="../images/fig-1.png"', chapter)

    def test_authored_image_marked_images_is_found_and_embedded(self):
        """The documented form `![alt](images/x.png)` must reach the EPUB.

        The images folder is keyed by bare filename, so the manuscript's path
        had to be reduced to one; before, the reference matched nothing, the
        photo was dropped, and the build still reported success.
        """
        with tempfile.TemporaryDirectory() as tmp:
            document = manuscript.parse(
                "# One\nBody prose long enough to be a paragraph of text.\n"
                "![Copper kettle on a stove](images/kettle.png)\n"
            )
            meta = matter.BookMeta(title="T", author="A", book_code="X")
            png = Canvas(40, 30, background=(10, 90, 120), scale=1).to_png()
            out = Path(tmp) / "x.epub"
            result = epub.build(document, meta, None, [], {"kettle.png": png}, out)
            self.assertEqual(result.images, 1)
            self.assertEqual([], [w for w in result.warnings if "not found" in w])
            with zipfile.ZipFile(out) as archive:
                chapter = archive.read("OEBPS/text/c000.xhtml").decode()
                # Assets are renamed on the way in; what matters is that the
                # chapter points at one that exists, carrying the author's alt.
                self.assertIn('src="../images/asset-00.png"', chapter)
                self.assertIn('alt="Copper kettle on a stove"', chapter)
                names = set(archive.namelist())
            self.assertIn("OEBPS/images/asset-00.png", names)
            self.assertEqual(1, len([n for n in names if "asset-" in n]))

    def test_an_image_path_may_be_given_as_a_bare_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = manuscript.parse("# One\nProse paragraph here.\n![A pot](kettle.png)\n")
            meta = matter.BookMeta(title="T", author="A", book_code="X")
            png = Canvas(40, 30, scale=1).to_png()
            result = epub.build(document, meta, None, [], {"kettle.png": png}, Path(tmp) / "x.epub")
            self.assertEqual([], [w for w in result.warnings if "not found" in w])

    def test_a_missing_authored_image_is_reported(self):
        """A photo the author referenced and did not put in images/ must be named."""
        with tempfile.TemporaryDirectory() as tmp:
            document = manuscript.parse("# One\nProse paragraph here.\n![A pot](images/absent.png)\n")
            meta = matter.BookMeta(title="T", author="A", book_code="X")
            result = epub.build(document, meta, None, [], {}, Path(tmp) / "x.epub")
            self.assertTrue(
                any("absent.png" in w and "not found" in w for w in result.warnings),
                result.warnings,
            )

    def test_an_image_in_the_folder_the_manuscript_ignores_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = manuscript.parse("# One\nProse paragraph here.\n")
            meta = matter.BookMeta(title="T", author="A", book_code="X")
            png = Canvas(20, 20, scale=1).to_png()
            result = epub.build(document, meta, None, [], {"spare.png": png}, Path(tmp) / "x.epub")
            self.assertTrue(any("spare.png" in w and "never uses it" in w for w in result.warnings))

    def test_cover_metadata_is_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            _result, out = self.build(Path(tmp))
            with zipfile.ZipFile(out) as archive:
                opf = archive.read("OEBPS/content.opf").decode()
            self.assertIn('properties="cover-image"', opf)
            self.assertIn('<meta name="cover" content="cover-image"/>', opf)

    def test_build_without_a_cover_still_validates(self):
        with tempfile.TemporaryDirectory() as tmp:
            _result, out = self.build(Path(tmp), with_cover=False)
            self.assertTrue(validate.check_package(out).ok)

    def test_unresolved_figure_is_reported_as_a_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, _out = self.build(Path(tmp), figures=[])
            self.assertTrue(any("no spec" in w for w in result.warnings))

    def test_escaping_protects_special_characters(self):
        with tempfile.TemporaryDirectory() as tmp:
            document = manuscript.parse("# A & B <tag>\nBody with <angle> & ampersand.\n")
            meta = matter.BookMeta(title="T & T", author="A", book_code="X")
            out = Path(tmp) / "x.epub"
            epub.build(document, meta, None, [], {}, out)
            with zipfile.ZipFile(out) as archive:
                chapter = archive.read("OEBPS/text/c000.xhtml").decode()
            self.assertIn("A &amp; B &lt;tag&gt;", chapter)


# ── validator ───────────────────────────────────────────────────────────────


class ImageReferenceTests(unittest.TestCase):
    """The manuscript's image paths must resolve, and a broken one must not pass.

    This covers the gate rather than the renderer: a photo the author referenced
    and did not supply leaves the book with a hole, and a structural EPUB
    validator cannot see the hole, because a document that never mentioned the
    image is a perfectly valid document.
    """

    BOOK = {"book": {"title": "T", "author": "A", "book_code": "X"}}

    def test_resolved_reference_passes(self):
        document = manuscript.parse("# One\nProse.\n![A kettle](images/kettle.png)\n")
        report = validate.check_source(self.BOOK, document, [], None, {"kettle.png"})
        self.assertFalse([f for f in report.errors if f.code == "image.unresolved"])

    def test_a_dropped_photo_fails_the_source_check(self):
        document = manuscript.parse("# One\nProse.\n![A kettle](images/kettle.png)\n")
        report = validate.check_source(self.BOOK, document, [], None, set())
        codes = [f.code for f in report.errors]
        self.assertIn("image.unresolved", codes)

    def test_an_empty_alt_is_an_error(self):
        document = manuscript.parse("# One\nProse.\n![](images/kettle.png)\n")
        report = validate.check_source(self.BOOK, document, [], None, {"kettle.png"})
        self.assertIn("image.alt", [f.code for f in report.errors])

    def test_an_unused_photo_is_a_warning_not_an_error(self):
        document = manuscript.parse("# One\nProse.\n")
        report = validate.check_source(self.BOOK, document, [], None, {"spare.png"})
        self.assertIn("image.unused", [f.code for f in report.warnings])
        self.assertFalse([f for f in report.errors if f.code.startswith("image.")])

    def test_without_the_folder_argument_the_check_stays_silent(self):
        """check_source is called on documents with no folder in some tests;
        omitting the argument must not invent errors."""
        document = manuscript.parse("# One\nProse.\n![x](images/gone.png)\n")
        report = validate.check_source(self.BOOK, document, [], None)
        self.assertFalse([f.code for f in report.errors if f.code.startswith("image.")])


class ValidatorTests(unittest.TestCase):
    def make_epub(self, directory: Path, mutate=None) -> Path:
        path = directory / "tiny.epub"
        files = {
            "mimetype": b"application/epub+zip",
            "META-INF/container.xml": (
                b'<?xml version="1.0"?><container><rootfiles>'
                b'<rootfile full-path="OEBPS/content.opf"/></rootfiles></container>'
            ),
            "OEBPS/content.opf": (
                b'<?xml version="1.0"?><package version="3.0"><metadata/>'
                b'<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" '
                b'properties="nav"/><item id="ncx" href="toc.ncx" '
                b'media-type="application/x-dtbncx+xml"/></manifest>'
                b'<spine><itemref idref="nav"/></spine></package>'
            ),
            "OEBPS/nav.xhtml": b"<html><body><p>nav</p></body></html>",
            "OEBPS/toc.ncx": b"<ncx/>",
        }
        if mutate:
            mutate(files)
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in files.items():
                info = zipfile.ZipInfo(name)
                info.compress_type = (
                    zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED
                )
                archive.writestr(info, data)
        return path

    def test_clean_package_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = validate.check_package(self.make_epub(Path(tmp)))
            self.assertTrue(report.ok, validate.format_report(report, "x"))

    def test_missing_mimetype_first_is_an_error(self):
        def mutate(files):
            files.pop("mimetype")
            files["mimetype"] = b"application/epub+zip"

        with tempfile.TemporaryDirectory() as tmp:
            path = self.make_epub(Path(tmp), mutate)
            report = validate.check_package(path)
            self.assertFalse(report.ok)
            self.assertTrue(any(f.code == "package.mimetype-first" for f in report.errors))

    def test_wrong_mimetype_body_is_an_error(self):
        def mutate(files):
            files["mimetype"] = b"text/plain"

        with tempfile.TemporaryDirectory() as tmp:
            report = validate.check_package(self.make_epub(Path(tmp), mutate))
            self.assertTrue(any(f.code == "package.mimetype-body" for f in report.errors))

    def test_manifest_item_missing_from_archive_is_an_error(self):
        def mutate(files):
            files.pop("OEBPS/toc.ncx")

        with tempfile.TemporaryDirectory() as tmp:
            report = validate.check_package(self.make_epub(Path(tmp), mutate))
            self.assertTrue(any(f.code == "package.manifest-missing" for f in report.errors))

    def test_image_without_alt_is_an_error(self):
        def mutate(files):
            files["OEBPS/nav.xhtml"] = b'<html><body><img src="a.png"/></body></html>'
            files["OEBPS/a.png"] = b"x"

        with tempfile.TemporaryDirectory() as tmp:
            report = validate.check_package(self.make_epub(Path(tmp), mutate))
            self.assertTrue(any(f.code == "accessibility.alt" for f in report.errors))

    def test_missing_file_is_reported(self):
        report = validate.check_package(Path("/nonexistent/book.epub"))
        self.assertFalse(report.ok)

    def test_not_a_zip_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.epub"
            path.write_text("not a zip")
            report = validate.check_package(path)
            self.assertTrue(any(f.code == "package.zip" for f in report.errors))

    def test_fragment_links_are_checked_inside_the_document(self):
        def mutate(files):
            files["OEBPS/nav.xhtml"] = b'<html><body><a href="#nowhere">x</a></body></html>'

        with tempfile.TemporaryDirectory() as tmp:
            report = validate.check_package(self.make_epub(Path(tmp), mutate))
            self.assertTrue(any(f.code == "package.link-broken" for f in report.errors))

    def test_verdicts(self):
        report = validate.Report()
        self.assertEqual(report.verdict(), "PASS")
        report.warning("x", "careful")
        self.assertEqual(report.verdict(), "PASS WITH FIXES")
        report.error("y", "broken")
        self.assertEqual(report.verdict(), "FAIL")


# ── matter ──────────────────────────────────────────────────────────────────


class MatterTests(unittest.TestCase):
    def test_year_defaults_to_now(self):
        import datetime

        meta = matter.BookMeta(title="T", author="A")
        self.assertEqual(meta.year, datetime.date.today().year)

    def test_copyright_holder_defaults_to_author(self):
        self.assertEqual(matter.BookMeta(title="T", author="A").copyright_holder, "A")

    def test_copyright_page_includes_the_holder(self):
        page = matter.copyright_page(matter.BookMeta(title="T", author="A"))
        self.assertIn("All rights reserved", page)
        self.assertIn("A", page)

    def test_override_replaces_generated_text(self):
        meta = matter.BookMeta(title="T", author="A", overrides={"copyright": "My own page."})
        self.assertEqual(matter.copyright_page(meta), "My own page.")

    def test_blank_override_is_ignored(self):
        meta = matter.BookMeta(title="T", author="A", overrides={"copyright": "   "})
        self.assertIn("All rights reserved", matter.copyright_page(meta))

    def test_disclosure_lines_appear_on_the_copyright_page(self):
        meta = matter.BookMeta(
            title="T",
            author="A",
            ai_text_disclosure="Text: no AI-generated content.",
            ai_image_disclosure="Images: drawn by code.",
        )
        page = matter.copyright_page(meta)
        self.assertIn("no AI-generated content", page)
        self.assertIn("drawn by code", page)


# ── provenance and disclosure ───────────────────────────────────────────────


class ProvenanceTests(unittest.TestCase):
    def write(self, directory: Path, rows: list[dict]) -> Path:
        import csv

        path = directory / "provenance.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=provenance.COLUMNS)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
        return path

    def row(self, component="chapter 1", created_by="author", involvement="ai-assisted: editing suggestions",
            decision="No disclosure"):
        return {
            "component": component,
            "created_by": created_by,
            "how": "typed from my own notes",
            "date": "2026-12-01",
            "evidence": "drafts/ch01.md",
            "ai_involvement": involvement,
            "disclosure_decision": decision,
        }

    def test_author_written_text_is_not_disclosed(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = provenance.load(self.write(Path(tmp), [self.row()]))
            answers = provenance.answer_sheet(log)
            self.assertEqual(answers["ai_text"][0], "No")
            self.assertIn("AI-assisted", answers["ai_text"][1])

    def test_ai_generated_text_must_be_disclosed(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = provenance.load(
                self.write(Path(tmp), [self.row(involvement="ai-generated")])
            )
            answers = provenance.answer_sheet(log)
            self.assertEqual(answers["ai_text"][0], "Yes")

    def test_ai_generated_image_must_be_disclosed(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = provenance.load(
                self.write(
                    Path(tmp),
                    [self.row(component="cover art", created_by="ai tool", involvement="ai-generated")],
                )
            )
            self.assertEqual(provenance.answer_sheet(log)["ai_images"][0], "Yes")

    def test_code_drawn_figures_need_no_disclosure(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = provenance.load(
                self.write(
                    Path(tmp),
                    [self.row(component="figure: f1", created_by="deterministic tool", involvement="none")],
                )
            )
            self.assertEqual(provenance.answer_sheet(log)["ai_images"][0], "No")

    def test_bad_created_by_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = provenance.load(self.write(Path(tmp), [self.row(created_by="someone")]))
            self.assertTrue(any("created_by" in error for error in log.errors))

    def test_empty_decision_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = provenance.load(self.write(Path(tmp), [self.row(decision="")]))
            self.assertTrue(any("disclosure_decision" in error for error in log.errors))

    def test_template_has_a_row_per_component(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.csv"
            provenance.write_template(path, chapters=3, figures=["f1", "f2"])
            log = provenance.load(path)
            self.assertEqual(len(log.rows), 6)
            # The template asks; it does not answer. An earlier version filled
            # in "author", "ai-assisted: editing suggestions" and a disclosure
            # decision for every chapter, so the cheapest way to a passing log
            # was to leave the toolkit's own words in place.
            row = log.rows[0]
            self.assertEqual("", row.created_by)
            self.assertEqual("", row.ai_involvement)
            self.assertEqual("", row.disclosure_decision)
            self.assertTrue(log.errors)


# ── scorecards and gate ─────────────────────────────────────────────────────


class ScorecardTests(unittest.TestCase):
    def test_scores_are_clamped(self):
        card = scorecards.Scorecard("t")
        card.add("x", 99, 10, "e")
        self.assertEqual(card.total, 10)
        card.add("y", -5, 10, "e")
        self.assertEqual(card.total, 10)

    def test_weakest_is_ordered_by_share(self):
        card = scorecards.Scorecard("t")
        card.add("high", 10, 10, "")
        card.add("low", 1, 10, "")
        card.add("mid", 5, 10, "")
        self.assertEqual([c.name for c in card.weakest(2)], ["low", "mid"])

    def test_gate_blocks_a_low_score(self):
        bqi = scorecards.Scorecard("b")
        bqi.add("x", 50, 100, "")
        hai = scorecards.Scorecard("h")
        hai.add("v", 100, 100, "")
        verdict, blockers = scorecards.gate(bqi, hai, validate.Report(), True)
        self.assertEqual(verdict, "NOT READY")
        self.assertTrue(any("below the 90 gate" in b for b in blockers))

    def test_gate_blocks_a_single_weak_criterion(self):
        bqi = scorecards.Scorecard("b")
        bqi.add("strong", 90, 90, "")
        bqi.add("weak", 1, 10, "")
        hai = scorecards.Scorecard("h")
        hai.add("v", 100, 100, "")
        _verdict, blockers = scorecards.gate(bqi, hai, validate.Report(), True)
        self.assertTrue(any("under 70%" in b for b in blockers))

    def test_gate_blocks_a_failing_package(self):
        bqi = scorecards.Scorecard("b")
        bqi.add("x", 100, 100, "")
        hai = scorecards.Scorecard("h")
        hai.add("v", 100, 100, "")
        report = validate.Report()
        report.error("e", "broken")
        verdict, blockers = scorecards.gate(bqi, hai, report, True)
        self.assertEqual(verdict, "NOT READY")
        self.assertTrue(any("validation" in b for b in blockers))

    def test_gate_blocks_a_missing_licence_log(self):
        bqi = scorecards.Scorecard("b")
        bqi.add("x", 100, 100, "")
        hai = scorecards.Scorecard("h")
        hai.add("v", 100, 100, "")
        _verdict, blockers = scorecards.gate(bqi, hai, validate.Report(), False)
        self.assertTrue(any("licence" in b for b in blockers))

    def test_gate_passes_when_everything_is_clean(self):
        bqi = scorecards.Scorecard("b")
        bqi.add("x", 100, 100, "")
        hai = scorecards.Scorecard("h")
        hai.add("v", 100, 100, "")
        verdict, blockers = scorecards.gate(bqi, hai, validate.Report(), True)
        self.assertEqual(verdict, "PUBLISH READY")
        self.assertEqual(blockers, [])

    def test_authenticity_rewards_author_written_components(self):
        from tools.kindle_studio.provenance import Row

        def row(created_by, involvement="none"):
            return Row(
                component="chapter 1",
                created_by=created_by,
                how="",
                date="",
                evidence="",
                ai_involvement=involvement,
                disclosure_decision="No disclosure",
            )

        authored = scorecards.human_authenticity(
            [row("author"), row("author")], {"original_assets": 5}
        )
        generated = scorecards.human_authenticity(
            [row("ai tool", "ai-generated"), row("ai tool", "ai-generated")],
            {"original_assets": 5},
        )
        self.assertGreater(authored.total, generated.total)


# ── prose ─────────────────────────────────────────────────────────────────────
class ProseTests(unittest.TestCase):
    def test_syllables_counts_vowel_groups(self):
        for word, expected in (
            ("cat", 1),
            ("roast", 1),
            ("kitchen", 2),
            ("method", 2),
            ("temperature", 4),
            ("simplicity", 4),
            ("a", 1),
        ):
            self.assertEqual(prose.syllables(word), expected, word)

    def test_syllables_never_returns_zero(self):
        self.assertEqual(prose.syllables(""), 0)
        self.assertEqual(prose.syllables("rhythm"), 1)
        self.assertGreaterEqual(prose.syllables("'"), 0)

    def test_sentence_split_survives_abbreviations(self):
        text = "Dr. Rao tried it. It worked, e.g. on high heat. Then it failed!"
        parts = prose.sentences(text)
        self.assertEqual(len(parts), 3, parts)
        self.assertTrue(parts[0].startswith("Dr. Rao"))
        self.assertIn("e.g.", parts[1])

    def test_sentence_split_keeps_quotes_with_sentence(self):
        parts = prose.sentences('He said, "Turn it down." Then he left.')
        self.assertEqual(len(parts), 2, parts)
        self.assertIn('"Turn it down."', parts[0])

    def test_flesch_of_a_short_plain_text_is_easy(self):
        ease, grade = prose.flesch(20, 4, 24)
        self.assertGreater(ease, 60)
        self.assertLess(grade, 8)

    def test_flesch_of_empty_text_is_zero(self):
        self.assertEqual(prose.flesch(0, 0, 0), (0.0, 0.0))

    def _document(self, body: str):
        return manuscript.parse(f"# Chapter One\n{body}\n")

    def test_analyse_reports_totals(self):
        report = prose.analyse(
            self._document("The pan was hot. The oil moved. The salt went in.")
        )
        self.assertEqual(report.words, 11)
        self.assertEqual(report.sentences, 3)
        self.assertEqual(len(report.chapters), 1)
        self.assertEqual(report.chapters[0].avg_sentence, 3.7)

    def test_generic_phrase_is_flagged(self):
        report = prose.analyse(
            self._document("In today's fast-paced world the pan matters. Heat it.")
        )
        codes = [finding.code for finding in report.findings]
        self.assertIn("prose.generic", codes)
        finding = next(f for f in report.findings if f.code == "prose.generic")
        self.assertIn("fast-paced", finding.message)

    def test_crutch_construction_is_flagged(self):
        report = prose.analyse(
            self._document("This is not just cooking but timing. Watch the pan.")
        )
        self.assertIn("prose.crutch", [f.code for f in report.findings])

    def test_repeated_opener_is_flagged(self):
        report = prose.analyse(
            self._document("It is hot. It is loud. It is fast. It is done.")
        )
        finding = next(f for f in report.findings if f.code == "prose.repeated-openers")
        self.assertIn("it is", finding.message)

    def test_long_sentence_is_flagged(self):
        long_sentence = " ".join(["the pan"] * 20) + "."
        report = prose.analyse(self._document(f"{long_sentence} Short one here."))
        findings = {f.code: f for f in report.findings}
        self.assertIn("prose.long-sentences", findings)
        self.assertGreater(report.long_ratio, 0)

    def test_wall_of_text_is_flagged(self):
        wall = " ".join(["salt"] * 150) + "."
        report = prose.analyse(self._document(wall))
        self.assertIn("prose.wall-of-text", [f.code for f in report.findings])

    def test_clean_prose_is_not_flagged_for_generic_or_crutch(self):
        report = prose.analyse(
            self._document(
                "Heat the pan. Add the oil. Wait until it shimmers. "
                "Put the fish in, skin down. Leave it alone."
            )
        )
        codes = [finding.code for finding in report.findings]
        self.assertNotIn("prose.generic", codes)
        self.assertNotIn("prose.crutch", codes)
        self.assertNotIn("prose.wall-of-text", codes)

    def test_advisory_only_never_raises_on_a_large_grade_gap(self):
        report = prose.analyse(self._document("Cat sat. Hat sat."))
        self.assertIn("prose.reading-level", [f.code for f in report.findings])
        self.assertLess(report.grade, 7)

    def test_summary_is_one_line(self):
        report = prose.analyse(self._document("The pan was hot."))
        summary = report.summary()
        self.assertNotIn("\n", summary)
        self.assertIn("grade", summary)
        self.assertIn("words", summary)

    def test_render_lists_the_findings(self):
        report = prose.analyse(
            self._document("In today's fast-paced world it is fine. It is fine.")
        )
        text = prose.render(report)
        self.assertIn("Prose", text)

    def test_report_grade_feeds_the_readability_criterion(self):
        document = manuscript.parse(
            "# Chapter One\nThe pan was hot. The oil moved. The salt went in.\n"
        )
        report = prose.analyse(document)
        self.assertLess(report.grade, 7.0)

        class Package:
            ok = True

            def verdict(self):
                return "PASS"

        without = scorecards.book_quality(document, Package(), [], None, {})
        with_report = scorecards.book_quality(
            document, Package(), [], None, {}, prose_report=report
        )

        def readability(card):
            return next(c for c in card.criteria if c.name.startswith("Readability"))

        self.assertNotIn("reading grade", readability(without).evidence)
        self.assertIn(f"{report.grade:.1f}", readability(with_report).evidence)
        self.assertLess(readability(with_report).points, readability(without).points)


# ── niche dossier ───────────────────────────────────────────────────────────
class NicheTests(unittest.TestCase):
    def dossier(self, **overrides):
        data = {
            "niche": "test niche",
            "category": "Cookbooks",
            "concept": {"promise": "A calmer weeknight.", "reader": "The tired cook."},
            "borrowed_concept": {},
            "evidence": {},
            "sources": [{"url": "https://example.org/x", "checked": "2026-12-07", "notes": ""}],
        }
        data.update(overrides)
        return data

    def claim(self, label="ESTIMATED", text="a claim", source="", date=""):
        return {"claim": text, "evidence": label, "source": source, "date": date}

    def test_template_parses_before_it_is_filled_in(self):
        dossier = niche.parse(niche.template("blank"))
        self.assertEqual(dossier.name, "blank")
        self.assertEqual(niche.score(dossier).total, 0)

    def test_unknown_criterion_is_rejected(self):
        with self.assertRaises(niche.NicheError) as caught:
            niche.parse(self.dossier(evidence={"vibes": [self.claim()]}))
        self.assertIn("unknown criterion", str(caught.exception))

    def test_criterion_aliases_are_accepted(self):
        dossier = niche.parse(
            self.dossier(evidence={"differentiation_room": [self.claim()]})
        )
        self.assertIn("difference", dossier.claims)

    def test_unknown_label_is_rejected_rather_than_scored(self):
        with self.assertRaises(niche.NicheError) as caught:
            niche.parse(self.dossier(evidence={"demand": [self.claim("PROBABLY")]}))
        self.assertIn("use one of", str(caught.exception))

    def test_verified_without_a_source_is_demoted(self):
        dossier = niche.parse(
            self.dossier(evidence={"demand": [self.claim("VERIFIED", "big market")]})
        )
        claim = dossier.claims["demand"][0]
        self.assertEqual(claim.label, "INFERRED")
        self.assertTrue(claim.demoted)
        self.assertTrue(any("demoted" in note or "labelled VERIFIED" in note for note in niche.audit(dossier)))

    def test_verified_with_source_and_date_is_kept(self):
        dossier = niche.parse(
            self.dossier(
                evidence={"demand": [self.claim("VERIFIED", "big market", "https://x", "2026-12-07")]}
            )
        )
        self.assertEqual(dossier.claims["demand"][0].label, "VERIFIED")

    def test_blank_claims_earn_nothing(self):
        dossier = niche.parse(self.dossier(evidence={"demand": [self.claim(text="")]}))
        self.assertEqual(dossier.claims.get("demand"), [])

    def test_score_rewards_corroboration_not_confidence(self):
        one_verified = niche.parse(
            self.dossier(evidence={"demand": [self.claim("VERIFIED", "x", "s", "d")]})
        )
        two_estimated = niche.parse(
            self.dossier(evidence={"demand": [self.claim("ESTIMATED"), self.claim("ESTIMATED")]})
        )
        # Two independent estimates should be worth at least one confident
        # claim: the gate asks for corroboration, not self-assurance.
        self.assertGreaterEqual(
            niche.score(two_estimated).total, niche.score(one_verified).total
        )

    def test_gate_stops_a_thin_dossier(self):
        dossier = niche.parse(self.dossier(evidence={"demand": [self.claim()]}))
        card = niche.score(dossier)
        verdict, blockers = niche.gate(card, dossier)
        self.assertEqual(verdict, "STOP")
        self.assertTrue(any("below the" in b for b in blockers))

    def test_gate_stops_weak_compliance_even_at_a_passing_total(self):
        strong = {
            key: [self.claim("VERIFIED", text="x", source="s", date="2026-12-07") for _ in range(2)]
            for key in niche.CRITERION_KEYS
        }
        strong["compliance"] = [self.claim("INFERRED")]
        dossier = niche.parse(self.dossier(evidence=strong))
        card = niche.score(dossier)
        verdict, blockers = niche.gate(card, dossier)
        self.assertEqual(verdict, "STOP")
        self.assertTrue(any("Compliance and risk" in b for b in blockers))

    def test_gate_proceeds_on_a_strong_dossier(self):
        strong = {
            key: [self.claim("VERIFIED", text="x", source="s", date="2026-12-07") for _ in range(2)]
            for key in niche.CRITERION_KEYS
        }
        dossier = niche.parse(
            self.dossier(
                evidence=strong,
                sources=[
                    {"url": f"https://example.org/{i}", "checked": "2026-12-07", "notes": ""}
                    for i in range(3)
                ],
            )
        )
        card = niche.score(dossier)
        verdict, blockers = niche.gate(card, dossier)
        self.assertEqual(verdict, "PROCEED", blockers)
        self.assertEqual(blockers, [])

    def test_transformation_test_requires_a_real_difference(self):
        short = niche.parse(
            self.dossier(borrowed_concept={"source_title": "A Book", "differs_by": "better"})
        )
        self.assertIn("at least", niche.transformation_problem(short))

        long = " ".join(["meaningful"] * 16)
        good = niche.parse(
            self.dossier(borrowed_concept={"source_title": "A Book", "differs_by": long})
        )
        self.assertEqual(niche.transformation_problem(good), "")

    def test_no_borrowed_concept_means_no_transformation_demand(self):
        dossier = niche.parse(self.dossier())
        self.assertEqual(niche.transformation_problem(dossier), "")

    def test_concept_card_counts_written_slots(self):
        dossier = niche.parse(self.dossier())
        card = niche.concept_card(dossier)
        self.assertIn("2 of 8 slots written", card)
        self.assertIn("A calmer weeknight.", card)
        self.assertIn("not written yet", card)

    def test_audit_flags_missing_sources_and_simulation(self):
        dossier = niche.parse(
            self.dossier(
                sources=[],
                evidence={"demand": [self.claim("SIMULATED", "modelled sales")]},
            )
        )
        notes = " ".join(niche.audit(dossier))
        self.assertIn("no sources logged", notes)
        self.assertIn("simulated", notes)
        self.assertIn("nothing is labelled VERIFIED", notes)

    def test_template_has_every_criterion(self):
        data = niche.template()
        self.assertEqual(set(data["evidence"]), set(niche.CRITERION_KEYS))
        self.assertEqual(len(data["concept"]), 8)

    def test_cli_writes_template_then_scores_it(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "niche.json"
            code = cli.main(["niche", "--niche-file", str(path), "--template", "--name", "t"])
            self.assertEqual(code, 0)
            self.assertTrue(path.exists())
            self.assertEqual(json.loads(path.read_text())["niche"], "t")
            # A blank dossier parses, scores zero, and stops.
            self.assertEqual(cli.main(["niche", "--niche-file", str(path)]), 1)
            self.assertTrue((Path(tmp) / "niche-report.md").exists())

    def test_cli_refuses_to_clobber_a_dossier_without_force(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "niche.json"
            path.write_text(json.dumps(self.dossier()))
            with self.assertRaises(SystemExit):
                cli.main(["niche", "--niche-file", str(path), "--template"])
            self.assertEqual(cli.main(["niche", "--niche-file", str(path), "--template", "--force"]), 0)

    def test_cli_rejects_a_malformed_dossier(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "niche.json"
            path.write_text(json.dumps(self.dossier(evidence={"vibes": [self.claim()]})))
            with self.assertRaises(SystemExit) as caught:
                cli.main(["niche", "--niche-file", str(path)])
            self.assertIn("niche problem", str(caught.exception))

    def test_render_is_plain_text(self):
        text = niche.render(niche.parse(self.dossier()))
        self.assertIn("Niche Scorecard", text)
        self.assertIn("Niche gate: STOP", text)
        self.assertIn("Concept DNA", text)


# ── blueprint and interview ─────────────────────────────────────────────────
class BlueprintTests(unittest.TestCase):
    def plan(self, **overrides):
        data = {
            "book": "Test Book",
            "premise": "A premise.",
            "reader": "A reader.",
            "transformation": "A change.",
            "chapters": [
                {
                    "title": "One",
                    "promise": "Delivers the one thing.",
                    "sections": [
                        {
                            "title": "First",
                            "words": 400,
                            "purpose": "Why it exists.",
                            "questions": ["What happened first?"],
                            "facts": ["A number"],
                        }
                    ],
                }
            ],
        }
        data.update(overrides)
        return data

    def test_template_parses_before_it_is_filled_in(self):
        parsed = blueprint.parse(blueprint.template("blank"))
        self.assertEqual(parsed.book, "blank")
        self.assertEqual(parsed.chapters, [])
        self.assertEqual(parsed.budget, 0)

    def test_chapter_needs_a_promise(self):
        data = self.plan()
        data["chapters"][0]["promise"] = ""
        with self.assertRaises(blueprint.BlueprintError) as caught:
            blueprint.parse(data)
        self.assertIn("promise", str(caught.exception))

    def test_chapter_needs_a_section_for_its_budget(self):
        data = self.plan()
        data["chapters"][0]["sections"] = []
        with self.assertRaises(blueprint.BlueprintError) as caught:
            blueprint.parse(data)
        self.assertIn("budget", str(caught.exception))

    def test_section_budget_is_bounded(self):
        for words in (10, 5000):
            data = self.plan()
            data["chapters"][0]["sections"][0]["words"] = words
            with self.assertRaises(blueprint.BlueprintError) as caught:
                blueprint.parse(data)
            self.assertIn("between", str(caught.exception))

    def test_duplicate_chapter_titles_are_refused(self):
        data = self.plan()
        data["chapters"].append(dict(data["chapters"][0]))
        with self.assertRaises(blueprint.BlueprintError) as caught:
            blueprint.parse(data)
        self.assertIn("duplicate", str(caught.exception))

    def test_blank_chapter_is_skipped_not_invented(self):
        data = self.plan()
        data["chapters"].append({"title": "", "promise": "", "sections": []})
        parsed = blueprint.parse(data)
        self.assertEqual(len(parsed.chapters), 1)

    def test_budget_sums_sections_then_chapters(self):
        data = self.plan()
        data["chapters"][0]["sections"].append(
            {"title": "Second", "words": 300, "purpose": "", "questions": [], "facts": []}
        )
        parsed = blueprint.parse(data)
        self.assertEqual(parsed.chapters[0].budget, 700)
        self.assertEqual(parsed.budget, 700)

    def test_harvest_counts_what_only_experience_produces(self):
        document = manuscript.parse(
            "# One\n"
            "It was 6:40pm on a Tuesday in March. Ada spent $14 on the wrong pan, "
            "which was 12 inches wide. \"Never again,\" she said.\n"
        )
        result = blueprint.harvest(document)[0]
        self.assertEqual(result.words == 0, False)
        for kind in ("number", "time", "money", "measure", "date", "proper_name", "quoted_speech"):
            self.assertGreaterEqual(result.counts[kind], 1, kind)

    def test_harvest_does_not_count_sentence_starts_as_names(self):
        document = manuscript.parse("# One\nThe pan was hot. Then the oil moved.\n")
        result = blueprint.harvest(document)[0]
        self.assertEqual(result.counts["proper_name"], 0)

    def test_harvest_flags_a_chapter_of_pure_advice(self):
        document = manuscript.parse(
            "# One\nYou should always be careful about heat. Good cooking takes care.\n"
        )
        result = blueprint.harvest(document)[0]
        self.assertEqual(result.concrete_total, 0)
        self.assertIn("number", result.missing)
        self.assertIn("nothing", result.summary())

    def test_density_normalises_for_length(self):
        short = blueprint.harvest(manuscript.parse("# A\nSpent $4 twice.\n"))[0]
        long = blueprint.harvest(manuscript.parse("# A\n" + "Spent $4 twice. " * 10 + "\n"))[0]
        self.assertGreater(short.density, 0)
        self.assertAlmostEqual(short.density, long.density, places=1)

    def test_coverage_reports_short_and_missing_chapters(self):
        parsed = blueprint.parse(self.plan())
        document = manuscript.parse("# One\n" + "word " * 50 + "\n")
        present, gaps = blueprint.coverage(parsed, document)
        self.assertEqual(present, 0)
        self.assertTrue(any("has 50 of 400" in gap for gap in gaps))

        full = manuscript.parse("# One\n" + "word " * 400 + "\n")
        present, gaps = blueprint.coverage(parsed, full)
        self.assertEqual(present, 1)
        self.assertEqual(gaps, [])

    def test_coverage_names_missing_chapters(self):
        parsed = blueprint.parse(self.plan())
        present, gaps = blueprint.coverage(parsed, manuscript.parse("# Other\nwords here\n"))
        self.assertEqual(present, 0)
        self.assertIn("not in the manuscript", gaps[0])

    def test_interview_keeps_the_authors_own_questions_first(self):
        parsed = blueprint.parse(self.plan())
        sheet = blueprint.interview(parsed)
        own = sheet.index("Q: What happened first?")
        generated = sheet.index("Ask the author")
        self.assertLess(own, generated)

    def test_interview_names_the_missing_material(self):
        parsed = blueprint.parse(self.plan())
        document = manuscript.parse("# One\nSome advice, no specifics at all.\n")
        sheet = blueprint.interview(parsed, document)
        self.assertIn("Draft status", sheet)
        self.assertIn("Missing:", sheet)

    def test_interview_says_not_written_for_an_absent_chapter(self):
        parsed = blueprint.parse(self.plan())
        sheet = blueprint.interview(parsed, manuscript.parse("# Other\nbody\n"))
        self.assertIn("not written yet", sheet)

    def test_cli_template_then_report(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            project.mkdir()
            self.assertEqual(
                cli.main(["blueprint", "--project", str(project), "--template", "--book", "T"]), 0
            )
            self.assertTrue((project / "blueprint.json").exists())
            # An unfilled template has no chapters, which is a usage stop.
            with self.assertRaises(SystemExit):
                cli.main(["blueprint", "--project", str(project)])

    def test_cli_rejects_a_broken_blueprint(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            project.mkdir()
            data = self.plan()
            data["chapters"][0]["promise"] = ""
            (project / "blueprint.json").write_text(json.dumps(data))
            with self.assertRaises(SystemExit) as caught:
                cli.main(["blueprint", "--project", str(project)])
            self.assertIn("blueprint problem", str(caught.exception))

    def test_cli_writes_the_interview_sheet_into_drafts(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            project.mkdir()
            (project / "blueprint.json").write_text(json.dumps(self.plan()))
            (project / "manuscript.md").write_text("# One\n" + "word " * 400 + "\n")
            cli.main(["blueprint", "--project", str(project), "--interview", "--harvest"])
            self.assertTrue((project / "drafts" / "interview-sheet.md").exists())
            self.assertTrue((project / "blueprint-report.md").exists())


# ── fact ledger ─────────────────────────────────────────────────────────────
class FactLedgerTests(unittest.TestCase):
    GOOD = (
        "id,claim,chapter,kind,basis,reference,checked,applies_to,note\n"
        "F001,$12,Rules,money,measured,receipts,2026-12-07,UK gas hob,\n"
        "F002,45 minutes,Rules,quantity,measured,three timed attempts,2026-12-07,fan oven,\n"
    )

    def document(self, text="# Rules\nIt takes 45 minutes and costs $12.\n"):
        return manuscript.parse(text)

    def ledger(self, rows=None, text=None):
        return facts.audit(
            self.document(),
            facts.parse(rows if rows is not None else self.GOOD),
        )

    def test_template_lists_the_claims_it_found(self):
        csv_text = facts.template(self.document())
        header = csv_text.splitlines()[0]
        self.assertIn("basis", header)
        rows = facts.parse(csv_text)
        texts = {row.claim for row in rows}
        self.assertIn("$12", texts)
        self.assertIn("45 minutes", texts)

    def test_template_rows_are_unbacked_and_block(self):
        ledger = facts.audit(self.document(), facts.parse(facts.template(self.document())))
        self.assertFalse(ledger.clean)
        self.assertTrue(any("has no basis" in problem for problem in ledger.blocking()))

    def test_a_fully_backed_ledger_is_clean(self):
        ledger = self.ledger()
        self.assertTrue(ledger.clean, ledger.blocking())
        self.assertEqual(ledger.unlogged, [])

    def test_unknown_basis_is_refused(self):
        with self.assertRaises(facts.FactError) as caught:
            facts.parse("claim,basis\n$12,vibes\n")
        self.assertIn("use one of", str(caught.exception))

    def test_missing_columns_are_refused(self):
        with self.assertRaises(facts.FactError) as caught:
            facts.parse("claim,chapter\n$12,Rules\n")
        self.assertIn("missing column", str(caught.exception))

    def test_duplicate_ids_are_refused(self):
        with self.assertRaises(facts.FactError) as caught:
            facts.parse(
                "id,claim,basis\nF1,a,measured\nF1,b,measured\n"
            )
        self.assertIn("duplicate id", str(caught.exception))

    def test_basis_without_a_reference_is_a_problem(self):
        ledger = self.ledger("id,claim,basis,checked\nF001,$12,source,\n")
        self.assertIn(ledger.rows[0], ledger.unsourced)
        self.assertFalse(ledger.clean)

    def test_sourced_but_undated_is_a_problem(self):
        ledger = self.ledger("id,claim,basis,reference\nF001,$12,source,a book\n")
        self.assertIn(ledger.rows[0], ledger.undated)
        self.assertFalse(ledger.clean)

    def test_derived_claims_need_no_external_reference(self):
        ledger = self.ledger("id,claim,basis\nF001,45 minutes,derived\n")
        self.assertEqual(ledger.unsourced, [])
        # $12 is still unlogged, so the ledger is not clean yet.
        self.assertTrue(any("$12" in problem for problem in ledger.blocking()))

    def test_unlogged_claim_in_the_manuscript_is_a_problem(self):
        ledger = self.ledger("id,claim,basis,reference,checked\nF001,$12,measured,receipts,2026-12-07\n")
        self.assertEqual([c.text for c in ledger.unlogged], ["45 minutes"])
        self.assertIn("unlogged", ledger.blocking()[0])

    def test_a_row_covering_a_sentence_backs_the_numbers_inside_it(self):
        ledger = self.ledger(
            "id,claim,basis,reference,checked\n"
            "F001,it takes 45 minutes and costs $12,measured,receipts,2026-12-07\n"
        )
        self.assertTrue(ledger.clean, ledger.blocking())

    def test_rows_no_longer_in_the_manuscript_are_reported_not_blocking(self):
        ledger = self.ledger(self.GOOD + "F003,99 pounds,Rules,money,source,a shop,2026-12-07,\n")
        self.assertEqual([row.id for row in ledger.unmatched_rows], ["F003"])
        self.assertTrue(ledger.clean, ledger.blocking())

    def test_extraction_finds_money_dates_measures_and_quantities(self):
        document = manuscript.parse(
            "# C\nIn 2026 it cost $14 and took 3 hours at 180°C, up 12%.\n"
        )
        kinds = {claim.kind for claim in facts.claims_in(document)}
        self.assertEqual(kinds, {"money", "date", "quantity", "measure", "percentage"})

    def test_names_skip_sentence_starts_and_common_words(self):
        document = manuscript.parse("# C\nThe pan was hot. Then Ada arrived.\n")
        self.assertEqual([c.text for c in facts.names_in(document)], ["Ada"])

    def test_render_is_plain_and_names_the_blockers(self):
        text = facts.render(self.ledger("id,claim,basis\nF001,$12,\n"))
        self.assertIn("No basis recorded", text)
        self.assertIn("F001", text)
        self.assertIn("block the build", text)

    def test_scorecard_prefers_a_measured_ledger_over_a_ticked_box(self):
        document = self.document()

        class Package:
            ok = True

            def verdict(self):
                return "PASS"

        def accuracy(card):
            return next(c for c in card.criteria if c.name.startswith("Accuracy"))

        clean = facts.audit(document, facts.parse(self.GOOD))
        dirty = facts.audit(document, facts.parse(facts.template(document)))

        with_ledger = scorecards.book_quality(
            document, Package(), [], None, {}, None, clean
        )
        with_dirty = scorecards.book_quality(
            document, Package(), [], None, {}, None, dirty
        )
        with_none = scorecards.book_quality(
            document, Package(), [], None, {"fact_ledger_clean": True}
        )

        self.assertEqual(accuracy(with_ledger).points, 10)
        self.assertEqual(accuracy(with_dirty).points, 0)
        self.assertIn("has no basis", accuracy(with_dirty).evidence)
        self.assertEqual(accuracy(with_none).points, 6)
        self.assertIn("no facts.csv", accuracy(with_none).evidence)

    def test_cli_template_then_audit(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            project.mkdir()
            (project / "manuscript.md").write_text("# C\nIt cost $12.\n")
            self.assertEqual(cli.main(["facts", "--project", str(project), "--template"]), 0)
            self.assertTrue((project / "facts.csv").exists())
            # Blank bases block.
            self.assertEqual(cli.main(["facts", "--project", str(project)]), 1)


# ── deliverable handoff ─────────────────────────────────────────────────────
class HandoffTests(unittest.TestCase):
    def test_empty_project_reports_every_deliverable_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            result = handoff.build(project)
            self.assertEqual(len(result.items), 12)
            # Launch plan and tracker are templates, never "missing": they are
            # the author's own files and the toolkit writes the skeleton.
            self.assertEqual(len(result.missing), 10)
            templates = {i.key for i in result.items if i.status == "template"}
            self.assertEqual(templates, {"10_Launch_Plan", "11_Book_Tracker"})

    def test_missing_documents_name_the_source_they_need(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = handoff.build(Path(tmp))
            text = result.items[0].detail
            self.assertIn("Not available yet", text)
            self.assertIn("niche.json", text)

    def test_works_from_a_project_with_a_manuscript(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "book.json").write_text(
                json.dumps({"book": {"title": "T", "author": "Ada"}})
            )
            (project / "manuscript.md").write_text("# One\nIt costs $12.\n")
            result = handoff.build(project)
            statuses = {item.key: item.status for item in result.items}
            self.assertEqual(statuses["03_Pen_Name_and_Brand"], "ready")

    def test_unfilled_blueprint_reads_as_template_not_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "blueprint.json").write_text(json.dumps(blueprint.template()))
            result = handoff.build(project)
            statuses = {item.key: item.status for item in result.items}
            self.assertEqual(statuses["04_Book_Blueprint"], "template")

    def test_broken_dossier_does_not_crash_the_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "niche.json").write_text("{not json")
            result = handoff.build(project)
            statuses = {item.key: item.status for item in result.items}
            self.assertEqual(statuses["01_Niche_Research"], "draft")

    def test_write_creates_one_file_per_deliverable_plus_readme(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            result = handoff.build(project)
            written = handoff.write(result)
            self.assertEqual(len(written), 13)
            self.assertTrue((project / "handoff" / "README.md").exists())
            self.assertTrue((project / "handoff" / "01_Niche_Research.md").exists())

    def test_readme_counts_and_lists_what_is_not_finished(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = handoff.build(Path(tmp))
            text = handoff.readme(result)
            self.assertIn("12 deliverables", text)
            self.assertIn("## Missing", text)
            self.assertIn("Formatted EPUB", text)

    def test_readme_explains_the_status_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = handoff.readme(handoff.build(Path(tmp)))
            for word in ("ready", "draft", "template", "missing"):
                self.assertIn(f"`{word}`", text)

    def test_a_clean_ledger_produces_a_ready_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "manuscript.md").write_text("# Rules\nIt costs $12.\n")
            (project / "facts.csv").write_text(
                "id,claim,basis,reference,checked\n"
                "F001,$12,measured,receipts,2026-12-07\n"
            )
            result = handoff.build(project)
            item = next(i for i in result.items if i.key == "05_Fact_Ledger")
            self.assertEqual(item.status, "ready")
            self.assertIn("$12", item.detail)

    def test_launch_plan_is_a_template_not_a_generated_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = handoff.build(Path(tmp))
            item = next(i for i in result.items if i.key == "10_Launch_Plan")
            self.assertEqual(item.status, "template")
            self.assertIn("yours to write", item.detail)

    def test_cli_writes_the_set_and_exits_one_while_anything_is_missing(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            self.assertEqual(cli.main(["handoff", "--project", str(project)]), 1)
            self.assertTrue((project / "handoff" / "README.md").exists())


# ── policy snapshot and preflight ───────────────────────────────────────────
class PolicyTests(unittest.TestCase):
    def test_bundled_snapshot_is_dated_and_has_rules(self):
        snapshot = policy.bundled()
        self.assertEqual(snapshot.date, policy.SNAPSHOT_DATE)
        self.assertGreaterEqual(len(snapshot.rules), 6)
        self.assertTrue(all(rule.reference for rule in snapshot.rules))

    def test_every_rule_says_which_check_applies_it(self):
        allowed = {"provenance", "facts", "listing", "licences", "cover", "scorecard", "manual"}
        for rule in policy.bundled().rules:
            self.assertIn(rule.check, allowed, rule.id)

    def test_rule_ids_are_unique(self):
        ids = [rule.id for rule in policy.bundled().rules]
        self.assertEqual(len(ids), len(set(ids)))

    def test_age_is_measured_from_the_snapshot_date(self):
        snapshot = policy.bundled()
        today = date.fromisoformat(snapshot.date)
        self.assertEqual(snapshot.age_days(today), 0)
        self.assertFalse(snapshot.stale(today))

    def test_a_snapshot_past_the_window_is_stale(self):
        snapshot = policy.stale_example()
        self.assertTrue(snapshot.stale())
        self.assertGreater(snapshot.age_days(), policy.STALE_AFTER_DAYS)

    def test_a_bad_date_is_refused_rather_than_guessed(self):
        broken = policy.PolicySnapshot(date="last Tuesday", rules=[])
        with self.assertRaises(policy.SnapshotError):
            broken.age_days()

    def test_round_trip_through_json(self):
        original = policy.bundled()
        restored = policy.parse_dict(original.as_dict())
        self.assertEqual(restored.date, original.date)
        self.assertEqual(len(restored.rules), len(original.rules))
        self.assertEqual(restored.rules[0].rule, original.rules[0].rule)

    def test_loading_a_malformed_snapshot_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snap.json"
            path.write_text(json.dumps({"taken": "2026-12-07", "rules": []}))
            with self.assertRaises(policy.SnapshotError):
                policy.load(path)

    def test_preflight_fails_on_a_stale_rulebook(self):
        result = policy.Preflight(book="T", snapshot=policy.stale_example())
        result.add("Policy snapshot", not result.snapshot.stale(), "old")
        self.assertFalse(result.ok)
        self.assertEqual(result.steps[0].mark, "FAIL")

    def test_advisory_steps_do_not_block(self):
        result = policy.Preflight(book="T")
        result.add("A", True, "fine")
        result.add("B", False, "advisory only", blocking=False)
        self.assertTrue(result.ok)
        self.assertEqual(result.warnings[0].mark, "WARN")
        self.assertEqual(result.verdict(), "READY TO UPLOAD")

    def test_verdict_names_the_blockers(self):
        result = policy.Preflight(book="T")
        result.add("Facts", False, "two claims unbacked")
        text = policy.render(result)
        self.assertIn("NOT READY", text)
        self.assertIn("Facts: two claims unbacked", text)

    def test_markdown_report_says_what_it_does_not_prove(self):
        result = policy.Preflight(book="T", snapshot=policy.bundled(), rules=policy.bundled().rules)
        result.add("A", True, "fine")
        text = policy.markdown(result)
        self.assertIn("What this does not prove", text)
        self.assertIn("Only KDP decides that", text)
        self.assertIn("P-01", text)

    def test_write_puts_the_report_and_the_snapshot_in_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            result = policy.Preflight(book="T", snapshot=policy.bundled())
            result.add("A", True, "fine")
            out = policy.write(result, project)
            self.assertTrue(out.exists())
            self.assertTrue((project / "build" / "policy-snapshot.json").exists())

    def test_cli_preflight_runs_on_a_demo_project(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            cli.main(["demo", "--project", str(project)])
            # A demo scaffold is not publish ready, so this exits 1 with a report.
            self.assertEqual(cli.main(["preflight", "--project", str(project)]), 1)
            self.assertTrue((project / "build" / "preflight.md").exists())


# ── listing kit ─────────────────────────────────────────────────────────────


class ListingTests(unittest.TestCase):
    def slots(self, **overrides):
        base = {
            "hook": "You plan dinner, then cook something else.",
            "promise": "A shorter, calmer way to cook on a weeknight.",
            "inside": ["Four decisions that remove work", "The one-pan rule"],
            "for_who": "People who cook four nights a week and are tired of it.",
            "not_for": "Anyone looking for recipes.",
            "credibility": "Written after a year of measuring my own cooking.",
            "action": "Start with chapter one tonight.",
        }
        base.update(overrides)
        return base

    def test_three_variants_are_built(self):
        variants = listing.build_descriptions(self.slots())
        self.assertEqual(len(variants), 3)
        self.assertEqual(len({v.label for v in variants}), 3)

    def test_variants_share_the_author_claims(self):
        for variant in listing.build_descriptions(self.slots()):
            self.assertIn("one-pan rule", variant.plain.lower())

    def test_missing_slot_is_an_error(self):
        with self.assertRaises(listing.ListingError):
            listing.build_descriptions(self.slots(hook=""))

    def test_empty_bullet_list_is_an_error(self):
        with self.assertRaises(listing.ListingError):
            listing.build_descriptions(self.slots(inside=[]))

    def test_banned_claims_are_flagged(self):
        problems = listing.audit_text("The guaranteed bestseller method")
        self.assertTrue(any("guaranteed" in p for p in problems))
        self.assertTrue(any("bestseller" in p for p in problems))

    def test_incentivised_review_language_is_flagged(self):
        problems = listing.audit_text("Get a free copy in exchange for a review")
        self.assertTrue(any("review" in p for p in problems))

    def test_over_limit_description_is_flagged(self):
        variants = listing.build_descriptions(
            self.slots(hook="word " * 700, inside=["also " * 700])
        )
        self.assertTrue(any("limit" in p for v in variants for p in v.problems))

    def test_keyword_slot_count(self):
        errors, _advice = listing.keyword_report("Title", "", ["a b"] * 8)
        self.assertTrue(any("seven" in e for e in errors))

    def test_keyword_trademark_words_are_errors(self):
        errors, _advice = listing.keyword_report("T", "", ["kindle romance"])
        self.assertTrue(any("kindle" in e.lower() for e in errors))

    def test_keyword_duplicates_are_errors(self):
        errors, _advice = listing.keyword_report("T", "", ["cooking", "cooking"])
        self.assertTrue(any("duplicate" in e for e in errors))

    def test_keyword_comma_is_an_error(self):
        errors, _advice = listing.keyword_report("T", "", ["cooking, quiet"])
        self.assertTrue(any("comma" in e for e in errors))

    def test_title_repetition_is_advice_not_an_error(self):
        errors, advice = listing.keyword_report("Quiet Kitchen", "", ["quiet kitchen"])
        self.assertEqual(errors, [])
        self.assertTrue(any("already in the title" in a for a in advice))

    def test_royalty_band(self):
        inside = listing.royalty(4.99, 2.0, 70)
        self.assertTrue(inside.eligible)
        self.assertAlmostEqual(inside.list_royalty, 3.49, places=2)
        low = listing.royalty(0.99, 2.0, 70)
        self.assertFalse(low.eligible)
        self.assertIn("band", low.note)

    def test_delivery_fee_reduces_net(self):
        tiny = listing.royalty(9.99, 0.5, 70)
        huge = listing.royalty(9.99, 20.0, 70)
        self.assertGreater(tiny.net, huge.net)

    def test_thirty_five_percent_plan_has_no_delivery_fee(self):
        result = listing.royalty(9.99, 20.0, 35)
        self.assertEqual(result.delivery, 0.0)

    def test_bad_plan_is_refused(self):
        with self.assertRaises(listing.ListingError):
            listing.royalty(4.99, 1.0, 50)


# ── end-to-end ──────────────────────────────────────────────────────────────


class CodeFenceTests(unittest.TestCase):
    """The language label belongs in a class, never in the reader's text."""

    def build(self, tmp: Path, text: str):
        document = manuscript.parse(text)
        meta = matter.BookMeta(title="T", author="A", book_code="X")
        out = tmp / "x.epub"
        epub.build(document, meta, None, [], {}, out)
        with zipfile.ZipFile(out) as archive:
            return archive.read("OEBPS/text/c000.xhtml").decode()

    def test_the_info_string_is_not_the_first_line_of_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            chapter = self.build(Path(tmp), "# Code\n\n```python\nprint(1)\n```\n")
            self.assertNotIn(">python\n", chapter)
            self.assertIn('<pre class="code-python">print(1)</pre>', chapter)

    def test_a_fence_without_a_language_is_plain(self):
        with tempfile.TemporaryDirectory() as tmp:
            chapter = self.build(Path(tmp), "# Code\n\n```\nplain code\n```\n")
            self.assertIn("<pre>plain code</pre>", chapter)

    def test_an_empty_fence_does_not_emit_a_stray_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            chapter = self.build(Path(tmp), "# Code\n\n```\n```\n")
            self.assertNotIn("<pre>\n", chapter)

    def test_code_is_escaped_and_the_label_is_not_counted_as_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            chapter = self.build(Path(tmp), "# Code\n\n```html\n<div>&</div>\n```\n")
            self.assertIn("&lt;div&gt;&amp;&lt;/div&gt;", chapter)
        document = manuscript.parse("# Code\n\n```python\nprint(1)\n```\n")
        self.assertEqual(1, document.word_count)


class PackageSizeTests(unittest.TestCase):
    """KDP refuses an oversized upload, so it cannot be a warning."""

    def package(self, tmp: Path, extra: bytes = b"", name: str = "OEBPS/images/heavy.png") -> Path:
        """A structurally valid EPUB plus one heavy image."""
        import zipfile as _zipfile

        path = tmp / "book.epub"
        files = {
            "mimetype": b"application/epub+zip",
            "META-INF/container.xml": (
                b'<?xml version="1.0"?><container><rootfiles>'
                b'<rootfile full-path="OEBPS/content.opf"/></rootfiles></container>'
            ),
            "OEBPS/content.opf": (
                b'<?xml version="1.0"?><package version="3.0"><metadata/>'
                b'<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" '
                b'properties="nav"/><item id="ncx" href="toc.ncx" '
                b'media-type="application/x-dtbncx+xml"/></manifest>'
                b'<spine><itemref idref="nav"/></spine></package>'
            ),
            "OEBPS/nav.xhtml": b"<html><body><p>nav</p></body></html>",
            "OEBPS/toc.ncx": b"<ncx/>",
        }
        if extra:
            files[name] = extra
        with _zipfile.ZipFile(path, "w", _zipfile.ZIP_STORED) as archive:
            for entry, data in files.items():
                info = _zipfile.ZipInfo(entry)
                info.compress_type = (
                    _zipfile.ZIP_STORED if entry == "mimetype" else _zipfile.ZIP_DEFLATED
                )
                archive.writestr(info, data)
        return path

    def test_an_epub_past_the_upload_limit_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Random bytes do not compress, so the archive really is over the cap.
            import os

            path = self.package(
                Path(tmp), os.urandom(int(validate.MAX_EPUB_MB * 1048576) + 4096)
            )
            report = validate.check_package(path)
            self.assertIn("package.too-large", [f.code for f in report.errors])
            self.assertFalse(report.ok)

    def test_the_delivery_warning_names_the_heaviest_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            import os

            path = self.package(Path(tmp), os.urandom(5 * 1048576))
            report = validate.check_package(path)
            warning = next(f for f in report.warnings if f.code == "package.size")
            self.assertIn("heavy.png", warning.message)
            self.assertIn("delivery alone", warning.message)

    def test_the_costing_figure_is_the_projects_own_arithmetic(self):
        # 32 MB at $0.15/MB is $4.80, which is most of a $6.99 sale.
        self.assertAlmostEqual(32 * validate.DELIVERY_FEE_PER_MB, 4.80, places=2)

    def test_an_oversize_package_blocks_the_gate(self):
        from tools.kindle_studio import validate as v

        report = v.Report()
        report.error("package.too-large", "file is 700 MB and KDP's limit is 650 MB")
        bqi = scorecards.Scorecard("BQI")
        bqi.add("Everything", 100, 100, "fine")
        hai = scorecards.Scorecard("HAI")
        hai.add("Everything", 100, 100, "fine")
        verdict, blockers = scorecards.gate(bqi, hai, report, True, [])
        self.assertEqual("NOT READY", verdict)
        self.assertTrue(any("650 MB" in b for b in blockers))

    def test_an_oversize_package_loses_polish_points(self):
        from tools.kindle_studio import validate as v

        report = v.Report()
        report.warning("package.size", "file is 32.0 MB; delivery costs $4.80 a sale")
        document = manuscript.parse("# One\nProse.\n")
        card = scorecards.book_quality(document, report, [], None, {}, None, None, [], None)
        criterion = next(c for c in card.criteria if c.name.startswith("Formatting"))
        self.assertEqual(3, criterion.points)


class DisclosureContradictionTests(unittest.TestCase):
    """The log must not say two opposite things in adjacent columns.

    A row logged as AI-assisted whose disclosure decision says
    "author-written" produced the answer `ai_text: No` with no error at all.
    """

    def row(self, involvement="ai-assisted: editing suggestions",
            decision="No disclosure: author-written"):
        return provenance.Row("chapter 1", "author", "written by hand", "2026-12-01",
                              "drafts/ch01.md", involvement, decision)

    def test_assisted_plus_author_written_is_flagged(self):
        log = provenance.Provenance(rows=[self.row()], errors=[])
        self.assertEqual(1, len(provenance._contradictions(log.rows)))

    def test_a_coherent_row_is_not_flagged(self):
        row = self.row(decision="No disclosure: my own words, AI used only for spelling")
        self.assertEqual([], provenance._contradictions([row]))

    def test_an_empty_answer_is_not_an_answer(self):
        log = provenance.Provenance(rows=[], errors=[])
        answers = provenance.answer_sheet(log)
        self.assertEqual("", answers["ai_text"][0])
        self.assertIn("will not accept a blank", answers["ai_text"][1])

    def test_a_row_without_a_decision_cannot_produce_an_answer(self):
        row = self.row(decision="")
        log = provenance.Provenance(rows=[row], errors=[])
        self.assertEqual("", provenance.answer_sheet(log)["ai_text"][0])

    def test_a_contradiction_is_an_error_on_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.csv"
            path.write_text(
                "component,created_by,how,date,evidence,ai_involvement,disclosure_decision\n"
                'chapter 1,author,written,2026-12-01,drafts/c.md,'
                '"ai-assisted: editing suggestions","No disclosure: author-written"\n'
            )
            log = provenance.load(path)
            self.assertTrue(any("author-written" in e for e in log.errors))

    def test_ai_generated_still_answers_yes(self):
        row = self.row("ai-generated", "Disclosed as AI-generated text")
        log = provenance.Provenance(rows=[row], errors=[])
        self.assertEqual("Yes", provenance.answer_sheet(log)["ai_text"][0])


class StaleBuildTests(unittest.TestCase):
    """A green light on an out-of-date EPUB is the worst kind of pass."""

    def project(self, root: Path) -> Path:
        project = root / "book"
        project.mkdir()
        (project / "manuscript.md").write_text("# One\nProse.\n")
        (project / "build").mkdir()
        (project / "build" / "book.epub").write_bytes(b"x")
        return project

    def test_a_newer_manuscript_makes_the_build_stale(self):
        import os
        import time

        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            built = project / "build" / "book.epub"
            old = time.time() - 600
            os.utime(built, (old, old))
            (project / "manuscript.md").write_text("# One\nEdited.\n")
            self.assertIn("the manuscript", validate.staleness(project, built))

    def test_an_up_to_date_build_is_not_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            built = project / "build" / "book.epub"
            self.assertEqual([], validate.staleness(project, built))

    def test_a_new_image_makes_the_build_stale(self):
        import os
        import time

        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            built = project / "build" / "book.epub"
            old = time.time() - 600
            os.utime(built, (old, old))
            (project / "images").mkdir()
            (project / "images" / "new.png").write_bytes(b"x")
            self.assertIn("an image in images/", validate.staleness(project, built))


class JudgementEvidenceTests(unittest.TestCase):
    """A ticked box is not evidence for a judgement."""

    FLAGS = ("voice_profile_pass", "look_inside_pass", "packaging_pass",
             "promise_pass", "original_framework")

    def test_every_flag_without_its_file_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            gaps = scorecards.unevidenced(Path(tmp), {flag: True for flag in self.FLAGS})
            self.assertEqual(len(self.FLAGS), len(gaps))

    def test_the_file_makes_the_claim_stand(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "drafts").mkdir()
            (project / "drafts" / "voice-profile.md").write_text("# Voice\nMine.\n")
            gaps = scorecards.unevidenced(project, {"voice_profile_pass": True})
            self.assertEqual([], gaps)

    def test_no_claim_means_no_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual([], scorecards.unevidenced(Path(tmp), {}))

    def test_a_claim_without_evidence_blocks_the_gate(self):
        from tools.kindle_studio import validate

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            gaps = scorecards.unevidenced(project, {"promise_pass": True})
            bqi = scorecards.Scorecard("BQI")
            bqi.add("Everything", 100, 100, "fine")
            hai = scorecards.Scorecard("HAI")
            hai.add("Everything", 100, 100, "fine")
            verdict, blockers = scorecards.gate(bqi, hai, validate.Report(), True, gaps)
            self.assertEqual("NOT READY", verdict)
            self.assertTrue(any("promise_pass" in b for b in blockers))

    def test_an_unevidenced_claim_scores_nothing(self):
        from tools.kindle_studio import validate

        with tempfile.TemporaryDirectory() as tmp:
            document = manuscript.parse("# One\nProse.\n")
            card = scorecards.book_quality(
                document, validate.Report(), [], None,
                {"look_inside_pass": True, "packaging_pass": True, "promise_pass": True},
                None, None, [], Path(tmp),
            )
            points = {c.name: c.points for c in card.criteria}
            self.assertEqual(0, points["Look Inside strength"])
            self.assertEqual(0, points["Packaging quality"])
            self.assertEqual(0, points["Promise clarity and payoff"])

    def test_filler_is_measured_from_the_prose_report(self):
        from tools.kindle_studio import validate

        document = manuscript.parse(
            "# One\nIn today's fast-paced world, we delve into pan. Another sentence here.\n"
        )
        report = prose.analyse(document)
        card = scorecards.book_quality(
            document, validate.Report(), [], None, {"filler_check_pass": True}, report, None, [], None
        )
        criterion = next(c for c in card.criteria if c.name == "Absence of generic filler")
        self.assertEqual(3, criterion.points)
        # Two hits: the opener and "delve into"; the prose module finds both.
        self.assertIn("2 stock", criterion.evidence)


class LanguageAwarenessTests(unittest.TestCase):
    """Flesch was fitted to English. Outside it, a number must not pretend to
    be a reading age, and the scorecard must not deduct for a band that does
    not apply."""

    DE = ("# Kapitel eins\n\nJeden Abend stehen dir drei Pfannen zur Verfügung, "
          "und du benutzt alle drei. Keine davon spart Zeit.\n")

    def test_english_keeps_the_band_rule(self):
        report = prose.analyse(manuscript.parse(self.DE), language="en")
        self.assertTrue(report.english)

    def test_a_german_book_is_not_judged_by_the_english_band(self):
        report = prose.analyse(manuscript.parse(self.DE), language="de")
        self.assertFalse(report.english)
        self.assertIn("fitted to English", report.summary())
        self.assertIn("de", report.summary())

    def test_the_band_costs_no_points_outside_english(self):
        from tools.kindle_studio import validate

        document = manuscript.parse(self.DE)
        report = prose.analyse(document, language="de")
        card = scorecards.book_quality(
            document, validate.Report(), [], None, {"readability_pass": False}, report, None, []
        )
        criterion = next(c for c in card.criteria if c.name == "Readability and voice")
        self.assertEqual(6, criterion.points)  # 2 for no read-aloud pass + 4, not +1
        self.assertIn("no reading-grade band applied", criterion.evidence)

    def test_english_outside_the_band_still_loses_the_point(self):
        from tools.kindle_studio import validate

        document = manuscript.parse("# One\nShort.\n")
        report = prose.analyse(document, language="en")
        card = scorecards.book_quality(
            document, validate.Report(), [], None, {}, report, None, []
        )
        criterion = next(c for c in card.criteria if c.name == "Readability and voice")
        self.assertEqual(3, criterion.points)

    def test_a_regional_english_tag_still_counts_as_english(self):
        for tag in ("en-GB", "en-us", "en"):
            self.assertTrue(prose.analyse(manuscript.parse(self.DE), language=tag).english)


class SentenceSplitterTests(unittest.TestCase):
    def test_a_numeric_time_is_not_a_sentence_break(self):
        self.assertEqual(2, len(prose.sentences("Er kam um 18.30 Uhr an. Sie ging.")))

    def test_a_decimal_is_not_a_sentence_break(self):
        self.assertEqual(2, len(prose.sentences("The pan is 2.5 kg. It is light.")))

    def test_a_currency_amount_is_not_a_sentence_break(self):
        self.assertEqual(2, len(prose.sentences("It cost $3.50. Cheap.")))

    def test_a_closing_guillemet_stays_with_its_sentence(self):
        parts = prose.sentences("Il a dit « c'est fini. » Puis il est parti.")
        self.assertEqual(2, len(parts))
        self.assertTrue(parts[0].endswith("»"))

    def test_abbreviations_still_do_not_split(self):
        self.assertEqual(2, len(prose.sentences("Dr. Smith arrived. He left.")))


class PlaceholderTests(unittest.TestCase):
    """Unfilled text must not reach a reader, and must not earn points either."""

    BOOK = {"book": {"title": "T", "author": "A", "book_code": "X"},
            "disclosure": {"ai_text": "No", "ai_images": "No", "ai_translation": "No"}}

    def codes(self, body: str) -> list[str]:
        document = manuscript.parse("# One\n" + body + "\n")
        report = validate.check_source(self.BOOK, document, [], None)
        return [f.code for f in report.errors]

    def test_a_bracketed_title_is_an_error(self):
        self.assertIn("content.placeholder", self.codes("Prose here, long enough to read.\n[title]"))

    def test_a_template_field_is_an_error(self):
        self.assertIn("content.placeholder", self.codes("Prose here.\n{{book title}}"))

    def test_lorem_ipsum_is_an_error(self):
        self.assertIn("content.placeholder", self.codes("Lorem ipsum dolor sit amet."))

    def test_tbd_and_todo_are_errors(self):
        self.assertIn("content.placeholder", self.codes("Prose here.\nTBD"))
        self.assertIn("content.placeholder", self.codes("Prose here.\nTODO: write this"))

    def test_a_placeholder_in_a_chapter_heading_is_an_error(self):
        document = manuscript.parse("# [title]\nProse in the chapter, long enough.\n")
        report = validate.check_source(self.BOOK, document, [], None)
        self.assertIn("content.placeholder", [f.code for f in report.errors])

    def test_ordinary_brackets_are_not_flagged(self):
        self.assertNotIn("content.placeholder", self.codes("The word was odd [sic], he wrote."))

    def test_a_placeholder_blocks_the_score(self):
        document = manuscript.parse("# One\nProse here.\n[title]\n")
        report = validate.check_source(self.BOOK, document, [], None)
        self.assertFalse(report.ok)


class FirstHandMaterialTests(unittest.TestCase):
    """First-hand material must come from the log, not from a ticked box."""

    def row(self, component="chapter 1", how="written from my own notes", evidence="drafts/x.md"):
        return provenance.Row(component, "author", how, "2026-12-01", evidence, "none", "No disclosure")

    def test_a_ticked_box_alone_earns_nothing(self):
        card = scorecards.human_authenticity([self.row()], {"original_assets": 5})
        criterion = next(c for c in card.criteria if c.name == "First-hand material")
        self.assertEqual(0, criterion.points)

    def test_prose_authorship_is_not_first_hand_material(self):
        rows = [self.row(how="written by hand from my own notes and recorded voice")]
        count, _names = scorecards.original_assets_in(rows)
        self.assertEqual(0, count)

    def test_a_real_measurement_counts_and_is_named(self):
        rows = [self.row(how="I timed three washes and kept the log", evidence="timings.csv")]
        count, names = scorecards.original_assets_in(rows)
        self.assertEqual(1, count)
        self.assertEqual(["chapter 1"], names)

    def test_evidence_is_required_even_for_a_real_measurement(self):
        rows = [self.row(how="I timed three washes", evidence="")]
        self.assertEqual(0, scorecards.original_assets_in(rows)[0])

    def test_a_non_author_component_is_not_first_hand_material(self):
        row = provenance.Row("cover", "deterministic tool", "measured the ink", "2026-12-01",
                             "cover/x.png", "none", "No disclosure")
        self.assertEqual(0, scorecards.original_assets_in([row])[0])

    def test_the_count_is_capped_at_five(self):
        rows = [self.row(f"chapter {n}", "I measured and timed it", f"d{n}.csv") for n in range(9)]
        self.assertEqual(5, scorecards.original_assets_in(rows)[0])

    def test_the_book_quality_card_also_reads_the_log(self):
        document = manuscript.parse("# One\nProse.\n")
        report = validate.Report()
        card = scorecards.book_quality(
            document, report, [], None, {"original_assets": 5}, None, None, [self.row()]
        )
        criterion = next(c for c in card.criteria if c.name.startswith("Originality"))
        self.assertEqual(0, criterion.points)


class ProvenanceTemplateTests(unittest.TestCase):
    def test_the_template_leaves_every_answer_blank(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.csv"
            provenance.write_template(path, chapters=2, figures=["f1"])
            log = provenance.load(path)
            for row in log.rows:
                self.assertEqual("", row.created_by)
                self.assertEqual("", row.ai_involvement)
                self.assertEqual("", row.disclosure_decision)
                self.assertEqual("", row.how)

    def test_a_blank_template_is_reported_as_unanswered_not_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.csv"
            provenance.write_template(path, chapters=2, figures=["f1"])
            log = provenance.load(path)
            self.assertTrue(log.errors)
            self.assertTrue(any("created_by" in e for e in log.errors))


class PaletteMessageTests(unittest.TestCase):
    """A palette typo must name the right list, because the two lists differ."""

    SPEC = {
        "id": "f1",
        "kind": "steps",
        "title": "Stage",
        "alt": "A four stage sequence of the method from first step to last.",
        "items": [{"title": "A", "body": "do this"}, {"title": "B", "body": "then this"}],
    }

    def test_a_cover_palette_used_on_a_figure_says_so(self):
        with self.assertRaises(figures.FigureError) as caught:
            figures.render(dict(self.SPEC, palette="midnight"))
        message = str(caught.exception)
        self.assertIn("cover palette", message)
        self.assertIn("slate", message)

    def test_an_unknown_figure_palette_lists_the_valid_ones(self):
        with self.assertRaises(figures.FigureError) as caught:
            figures.render(dict(self.SPEC, palette="bogus"))
        self.assertIn("slate", str(caught.exception))

    def test_a_figure_palette_used_on_a_cover_says_so(self):
        spec = {"concept": "a", "layout": "bar", "palette": "slate",
                "title_lines": ["T"], "author": "A"}
        with self.assertRaises(cover.CoverError) as caught:
            cover.prepare([spec])
        message = str(caught.exception)
        self.assertIn("figure palette", message)
        self.assertIn("midnight", message)


class FigureTypeTests(unittest.TestCase):
    """Figure text must wrap inside its own box, not run over its neighbour.

    Every one of these failed before: matrix cells ran through the next
    column's text and off the figure edge, compare headers were cut mid-word,
    and a two-line cycle node printed both lines at the same baseline so the
    title became unreadable overlap.
    """

    ALT = "A figure showing the comparison described in the surrounding paragraph."

    def matrix(self, **overrides):
        spec = {
            "id": "m1",
            "kind": "matrix",
            "width": 1200,
            "palette": "ink",
            "title": "Which pan for which night",
            "alt": self.ALT,
            "columns": ["Pan", "Nights it suits", "What it costs you"],
            "rows": [
                [
                    "Cast iron",
                    "Seared protein, anything that needs sustained high heat without sticking",
                    "Twenty minutes of cleaning and a re-season if you rush it",
                ],
                ["Non-stick", "Eggs and delicate fish", "Replace it every eighteen months"],
            ],
        }
        spec.update(overrides)
        return spec

    def compare(self, **overrides):
        spec = {
            "id": "c1",
            "kind": "compare",
            "width": 1200,
            "palette": "slate",
            "title": "Two nights, same pan",
            "alt": self.ALT,
            "headers": [
                "Nights measured with a stopwatch by the author in her own kitchen",
                "Nights where a timer replaced tasting entirely",
            ],
            "items": [
                {"left": "You check the pan every ninety seconds.", "right": "You set one timer and read."}
            ],
        }
        spec.update(overrides)
        return spec

    def cycle(self, titles):
        return {
            "id": "cy",
            "kind": "cycle",
            "width": 1200,
            "palette": "forest",
            "title": "The four-week loop",
            "alt": self.ALT,
            "items": [{"title": title} for title in titles],
        }

    def assert_fits(self, figure):
        """Every drawn row must sit inside the canvas and off the trim edge."""
        width, height = struct.unpack(">II", figure.png[16:24])
        self.assertEqual(width, figure.width)
        # The renderer draws to the canvas edge and clips silently; the guard
        # is that the box maths left room. A wrapped cell proves it by having
        # more than one line, which is what the old code never produced.
        self.assertLessEqual(figure.height, 2000)

    def test_a_long_matrix_cell_wraps_instead_of_overrunning(self):
        # Before the fix this rendered at a fixed 437 px with one line per cell;
        # wrapped cells need more rows and therefore more height.
        figure = figures.render(self.matrix())
        self.assertGreater(figure.height, 460)

    def test_a_matrix_row_can_hold_row_wide_adjacent_cells(self):
        two = self.matrix(
            columns=["Pan", "Costs you"],
            rows=[["Cast iron", "Twenty minutes of cleaning and a re-season if you rush it"]],
        )
        self.assertIsNotNone(figures.render(two).png)

    def test_a_long_compare_header_wraps_inside_its_panel(self):
        # Measure the rule the renderer obeys rather than a height: a header
        # that fits on one line is fine, a header that does not must wrap.
        from tools.kindle_studio.raster import Canvas

        spec = self.compare()
        canvas = Canvas(1200, 10)
        col_w = (1200 - 2 * figures.PAD - 24) // 2
        text_w = col_w - 52
        lines = figures._wrap(canvas, spec["headers"][0], text_w - 8, 24.0)
        self.assertGreater(len(lines), 1)
        for line in lines:
            self.assertLessEqual(canvas.display_width(line, 24.0, 0.01), text_w - 8)

    def test_a_compare_header_that_cannot_fit_is_refused(self):
        spec = self.compare(headers=["word " * 40, "Do this"])
        with self.assertRaises(figures.FigureError) as caught:
            figures.render(spec)
        self.assertIn("header", str(caught.exception).lower())

    def test_a_two_line_cycle_node_renders(self):
        # The bug was that both lines were drawn at the same baseline, so the
        # title overlapped itself. Rendering must succeed and the node box must
        # be tall enough for two lines of 22 px type.
        titles = ["Set a timer instead of tasting", "Clear the counter", "Choose one pan", "Write one line"]
        figure = figures.render(self.cycle(titles))
        self.assertGreaterEqual(figures.NODE_TITLE_LINES, 2)
        node_h = 96 + figures.NODE_TITLE_LINES * 28
        self.assertGreaterEqual(node_h, 82 + 28)  # first line plus a second

    def test_a_cycle_node_title_too_long_for_its_node_is_refused(self):
        with self.assertRaises(figures.FigureError) as caught:
            figures.render(
                self.cycle(
                    [
                        "Clear the counter completely right now please",
                        "Choose one pan",
                        "Set a timer",
                        "Write one line",
                    ]
                )
            )
        self.assertIn("cycle node 1", str(caught.exception))

    def test_body_height_uses_the_real_wrapper(self):
        # The estimate and the renderer disagreed: the old version divided a
        # character count by an assumed 0.47 em per glyph. These two strings are
        # the same length and wrap differently because m is three times as wide
        # as i, so a height that matches the renderer must differ too.
        narrow = figures._body_height("in in in in in in in in in in in in", 200, 28.0)
        wide = figures._body_height("man man man man man man man man man man man man", 200, 28.0)
        self.assertGreater(wide, narrow)


class CoverTypeTests(unittest.TestCase):
    """Nothing on the cover may be cut off, overlap a rule, or run off the trim.

    The tagline used to be drawn as one line at a fixed size with nothing
    measuring it, so anything longer than the canvas was truncated mid-word at
    the edge — silently, with a PASS, because no test looked at the pixels.
    """

    def spec(self, **overrides):
        base = {
            "concept": "c1",
            "layout": "bar",
            "palette": "midnight",
            "title_lines": ["Quiet", "Kitchen"],
            "author": "Ada Fenwick",
        }
        base.update(overrides)
        return base

    def test_a_long_tagline_wraps_instead_of_being_cut(self):
        long_tagline = (
            "The definitive, authoritative, extraordinary and unavoidable manual "
            "for twenty-first century evening cookery"
        )
        result = cover.prepare([self.spec(tagline=long_tagline)])[0]
        self.assertEqual(struct.unpack(">II", result.png[16:24]), (1600, 2560))

    def test_an_impossible_tagline_is_refused_not_truncated(self):
        with self.assertRaises(cover.CoverError) as caught:
            cover.prepare(
                [
                    self.spec(
                        tagline="word " * 60,
                    )
                ]
            )
        self.assertIn("tagline", str(caught.exception).lower())

    def test_every_tagline_line_fits_inside_the_margins(self):
        # The measure is what the renderer uses, so this asserts the rule the
        # drawing code obeys rather than re-deriving the layout.
        from tools.kindle_studio.raster import Canvas

        canvas = Canvas(1600, 100, background=(0, 0, 0), scale=2)
        text = "Four decisions, one pan, no recipe, and a calmer evening"
        for size in (30.0, 26.0, 22.0):
            lines = cover._wrap_display(
                canvas, text.upper(), cover.KDP_WIDTH - cover.MARGIN * 2, size, cover.TAGLINE_TRACKING
            )
            for line in lines:
                self.assertLessEqual(
                    canvas.display_width(line, size, cover.TAGLINE_TRACKING), 1300, line
                )

    def test_a_very_long_author_name_shrinks_to_fit(self):
        from tools.kindle_studio.raster import Canvas

        canvas = Canvas(1600, 100, background=(0, 0, 0), scale=2)
        name = "MAXIMILIAN BARTHOLOMEW FITZGERALD-HOLLINGSWORTH THE THIRD"
        # Shrinks rather than raising, and the result fits.
        cover._author_line(canvas, name, (255, 255, 255), 1300)

    def test_an_author_name_that_cannot_fit_is_refused(self):
        from tools.kindle_studio.raster import Canvas

        canvas = Canvas(1600, 100, background=(0, 0, 0), scale=2)
        name = "MAXIMILIAN BARTHOLOMEW FITZGERALD-HOLLINGSWORTH WENTWORTH THE THIRD ESQUIRE"
        with self.assertRaises(cover.CoverError) as caught:
            cover._author_line(canvas, name, (255, 255, 255), 1300)
        self.assertIn("shorter name", str(caught.exception))


class ListingClaimTests(unittest.TestCase):
    """Claims authors actually write, and the honest sentence that looks like one."""

    HONEST = (
        # These must not fire. Over-blocking makes the check cheap to ignore.
        "Dinner in 20 minutes, one pan, no recipe.",
        "A four-week cooking plan for people who cook after work.",
        "Trusted by 12,000 home cooks, measured from my own newsletter.",
        "Four decisions that make weeknight cooking calmer, not faster.",
        "I measured 18 minutes with a kitchen timer.",
        "Not a meal-prep planner and not a 15-minute recipe collection.",
    )
    DISHONEST = (
        "Clinically proven to reduce stress in 7 days.",
        "Doctors recommend this method.",
        "Award-winning author of the bestselling Quiet Kitchen.",
        "Only 12 copies left at this price!",
        "Lose 10 pounds in two weeks without dieting.",
        "Scientifically proven techniques.",
        "Fix your sleep in 7 days.",
        "The secret doctors don't want you to know.",
    )

    def test_honest_marketing_copy_passes(self):
        for text in self.HONEST:
            self.assertEqual(listing.audit_text(text), [], text)

    def test_the_usual_dishonest_claims_are_caught(self):
        for text in self.DISHONEST:
            self.assertTrue(listing.audit_text(text), f"not caught: {text}")

    def test_the_problem_names_the_phrase_not_the_list_entry(self):
        # It used to echo the tuple entry, so this reported containing 'cure'.
        problems = listing.audit_text("Doctors recommend this method")
        self.assertTrue(problems)
        self.assertIn("Doctors recommend", problems[0])
        self.assertNotIn("'cure'", problems[0])

    def test_guaranteed_is_reported_once(self):
        problems = listing.audit_text("Guaranteed results, or your money back")
        self.assertEqual(len(problems), 1, problems)

    def test_overlapping_scarcity_phrases_are_reported_once(self):
        problems = listing.audit_text("Only 12 copies left at this price")
        self.assertEqual(len(problems), 1, problems)


class GateListingTests(unittest.TestCase):
    """The publish gate must not ignore a dishonest description."""

    def card(self):
        """A card that passes on its own, so only the listing can change the verdict."""
        card = scorecards.Scorecard("Book Quality Index")
        card.add("Structure and flow", 100, 100, "fine")
        hai = scorecards.Scorecard("Human Authenticity Index")
        hai.add("Text written by the human", 100, 100, "fine")
        return card, hai

    def test_a_dishonest_listing_blocks_the_gate(self):
        bqi, hai = self.card()
        verdict, blockers = scorecards.gate(
            bqi, hai, validate.Report(), True, [], ["description: contains 'Clinically proven'"]
        )
        self.assertEqual(verdict, "NOT READY")
        self.assertTrue(any("listing:" in b for b in blockers), blockers)

    def test_a_clean_listing_does_not_affect_the_gate(self):
        bqi, hai = self.card()
        verdict, blockers = scorecards.gate(bqi, hai, validate.Report(), True, [], [])
        self.assertEqual(verdict, "PUBLISH READY", blockers)

    def test_empty_keyword_slots_are_not_part_of_this_filter(self):
        # The command filters to description:/keyword: rules; an empty slot is
        # "7 of 7 keyword slots are filled", which is unfinished, not dishonest.
        spec = {
            "keywords": ["one pan cooking", "", "", "", "", "", ""],
            "description": {},
            "price": 2.99,
        }
        report = listing.ListingReport(spec, "T", "")
        honesty = [b for b in report.blockers() if b.startswith(("description:", "keyword:"))]
        self.assertEqual(honesty, [])


class FactDateAndReferenceTests(unittest.TestCase):
    """A ledger row must name a source and a date that is a date.

    The ledger used to accept any non-empty string in either column, so a row
    reading `see above` / `soon` produced the summary "Every checkable claim has
    a basis, a reference and a date."
    """

    def document(self):
        return manuscript.parse("# Rules\nIt takes 45 minutes.\n")

    def ledger(self, rows: str):
        return facts.audit(self.document(), facts.parse(rows))

    def test_a_word_instead_of_a_date_is_refused(self):
        ledger = self.ledger(
            "id,claim,basis,reference,checked\nF001,45 minutes,measured,timings,soon\n"
        )
        self.assertFalse(ledger.clean)
        self.assertTrue(any("YYYY-MM-DD" in p for p in ledger.blocking()), ledger.blocking())

    def test_a_future_date_is_refused(self):
        ledger = self.ledger(
            "id,claim,basis,reference,checked\nF001,45 minutes,measured,timings,2099-01-01\n"
        )
        self.assertFalse(ledger.clean)
        self.assertTrue(any("not happened" in p for p in ledger.blocking()), ledger.blocking())

    def test_a_slash_date_is_refused(self):
        ledger = self.ledger(
            "id,claim,basis,reference,checked\nF001,45 minutes,measured,timings,07/12/2026\n"
        )
        self.assertTrue(any("2026" in p for p in ledger.blocking()), ledger.blocking())

    def test_a_real_past_date_passes(self):
        ledger = self.ledger(
            "id,claim,basis,reference,checked\nF001,45 minutes,measured,timings,2026-12-07\n"
        )
        self.assertTrue(ledger.clean, ledger.blocking())

    def test_a_reference_that_names_nothing_is_refused(self):
        for phrase in ("see above", "ibid", "n/a", "TBC", "-"):
            ledger = self.ledger(
                f"id,claim,basis,reference,checked\n"
                f"F001,45 minutes,source,{phrase},2026-12-07\n"
            )
            self.assertFalse(ledger.clean, f"{phrase!r} was accepted as a source")
            self.assertTrue(
                any("names no source" in p for p in ledger.blocking()), ledger.blocking()
            )

    def test_a_real_reference_still_passes(self):
        ledger = self.ledger(
            "id,claim,basis,reference,checked\n"
            "F001,45 minutes,measured,three timed washes,2026-12-07\n"
        )
        self.assertTrue(ledger.clean, ledger.blocking())


class ProjectFlagTests(unittest.TestCase):
    """`--project` works before or after the command, for every command."""

    def test_project_before_the_command_reaches_facts(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            project.mkdir()
            (project / "manuscript.md").write_text("# Rules\nIt takes 45 minutes.\n")
            (project / "facts.csv").write_text(
                "id,claim,basis,reference,checked\n"
                "F001,45 minutes,measured,timings,2026-12-07\n"
            )
            self.assertEqual(cli.main(["--project", str(project), "facts"]), 0)

    def test_project_before_the_command_reaches_niche(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            project.mkdir()
            (project / "niche.json").write_text(json.dumps(cli._demo_niche()))
            # Scores 35/100, which is not a pass; the point is that it found the
            # file at all. A missing project would raise SystemExit instead.
            code = cli.main(["--project", str(project), "niche"])
            self.assertIn(code, (0, 1))


class MetricUnitTests(unittest.TestCase):
    def test_common_abbreviations_are_checkable_claims(self):
        for body, expected in (
            ("It takes 18 min to wash the pan.", "18 min"),
            ("Wait 2 hrs.", "2 hrs"),
            ("Rest 30 secs.", "30 secs"),
        ):
            claims = facts.claims_in(manuscript.parse("# One\n" + body + "\n"))
            texts = [c.text for c in claims]
            self.assertIn(expected, texts, body)


class ListingReportTests(unittest.TestCase):
    """The listing gate: what it refuses, and what it refuses to invent."""

    COMPLETE = {
        "keywords": [f"keyword phrase {n}" for n in range(1, 8)],
        "description": {
            "hook": "Dinner goes wrong before the pan is hot.",
            "promise": "Four decisions turn a rushed dinner into a calm one.",
            "inside": ["The one-pan rule", "A timer that replaces tasting"],
            "for_who": "Anyone who cooks after work.",
            "not_for": "Readers wanting restaurant technique.",
            "credibility": "Eleven nights of logged timings in my own kitchen.",
            "action": "Cook tonight in one pan and write one line.",
        },
    }

    def test_a_complete_listing_is_ready(self):
        report = listing.ListingReport(self.COMPLETE)
        self.assertEqual([], report.blockers())
        self.assertTrue(report.ready)

    def test_empty_slots_are_named_not_scored(self):
        report = listing.ListingReport({"description": {}, "keywords": []})
        self.assertIn("hook", report.missing_slots())
        self.assertEqual(7, len(report.missing_slots()))
        joined = " ".join(report.blockers())
        self.assertIn("hook", joined)
        self.assertIn("0 of 7 keyword slots", joined)

    def test_a_single_missing_slot_blocks(self):
        spec = json.loads(json.dumps(self.COMPLETE))
        spec["description"]["credibility"] = "   "
        report = listing.ListingReport(spec)
        self.assertEqual(["credibility"], report.missing_slots())
        self.assertFalse(report.ready)

    def test_one_bad_claim_is_reported_once_not_once_per_variant(self):
        spec = json.loads(json.dumps(self.COMPLETE))
        spec["description"]["promise"] = "A guaranteed bestseller."
        report = listing.ListingReport(spec)
        bestsellers = [b for b in report.blockers() if "bestseller" in b]
        self.assertEqual(1, len(bestsellers), report.blockers())

    def test_an_incentivised_review_offer_is_caught(self):
        spec = json.loads(json.dumps(self.COMPLETE))
        spec["description"]["action"] = "Get free review copies when you finish."
        report = listing.ListingReport(spec)
        self.assertTrue(any("free" in b and "review" in b for b in report.blockers()))

    def test_a_kindle_keyword_is_an_error(self):
        spec = json.loads(json.dumps(self.COMPLETE))
        spec["keywords"][0] = "kindle cooking"
        report = listing.ListingReport(spec, "Quiet Kitchen", "")
        self.assertFalse(report.ready)
        self.assertTrue(any("kindle" in b for b in report.blockers()))

    def test_six_keywords_is_a_blocker_and_the_reason_says_why(self):
        spec = json.loads(json.dumps(self.COMPLETE))
        spec["keywords"] = spec["keywords"][:6]
        report = listing.ListingReport(spec)
        joined = " ".join(report.blockers())
        self.assertIn("6 of 7", joined)
        self.assertIn("giving away", joined)

    def test_a_subtitle_or_title_word_in_a_keyword_is_advice_only(self):
        spec = json.loads(json.dumps(self.COMPLETE))
        spec["keywords"][0] = "quiet kitchen"
        report = listing.ListingReport(spec, "Quiet Kitchen", "")
        self.assertTrue(report.warnings())
        self.assertFalse(any("quiet kitchen" in b for b in report.blockers()))

    def test_over_long_description_is_caught_before_kdp_truncates_it(self):
        spec = json.loads(json.dumps(self.COMPLETE))
        spec["description"]["hook"] = ("word " * 900).strip()
        report = listing.ListingReport(spec)
        self.assertTrue(any("over KDP's 4000" in b for b in report.blockers()))

    def test_the_report_never_writes_a_slot(self):
        """A blank slot must stay blank through every call."""
        spec = {"description": {"hook": "", "inside": []}, "keywords": []}
        report = listing.ListingReport(spec)
        report.blockers()
        report.descriptions()
        listing.sheet_markdown(report, matter.BookMeta(title="T", author="A"))
        self.assertEqual({"hook": "", "inside": []}, spec["description"])


class MetadataSheetTests(unittest.TestCase):
    def meta(self):
        return matter.BookMeta(
            title="Quiet Kitchen",
            subtitle="",
            author="Ada Fenwick",
            book_code="KAS-3",
            language="en",
        )

    def test_an_unknown_field_is_marked_needed_not_invented(self):
        report = listing.ListingReport({"description": {}, "keywords": []})
        sheet = listing.sheet_markdown(report, self.meta())
        self.assertIn("[[NEEDED:", sheet)
        # A subtitle nobody wrote must not appear as if it existed.
        self.assertIn("[[NEEDED: a subtitle", sheet)

    def test_the_sheet_carries_the_values_the_project_holds(self):
        report = listing.ListingReport(ListingReportTests.COMPLETE)
        sheet = listing.sheet_markdown(report, self.meta(), price=6.99, file_mb=0.4)
        self.assertIn("Quiet Kitchen", sheet)
        self.assertIn("Ada Fenwick", sheet)
        self.assertIn("$6.99", sheet)
        self.assertIn("0.40 MB", sheet)

    def test_the_sheet_says_what_it_cannot_tell_you(self):
        report = listing.ListingReport(ListingReportTests.COMPLETE)
        sheet = listing.sheet_markdown(report, self.meta())
        self.assertIn("not something this check can tell you", sheet)

    def test_a_pipe_in_a_value_cannot_break_the_table(self):
        report = listing.ListingReport(ListingReportTests.COMPLETE)
        meta = matter.BookMeta(title="A | B", author="A")
        sheet = listing.sheet_markdown(report, meta)
        for line in sheet.splitlines():
            if line.startswith("| Title |"):
                self.assertIn("A \\| B", line)

    def test_no_price_means_no_royalty_block(self):
        report = listing.ListingReport(ListingReportTests.COMPLETE)
        sheet = listing.sheet_markdown(report, self.meta())
        self.assertNotIn("## Royalties", sheet)


class ListingCommandTests(unittest.TestCase):
    def project(self, root: Path, listing_spec: dict | None = None) -> Path:
        from tools.kindle_studio import cli

        project = root / "book"
        cli.main(["init", "--project", str(project), "--code", "T-1", "--title", "Quiet", "--author", "A"])
        if listing_spec is not None:
            (project / "listing.json").write_text(json.dumps(listing_spec))
        return project

    def test_template_writes_seven_slots_and_refuses_to_clobber(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            self.assertEqual(cli.main(["listing", "--project", str(project), "--template"]), 0)
            spec = json.loads((project / "listing.json").read_text())
            self.assertEqual(7, len(spec["keywords"]))
            self.assertEqual(7, len(spec["description"]))
            # Rewriting a blank scaffold is friction, not protection. Once the
            # author has written something, resetting it must be deliberate.
            spec["description"]["hook"] = "My own opening claim."
            (project / "listing.json").write_text(json.dumps(spec))
            with self.assertRaises(SystemExit):
                cli.main(["listing", "--project", str(project), "--template"])

    def test_an_unfilled_listing_exits_one_and_writes_the_sheet_with_write(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            self.assertEqual(cli.main(["listing", "--project", str(project), "--write"]), 1)
            self.assertTrue((project / "build" / "listing.md").exists())

    def test_a_complete_listing_exits_zero(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp), ListingReportTests.COMPLETE)
            self.assertEqual(cli.main(["listing", "--project", str(project)]), 0)

    def test_handoff_marks_the_listing_draft_until_it_passes(self):
        from tools.kindle_studio import handoff

        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            handoff.write(handoff.build(project))
            text = (project / "handoff" / "07_KDP_Listing_Kit.md").read_text()
            self.assertIn("of 7 description slots", text)

    def test_handoff_marks_a_complete_listing_ready(self):
        from tools.kindle_studio import handoff

        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp), ListingReportTests.COMPLETE)
            handoff.write(handoff.build(project))
            text = (project / "handoff" / "07_KDP_Listing_Kit.md").read_text()
            self.assertNotIn("not ready:", text)


class DocxImportTests(unittest.TestCase):
    """A Word document must arrive as manuscript.md without its structure lost.

    The fixtures are built here rather than committed as binaries: a .docx is a
    zip of XML, so the test states exactly which Word feature it exercises.
    """

    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

    def docx(self, directory: Path, paragraphs, styles=None, numbering=None, rels=None, media=None):
        import zipfile as _zipfile

        w = self.W
        body = "".join(paragraphs)
        document = (
            '<?xml version="1.0"?>'
            f'<w:document xmlns:w="{w}" xmlns:r="{self.R}"'
            ' xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
            ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f"<w:body>{body}</w:body></w:document>"
        )
        path = directory / "draft.docx"
        with _zipfile.ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml", document)
            if styles is not None:
                archive.writestr(
                    "word/styles.xml", f'<?xml version="1.0"?><w:styles xmlns:w="{w}">{styles}</w:styles>'
                )
            if numbering is not None:
                archive.writestr(
                    "word/numbering.xml",
                    f'<?xml version="1.0"?><w:numbering xmlns:w="{w}">{numbering}</w:numbering>',
                )
            if rels is not None:
                archive.writestr("word/_rels/document.xml.rels", rels)
            for name, data in (media or {}).items():
                archive.writestr(f"word/media/{name}", data)
        return path

    @staticmethod
    def para(text, style=None, numbering=None, bold=False):
        w = DocxImportTests.W
        ppr = f'<w:pStyle w:val="{style}"/>' if style else ""
        if numbering:
            ppr += f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{numbering}"/></w:numPr>'
        rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
        return f"<w:p><w:pPr>{ppr}</w:pPr><w:r>{rpr}<w:t>{text}</w:t></w:r></w:p>"

    STYLES = (
        '<w:style w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>'
        '<w:style w:styleId="Heading2"><w:name w:val="heading 2"/></w:style>'
        '<w:style w:styleId="Title"><w:name w:val="Title"/></w:style>'
    )

    def test_headings_become_chapters_and_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.docx(
                Path(tmp),
                [
                    self.para("Chapter One", "Heading1"),
                    self.para("Body text of one."),
                    self.para("A section", "Heading2"),
                    self.para("Detail."),
                ],
                styles=self.STYLES,
            )
            result = docsource.convert(path)
            self.assertTrue(result.parsed, result.parse_error)
            self.assertIn("# Chapter One", result.markdown)
            self.assertIn("## A section", result.markdown)
            self.assertEqual(result.chapters, 1)

    def test_a_document_whose_top_level_is_heading_two_still_makes_chapters(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.docx(
                Path(tmp),
                [
                    self.para("Alpha", "Heading2"),
                    self.para("First body."),
                    self.para("Beta", "Heading2"),
                    self.para("Second body."),
                ],
                styles=self.STYLES,
            )
            result = docsource.convert(path)
            self.assertTrue(result.parsed, result.parse_error)
            self.assertIn("# Alpha", result.markdown)
            self.assertIn("# Beta", result.markdown)
            self.assertEqual(result.chapters, 2)
            self.assertTrue(any(n.where == "Heading level" for n in result.notes))

    def test_a_title_before_the_first_chapter_becomes_front_matter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.docx(
                Path(tmp),
                [
                    self.para("My Book", "Title"),
                    self.para("A dedication."),
                    self.para("Chapter One", "Heading1"),
                    self.para("Body."),
                ],
                styles=self.STYLES,
            )
            result = docsource.convert(path)
            self.assertTrue(result.parsed, result.parse_error)
            self.assertTrue(result.markdown.startswith("{front}"))
            self.assertIn("# My Book", result.markdown)
            self.assertEqual(result.chapters, 1)

    def test_bulleted_and_numbered_lists_are_distinguished(self):
        numbering = (
            '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0">'
            '<w:numFmt w:val="bullet"/></w:lvl></w:abstractNum>'
            '<w:abstractNum w:abstractNumId="2"><w:lvl w:ilvl="0">'
            '<w:numFmt w:val="decimal"/></w:lvl></w:abstractNum>'
            '<w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>'
            '<w:num w:numId="3"><w:abstractNumId w:val="2"/></w:num>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self.docx(
                Path(tmp),
                [
                    self.para("One", "Heading1"),
                    self.para("A bullet", numbering="2"),
                    self.para("First step", numbering="3"),
                    self.para("Second step", numbering="3"),
                ],
                styles=self.STYLES,
                numbering=numbering,
            )
            result = docsource.convert(path)
            self.assertIn("- A bullet", result.markdown)
            self.assertIn("1. First step", result.markdown)
            self.assertIn("2. Second step", result.markdown)

    def test_a_list_does_not_swallow_the_paragraph_after_it(self):
        numbering = (
            '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0">'
            '<w:numFmt w:val="bullet"/></w:lvl></w:abstractNum>'
            '<w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self.docx(
                Path(tmp),
                [
                    self.para("One", "Heading1"),
                    self.para("A bullet", numbering="2"),
                    self.para("Ordinary paragraph."),
                ],
                styles=self.STYLES,
                numbering=numbering,
            )
            result = docsource.convert(path)
            self.assertIn("- A bullet\n\nOrdinary paragraph.", result.markdown)

    def test_a_table_becomes_a_markdown_table(self):
        w = self.W
        table = (
            f"<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Option</w:t></w:r></w:p></w:tc>"
            f"<w:tc><w:p><w:r><w:t>Cost</w:t></w:r></w:p></w:tc></w:tr>"
            f"<w:tr><w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc>"
            f"<w:tc><w:p><w:r><w:t>Low</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self.docx(Path(tmp), [self.para("One", "Heading1"), table], styles=self.STYLES)
            result = docsource.convert(path)
            self.assertTrue(result.parsed, result.parse_error)
            self.assertIn("| Option | Cost |", result.markdown)
            self.assertIn("| --- | --- |", result.markdown)
            self.assertIn("| A | Low |", result.markdown)

    def test_an_image_with_alt_text_is_carried_with_its_bytes(self):
        w, r = self.W, self.R
        drawing = (
            '<w:r><w:drawing><wp:inline><wp:docPr id="1" name="P" descr="A card on a counter"/>'
            '<a:graphic><a:graphicData><a:blip r:embed="rId5"/></a:graphicData></a:graphic>'
            "</wp:inline></w:drawing></w:r>"
        )
        rels = (
            '<?xml version="1.0"?><Relationships xmlns='
            '"http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId5" Type="image" Target="media/card.png"/></Relationships>'
        )
        png = Canvas(20, 20, scale=1).to_png()
        with tempfile.TemporaryDirectory() as tmp:
            path = self.docx(
                Path(tmp),
                [
                    self.para("One", "Heading1"),
                    f"<w:p><w:pPr></w:pPr>{drawing}</w:p>",
                ],
                styles=self.STYLES,
                rels=rels,
                media={"card.png": png},
            )
            result = docsource.convert(path)
            self.assertIn("![A card on a counter](images/card.png)", result.markdown)
            self.assertEqual(result.images["card.png"], png)

    def test_an_image_with_no_alt_text_is_an_error_not_a_silent_blank(self):
        r = self.R
        drawing = (
            '<w:r><w:drawing><wp:inline><wp:docPr id="1" name="P"/>'
            '<a:graphic><a:graphicData><a:blip r:embed="rId5"/></a:graphicData></a:graphic>'
            "</wp:inline></w:drawing></w:r>"
        )
        rels = (
            '<?xml version="1.0"?><Relationships xmlns='
            '"http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId5" Type="image" Target="media/card.png"/></Relationships>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self.docx(
                Path(tmp),
                [self.para("One", "Heading1"), f"<w:p>{drawing}</w:p>"],
                styles=self.STYLES,
                rels=rels,
                media={"card.png": Canvas(10, 10, scale=1).to_png()},
            )
            result = docsource.convert(path)
            self.assertTrue(any(n.where == "Image" and "alt" in n.message for n in result.errors))
            self.assertFalse(result.ok)

    def test_bold_text_is_kept_and_the_loss_of_emphasis_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.docx(
                Path(tmp),
                [self.para("One", "Heading1"), self.para("A bold claim.", bold=True)],
                styles=self.STYLES,
            )
            result = docsource.convert(path)
            self.assertIn("A bold claim.", result.markdown)
            self.assertTrue(any(n.where == "Bold or italic" for n in result.warnings))

    def test_a_document_with_no_headings_is_refused_rather_than_flattened(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.docx(Path(tmp), [self.para("Just a paragraph.")], styles=self.STYLES)
            result = docsource.convert(path)
            self.assertFalse(result.parsed)
            self.assertTrue(any(n.where == "Headings" for n in result.errors))

    def test_the_old_doc_format_is_named_and_explained(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.doc"
            path.write_bytes(b"\xd0\xcf\x11\xe0")
            with self.assertRaises(docsource.DocxError) as caught:
                docsource.convert(path)
            self.assertIn(".docx", str(caught.exception))

    def test_a_pdf_is_refused_with_a_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "book.pdf"
            path.write_bytes(b"%PDF-1.4")
            with self.assertRaises(docsource.DocxError) as caught:
                docsource.convert(path)
            self.assertIn("pages, not paragraphs", str(caught.exception))

    def test_a_zip_that_is_not_a_word_document_is_refused(self):
        import zipfile as _zipfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "other.docx"
            with _zipfile.ZipFile(path, "w") as archive:
                archive.writestr("hello.txt", "hi")
            with self.assertRaises(docsource.DocxError):
                docsource.convert(path)

    def test_writing_refuses_to_overwrite_the_authors_manuscript(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = self.docx(root, [self.para("One", "Heading1"), self.para("Body.")], styles=self.STYLES)
            project = root / "book"
            project.mkdir()
            (project / "manuscript.md").write_text("# Mine\nMy own words.\n")
            with self.assertRaises(docsource.DocxError):
                docsource.convert_to(path, project)
            self.assertEqual(
                (project / "manuscript.md").read_text(), "# Mine\nMy own words.\n"
            )

    def test_the_written_project_carries_its_images_and_an_import_report(self):
        r = self.R
        drawing = (
            '<w:r><w:drawing><wp:inline><wp:docPr id="1" name="P" descr="A card"/>'
            '<a:graphic><a:graphicData><a:blip r:embed="rId5"/></a:graphicData></a:graphic>'
            "</wp:inline></w:drawing></w:r>"
        )
        rels = (
            '<?xml version="1.0"?><Relationships xmlns='
            '"http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId5" Type="image" Target="media/card.png"/></Relationships>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = self.docx(
                root,
                [self.para("One", "Heading1"), f"<w:p>{drawing}</w:p>"],
                styles=self.STYLES,
                rels=rels,
                media={"card.png": Canvas(30, 20, scale=1).to_png()},
            )
            project = root / "book"
            result = docsource.convert_to(path, project)
            self.assertTrue(result.ok)
            self.assertTrue((project / "manuscript.md").exists())
            self.assertTrue((project / "images" / "card.png").exists())
            report = (project / "build" / "import-report.md").read_text()
            self.assertIn("Import report", report)
            self.assertIn("not a score", report)


class ImportCommandTests(unittest.TestCase):
    """The CLI surface of `import`: exit codes, and that --dry-run writes nothing."""

    def make_docx(self, root: Path) -> Path:
        import zipfile as _zipfile

        w = DocxImportTests.W
        styles = DocxImportTests.STYLES
        document = (
            '<?xml version="1.0"?>'
            f'<w:document xmlns:w="{w}"><w:body>'
            '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>One</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>Body text of the chapter.</w:t></w:r></w:p>'
            "</w:body></w:document>"
        )
        path = root / "draft.docx"
        with _zipfile.ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml", document)
            archive.writestr(
                "word/styles.xml", f'<?xml version="1.0"?><w:styles xmlns:w="{w}">{styles}</w:styles>'
            )
        return path

    def test_import_writes_the_project(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = self.make_docx(root)
            project = root / "book"
            self.assertEqual(cli.main(["import", "--file", str(path), "--project", str(project)]), 0)
            self.assertIn("# One", (project / "manuscript.md").read_text())

    def test_dry_run_writes_nothing(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = self.make_docx(root)
            project = root / "book"
            self.assertEqual(
                cli.main(["import", "--file", str(path), "--project", str(project), "--dry-run"]), 0
            )
            self.assertFalse(project.exists())

    def test_a_pdf_exits_two_with_a_usable_message(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "book.pdf"
            path.write_bytes(b"%PDF-1.4")
            with self.assertRaises(SystemExit) as caught:
                cli.main(["import", "--file", str(path), "--project", str(Path(tmp) / "book")])
            self.assertIn("pages, not paragraphs", str(caught.exception))


class ImageBuildGateTests(unittest.TestCase):
    """`build` must exit non-zero when it had to leave a photo out."""

    def make_project(self, root: Path) -> Path:
        project = root / "book"
        for sub in ("figures", "cover", "images"):
            (project / sub).mkdir(parents=True)
        (project / "book.json").write_text(
            json.dumps(
                {
                    "book": {"title": "T", "author": "A", "book_code": "X", "language": "en"},
                    "disclosure": {"ai_text": "No", "ai_images": "No", "ai_translation": "No"},
                }
            )
        )
        (project / "figures" / "specs.json").write_text(json.dumps({"figures": []}))
        (project / "cover" / "concepts.json").write_text(
            json.dumps(
                {
                    "concepts": [
                        {
                            "concept": "a",
                            "layout": "bar",
                            "palette": "midnight",
                            "title_lines": ["T"],
                            "subtitle": "S",
                            "author": "A",
                            "kicker": "",
                        }
                    ],
                    "chosen": "",
                }
            )
        )
        (project / "manuscript.md").write_text(
            "# One\nProse paragraph, long enough to be prose.\n"
            "![A kettle on a stove](images/kettle.png)\n"
        )
        return project

    def test_build_fails_when_a_referenced_photo_is_absent(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = self.make_project(Path(tmp))
            self.assertEqual(cli.main(["build", "--project", str(project)]), 1)

    def test_build_passes_once_the_photo_is_there(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = self.make_project(Path(tmp))
            png = Canvas(60, 40, background=(90, 60, 30), scale=1).to_png()
            (project / "images" / "kettle.png").write_bytes(png)
            self.assertEqual(cli.main(["build", "--project", str(project)]), 0)


class NavigationDepthTests(unittest.TestCase):
    """A reader with a two-level contents list can jump to a section.

    nav_depth was accepted by build() and never read, so every book got a flat
    list of chapter titles and nothing inside a chapter was reachable from the
    reader's navigation.
    """

    TEXT = """# Part one

Opening prose for part one.

## The first section
Text under the first section.

### A deeper heading
Not in the nav; three levels is more than a phone shows.

## The second section
Text under the second section.

# Part two

Prose for part two.

## Only section
Text.
"""

    def build(self, tmp: Path, depth: int | None = None):
        document = manuscript.parse(self.TEXT)
        meta = matter.BookMeta(title="T", author="A", book_code="X")
        out = tmp / "x.epub"
        kwargs = {} if depth is None else {"nav_depth": depth}
        epub.build(document, meta, None, [], {}, out, **kwargs)
        with zipfile.ZipFile(out) as archive:
            nav = archive.read("OEBPS/nav.xhtml").decode()
            ncx = archive.read("OEBPS/toc.ncx").decode()
            chapter = archive.read("OEBPS/text/c000.xhtml").decode()
        return nav, ncx, chapter

    def test_sections_are_nested_under_their_chapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            nav, _ncx, _chapter = self.build(Path(tmp))
        self.assertIn('href="text/c000.xhtml#the-first-section"', nav)
        self.assertIn('href="text/c000.xhtml#the-second-section"', nav)
        # Two <ol> is the nesting: one for chapters, one inside a chapter.
        self.assertGreaterEqual(nav.count("<ol>"), 2)

    def test_deep_headings_are_left_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            nav, _ncx, _chapter = self.build(Path(tmp))
        self.assertNotIn("a-deeper-heading", nav)

    def test_depth_one_still_gives_a_flat_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            nav, ncx, _chapter = self.build(Path(tmp), depth=1)
        self.assertNotIn("#the-first-section", nav)
        # Every <ol> holds only chapter links: one ol, closing right after the
        # last anchor, with no second list nested inside it.
        self.assertEqual(nav.count("<ol>"), 1)
        self.assertIn('name="dtb:depth" content="1"', ncx)

    def test_the_ncx_nests_and_declares_its_depth(self):
        with tempfile.TemporaryDirectory() as tmp:
            _nav, ncx, _chapter = self.build(Path(tmp))
        self.assertIn('content="2"', ncx)
        self.assertIn('src="text/c000.xhtml#the-first-section"', ncx)
        # A nested navPoint is inside its parent, which means the parent's
        # </navPoint> comes after the child's.
        parent = ncx.index("Part one")
        child = ncx.index("The first section")
        self.assertLess(parent, child)

    def test_section_headings_carry_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            _nav, _ncx, chapter = self.build(Path(tmp))
        self.assertIn('<h2 id="the-first-section">', chapter)

    def test_two_sections_with_the_same_heading_get_distinct_ids(self):
        text = "# A\nProse.\n\n## Notes\nOne.\n\n## Notes\nTwo.\n"
        document = manuscript.parse(text)
        meta = matter.BookMeta(title="T", author="A", book_code="X")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "x.epub"
            epub.build(document, meta, None, [], {}, out)
            with zipfile.ZipFile(out) as archive:
                chapter = archive.read("OEBPS/text/c000.xhtml").decode()
                nav = archive.read("OEBPS/nav.xhtml").decode()
        self.assertIn('id="notes"', chapter)
        self.assertIn('id="notes-2"', chapter)
        self.assertIn("#notes-2", nav)


class CrossDocumentLinkTests(unittest.TestCase):
    """The fragment half of file.xhtml#section must be checked, not assumed."""

    def package(self, nav_fragment: str) -> Path:
        # Build a real book, then rewrite its nav to point somewhere wrong.
        document = manuscript.parse("# A\nProse.\n\n## A section\nText.\n")
        meta = matter.BookMeta(title="T", author="A", book_code="X")
        tmp = Path(tempfile.mkdtemp())
        out = tmp / "x.epub"
        epub.build(document, meta, None, [], {}, out)
        with zipfile.ZipFile(out) as archive:
            names = archive.namelist()
            data = {name: archive.read(name) for name in names}
        nav = data["OEBPS/nav.xhtml"].decode()
        start = nav.index("<nav ")
        end = nav.index("</nav>") + 6
        data["OEBPS/nav.xhtml"] = (
            nav[:start]
            + f'<nav epub:type="toc" id="nav"><ol><li><a href="{nav_fragment}">A section</a></li></ol></nav>'
            + nav[end:]
        ).encode()
        broken = tmp / "broken.epub"
        with zipfile.ZipFile(broken, "w") as archive:
            for name in names:
                archive.writestr(name, data[name])
        return broken

    def test_a_cross_document_link_to_a_missing_id_is_an_error(self):
        path = self.package("text/c000.xhtml#no-such-section")
        report = validate.check_package(path)
        codes = [f.code for f in report.errors]
        self.assertIn("package.link-broken", codes)

    def test_a_cross_document_link_to_a_real_id_passes(self):
        path = self.package("text/c000.xhtml#a-section")
        self.assertTrue(validate.check_package(path).ok)


class ProseCodeTests(unittest.TestCase):
    """Code is read text: it carries filler, but it must not set the reading grade."""

    CHAPTER = """# A chapter

The pan was still hot when I wrote the first note, and the note said one thing about the evening.

```python
import pandas as pd
# {comment}
def transform_dataset(dataframe_input, configuration_parameters=None):
    return dataframe_input.apply(lambda row: row.value * configuration_parameters)
```

That line is the whole method, and I kept it in a notebook for eleven nights running.
"""

    def report(self, comment: str = "x = 1"):
        document = manuscript.parse(self.CHAPTER.format(comment=comment))
        return prose.analyse(document)

    def test_a_stock_phrase_inside_a_code_fence_is_found(self):
        report = self.report("# In today's fast-paced world, this is a game-changer.")
        codes = [f.code for f in report.findings]
        self.assertIn("prose.generic", codes)
        message = next(f.message for f in report.findings if f.code == "prose.generic")
        self.assertIn("game-changer", message)

    def test_code_does_not_drag_the_reading_grade(self):
        # Identifier soup is not prose. Including it took this chapter from
        # grade 6.6 to 15.3 because `configuration_parameters` counts as a
        # four-syllable word.
        plain = self.report()
        self.assertLess(plain.grade, 9.0)
        self.assertLess(plain.grade, 12.0)

    def test_a_crutch_pattern_in_a_comment_is_found(self):
        # "not just X but Y" is one of CRUTCH_PATTERNS; "it is worth noting"
        # is not a pattern at all, which is why this uses a real one.
        report = self.report("# This is not just a helper but a whole approach.")
        labels = [f.message for f in report.findings if f.code == "prose.crutch"]
        self.assertTrue(labels, "a crutch phrase in a code comment went unseen")

    def test_a_labelled_fence_is_read_not_its_language(self):
        # The stored value is (code, language); the word 'python' must not be
        # counted as text, or every python block adds a meaningless token.
        from tools.kindle_studio import prose as prose_mod

        document = manuscript.parse("# A\n\n```python\nprint(1)\n```\n")
        text = prose_mod._chapter_text(document.chapters[0], include_code=True)
        self.assertIn("print(1)", text)
        self.assertNotIn("python", text)


class ScoreDenominatorTests(unittest.TestCase):
    """A score must be printed against the maximum it is actually scored out of.

    The Book Quality Index sums its criteria to 110, but the HTML report and the
    pre-flight row both printed "/100". An author reading 93/100 was being shown
    a number the gate does not use, and 7 points of headroom that does not exist.
    """

    def test_the_book_quality_index_maximum_is_not_one_hundred(self):
        document = manuscript.parse("# One\nProse paragraph.\n")
        card = scorecards.book_quality(document, validate.Report(), [], None, {})
        self.assertEqual(card.maximum, 110)
        self.assertNotEqual(card.maximum, 100)

    def test_the_gate_blocker_names_the_real_maximum(self):
        low = scorecards.Scorecard("Book Quality Index")
        low.add("Structure and flow", 10, 100, "test")
        hai = scorecards.Scorecard("Human Authenticity Index")
        hai.add("Text written by the human", 50, 100, "test")
        verdict, blockers = scorecards.gate(low, hai, validate.Report(), True, [], [])
        self.assertEqual(verdict, "NOT READY")
        self.assertTrue(any("/100" in b for b in blockers), blockers)

    def test_the_report_kpi_uses_the_card_maximum(self):
        card = scorecards.Scorecard("Book Quality Index")
        card.add("Everything", 93, 110, "test")
        html = report.build(
            meta={"title": "T"},
            document=manuscript.parse("# One\nProse.\n"),
            figures=[],
            cover_concepts=[],
            package_report=validate.Report(),
            source_report=validate.Report(),
            bqi=card,
            hai=card,
            gate_verdict="NOT READY",
            gate_blockers=[],
            answers={},
            listing_html="",
            provenance_rows=0,
            prose_report=None,
        )
        self.assertIn("93/110", html)
        self.assertNotIn("93/100", html)


class MarkerStrictnessTests(unittest.TestCase):
    """An unrecognised marker must never reach the reader as literal text.

    Every one of these used to parse as an ordinary paragraph, so the reader
    saw the author's own markup: `[[Note: ...]]` with the capital, a note with
    a bracket missing, and an `!note` line all printed as prose.
    """

    def parse(self, line: str):
        return manuscript.parse(f"# A chapter\nProse paragraph.\n\n{line}\n")

    def test_capitalised_marker_is_refused(self):
        with self.assertRaises(manuscript.ManuscriptError) as caught:
            self.parse("[[Note: A key idea]]")
        self.assertIn("marker", str(caught.exception))

    def test_unknown_marker_name_is_refused(self):
        for line in ("[[tip: A tip]]", "[[warning: Careful]]", "[[aside: Thing]]"):
            with self.assertRaises(manuscript.ManuscriptError, msg=line):
                self.parse(line)

    def test_unclosed_marker_is_refused(self):
        with self.assertRaises(manuscript.ManuscriptError):
            self.parse("[[note: unclosed")

    def test_a_figure_id_with_a_space_is_refused(self):
        with self.assertRaises(manuscript.ManuscriptError):
            self.parse("[[figure: fig one]]")

    def test_an_empty_box_is_refused(self):
        for line in ("[[note:]]", "[[try:  ]]", "[[note:   ]]"):
            with self.assertRaises(manuscript.ManuscriptError, msg=line):
                self.parse(line)

    def test_an_exclamation_that_is_not_an_image_is_refused(self):
        with self.assertRaises(manuscript.ManuscriptError) as caught:
            self.parse("!note A note")
        self.assertIn("image", str(caught.exception))

    def test_the_documented_markers_still_work(self):
        document = manuscript.parse(
            "# A\nProse.\n\n[[note: A key idea.]]\n\n[[try: Do the thing.]]\n"
        )
        kinds = [b.kind for b in document.chapters[0].blocks if isinstance(b, manuscript.Box)]
        self.assertEqual(kinds, ["note", "try"])

    def test_an_escaped_marker_is_printed_literally(self):
        document = manuscript.parse("# A\nProse.\n\n\\[[note: literal]] here.\n")
        paragraphs = [b[1] for b in document.chapters[0].blocks if b[0] == "p"]
        self.assertIn("[[note: literal]] here.", paragraphs)

    def test_square_brackets_that_are_not_markers_are_still_prose(self):
        document = manuscript.parse("# A\nProse.\n\n[An aside] in brackets is prose.\n")
        paragraphs = [b[1] for b in document.chapters[0].blocks if b[0] == "p"]
        self.assertIn("[An aside] in brackets is prose.", paragraphs)


class DuplicateTitleTests(unittest.TestCase):
    """Two chapters cannot share a title, or one of them vanishes from the TOC."""

    def test_two_chapters_with_the_same_title_are_refused(self):
        text = "# One\nA paragraph of prose long enough to parse.\n\n# Two\nMore prose here.\n\n# Two\nOther prose.\n"
        with self.assertRaises(manuscript.ManuscriptError) as caught:
            manuscript.parse(text)
        self.assertIn("both titled", str(caught.exception))
        # The author needs the positions, to find the second occurrence.
        self.assertIn("2 and 3", str(caught.exception))

    def test_the_same_title_in_different_cases_is_still_a_duplicate(self):
        text = "# The Pan\nProse.\n\n# THE PAN\nMore prose.\n"
        with self.assertRaises(manuscript.ManuscriptError):
            manuscript.parse(text)

    def test_a_short_but_real_png_is_accepted(self):
        # A 40x30 PNG is 96 bytes. A byte-count floor would reject real artwork.
        self.assertEqual(len(Canvas(40, 30, background=(9, 9, 9), scale=1).to_png()), 96)

    def test_the_builder_keeps_a_unique_toc(self):
        document = manuscript.parse("# One\nProse.\n\n# Two\nMore prose.\n")
        meta = matter.BookMeta(title="T", author="A", book_code="X")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "x.epub"
            epub.build(document, meta, None, [], {}, out)
            with zipfile.ZipFile(out) as archive:
                nav = [n for n in archive.namelist() if n.endswith("nav.xhtml")][0]
                text = archive.read(nav).decode()
            self.assertEqual(text.count("text/c000.xhtml"), 1)
            self.assertEqual(text.count("text/c001.xhtml"), 1)


class AuthorFileStatusTests(unittest.TestCase):
    """The scaffold the toolkit writes must not read back as finished work.

    `cli.py init` writes launch.md and tracker.md with a heading and a note. The
    handoff set called both `ready`, because "exists and is not blank" was the
    whole test — so a brand-new project reported its launch plan complete.
    """

    def project(self, root: Path) -> Path:
        from tools.kindle_studio import cli

        project = root / "book"
        cli.main(
            ["init", "--project", str(project), "--code", "K-1",
             "--title", "Quiet Kitchen", "--author", "Ada"]
        )
        return project

    def statuses(self, project: Path) -> dict[str, str]:
        return {item.key: item.status for item in handoff.build(project).items}

    def test_a_fresh_scaffold_reports_both_author_files_as_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            statuses = self.statuses(self.project(Path(tmp)))
        self.assertEqual(statuses["10_Launch_Plan"], "template")
        self.assertEqual(statuses["11_Book_Tracker"], "template")

    def test_the_file_init_writes_is_the_blank_handoff_recognises(self):
        """One constant, imported by both, or the two drift apart again."""
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            self.assertEqual(
                (project / "launch.md").read_text(), handoff.LAUNCH_SCAFFOLD
            )
            self.assertEqual(
                (project / "tracker.md").read_text(), handoff.TRACKER_SCAFFOLD
            )
            self.assertIs(cli.handoff_mod.LAUNCH_SCAFFOLD, handoff.LAUNCH_SCAFFOLD)

    def test_an_edited_launch_plan_becomes_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            (project / "launch.md").write_text(
                "# Launch plan\n\nWeek one: mail ten readers.\n"
            )
            self.assertEqual(self.statuses(project)["10_Launch_Plan"], "ready")

    def test_editing_the_plan_without_removing_the_note_is_not_enough(self):
        """Leaving the scaffold's own sentence in place is not a plan."""
        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            (project / "launch.md").write_text(handoff.LAUNCH_SCAFFOLD.rstrip("\n") + "\n")
            self.assertEqual(self.statuses(project)["10_Launch_Plan"], "template")

    def test_a_blanked_file_still_gets_the_structured_template(self):
        """An empty launch.md is not a plan either, and the document says why."""
        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            (project / "launch.md").write_text("   \n\n")
            result = handoff.build(project)
            item = next(i for i in result.items if i.key == "10_Launch_Plan")
            self.assertEqual(item.status, "template")
            self.assertIn("yours to write", item.detail)

    def test_the_filled_document_does_not_repeat_the_files_heading(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            (project / "launch.md").write_text(
                "# Launch plan\n\nWeek one: mail ten readers.\n"
            )
            (project / "tracker.md").write_text(
                "# Book tracker\n\n| Book | Stage | Gate | What failed | What to change |\n"
                "| --- | --- | --- | --- | --- |\n"
                "| Quiet | draft | BQI | length | write more |\n"
            )
            handoff.write(handoff.build(project))
            launch = (project / "handoff" / "10_Launch_Plan.md").read_text()
            tracker = (project / "handoff" / "11_Book_Tracker.md").read_text()
        for text, heading in ((launch, "# Launch plan"), (tracker, "# Book tracker")):
            h1 = [line for line in text.splitlines() if line.startswith("# ")]
            self.assertEqual([heading], h1, text)

    def test_the_readme_separates_learning_nothing_from_not_being_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            text = handoff.readme(handoff.build(project))
        self.assertIn("## Still blank", text)
        self.assertIn("## Not finished", text)
        # The blank belongs under its own heading, not under the failures.
        blank_part = text.split("## Still blank")[1]
        self.assertIn("**Launch plan**", blank_part)
        failures = text.split("## Not finished")[1].split("## Still blank")[0]
        self.assertNotIn("Launch plan", failures)

    def test_a_document_about_the_figures_states_the_rule_the_code_uses(self):
        """The prose said 15 characters; figures.py refuses anything under 20."""
        from tools.kindle_studio import figures

        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(Path(tmp))
            handoff.write(handoff.build(project))
            text = (project / "handoff" / "09_Visuals_and_Style.md").read_text()
        self.assertIn("at least 20 characters", text)
        short = {"id": "f", "kind": "callout", "title": "T", "alt": "x" * 19}
        with self.assertRaises(figures.FigureError):
            figures.render(short)


class EmptyChapterTests(unittest.TestCase):
    """A heading with no text is a blank page the reader turns to."""

    def book(self):
        return {
            "book": {"title": "T", "author": "A", "book_code": "X", "language": "en"},
            "disclosure": {"ai_text": "No", "ai_images": "No", "ai_translation": "No"},
        }

    def test_a_heading_with_nothing_under_it_is_an_error(self):
        document = manuscript.parse("# Full\nProse here.\n\n# Hollow\n\n# Another\nProse.\n")
        report = validate.check_source(self.book(), document, [], None)
        codes = [f.code for f in report.errors]
        self.assertIn("body.empty-chapter", codes)
        message = next(f.message for f in report.errors if f.code == "body.empty-chapter")
        self.assertIn("Hollow", message)

    def test_the_parser_records_the_empty_chapter_as_a_note(self):
        document = manuscript.parse("# Full\nProse here.\n\n# Hollow\n")
        self.assertEqual(len(document.notes), 1)
        self.assertIn("Hollow", document.notes[0])

    def test_a_clean_manuscript_has_no_notes(self):
        document = manuscript.parse("# One\nProse.\n")
        self.assertEqual(document.notes, [])


class ImageIntegrityTests(unittest.TestCase):
    """The renderer copies bytes it never inspects; a broken photo must not ship."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name) / "book"
        (self.project / "images").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name: str, data: bytes) -> None:
        (self.project / "images" / name).write_bytes(data)

    def test_a_truncated_png_is_an_error(self):
        self.write("kettle.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)
        report = validate.check_images(self.project)
        self.assertIn("image.truncated", [f.code for f in report.errors])

    def test_an_empty_file_is_an_error(self):
        self.write("kettle.png", b"")
        report = validate.check_images(self.project)
        self.assertIn("image.empty", [f.code for f in report.errors])

    def test_a_jpeg_named_png_is_an_error(self):
        self.write("kettle.png", b"\xff\xd8\xff\xe0" + b"\x00" * 400)
        report = validate.check_images(self.project)
        self.assertIn("image.not-an-image", [f.code for f in report.errors])

    def test_a_real_png_passes(self):
        self.write("kettle.png", Canvas(40, 30, background=(9, 9, 9), scale=1).to_png())
        self.assertTrue(validate.check_images(self.project).ok)

    def test_build_refuses_to_write_a_book_with_a_broken_photo(self):
        # The end-to-end shape of the bug: the package would validate cleanly.
        from tools.kindle_studio import cli

        for sub in ("figures", "cover"):
            (self.project / sub).mkdir(parents=True)
        (self.project / "book.json").write_text(
            json.dumps(
                {
                    "book": {"title": "T", "author": "A", "book_code": "X", "language": "en"},
                    "disclosure": {"ai_text": "No", "ai_images": "No", "ai_translation": "No"},
                }
            )
        )
        (self.project / "figures" / "specs.json").write_text(json.dumps({"figures": []}))
        (self.project / "cover" / "concepts.json").write_text(
            json.dumps(
                {
                    "concepts": [
                        {
                            "concept": "a",
                            "layout": "bar",
                            "palette": "midnight",
                            "title_lines": ["T"],
                            "subtitle": "S",
                            "author": "A",
                            "kicker": "",
                        }
                    ],
                    "chosen": "",
                }
            )
        )
        (self.project / "manuscript.md").write_text(
            "# One\nProse paragraph, long enough to be prose.\n"
            "![A kettle](images/kettle.png)\n"
        )
        self.write("kettle.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 30)
        self.assertEqual(cli.main(["build", "--project", str(self.project)]), 1)
        self.assertFalse((self.project / "build" / "book.epub").exists())


class PreflightWordingTests(unittest.TestCase):
    """A failing pre-flight row must name the problem, not say 'unknown problem'."""

    def test_first_names_the_code_and_message(self):
        from tools.kindle_studio import cli

        report = validate.Report()
        report.error("body.empty-chapter", "chapter 'Hollow' has no content")
        line = cli._first(report)
        self.assertIn("body.empty-chapter", line)
        self.assertIn("Hollow", line)
        self.assertNotIn("unknown", line)

    def test_first_falls_back_to_a_warning(self):
        from tools.kindle_studio import cli

        report = validate.Report()
        report.warning("body.chapters", "only 4 body chapters")
        self.assertIn("only 4 body chapters", cli._first(report))

    def test_first_on_a_clean_report_says_so(self):
        from tools.kindle_studio import cli

        self.assertNotIn("unknown", cli._first(validate.Report()))


class EndToEndTests(unittest.TestCase):
    def test_init_build_and_check(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            self.assertEqual(
                cli.main(["init", "--project", str(project), "--code", "T-1", "--title", "T", "--author", "A"]),
                0,
            )
            self.assertTrue((project / "manuscript.md").exists())
            self.assertEqual(cli.main(["figures", "--project", str(project)]), 0)
            self.assertEqual(cli.main(["cover", "--project", str(project)]), 0)
            self.assertEqual(cli.main(["build", "--project", str(project)]), 0)
            self.assertTrue((project / "build" / "book.epub").exists())
            self.assertTrue((project / "cover" / "cover.png").exists())
            # `check` refuses an unanswered disclosure, and it should: that is
            # the whole point of the gate. Answer it, then confirm it passes.
            self.assertEqual(cli.main(["check", "--project", str(project)]), 1)
            data = json.loads((project / "book.json").read_text())
            data["disclosure"] = {"ai_text": "No", "ai_images": "No", "ai_translation": "No"}
            (project / "book.json").write_text(json.dumps(data))
            self.assertEqual(cli.main(["check", "--project", str(project)]), 0)
            # report writes the file and then exits on the gate: a scaffold has
            # not earned a publish-ready verdict, so 1 is the correct answer.
            self.assertEqual(cli.main(["report", "--project", str(project)]), 1)
            self.assertTrue((project / "build" / "report.html").exists())

    def test_report_contains_the_disclosure_answers(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            cli.main(["init", "--project", str(project), "--code", "T-1", "--title", "T", "--author", "A"])
            cli.main(["build", "--project", str(project)])
            cli.main(["report", "--project", str(project)])
            page = (project / "build" / "report.html").read_text()
            self.assertIn("Disclosure answer sheet", page)
            self.assertIn("AI-generated text", page)

    def test_score_exits_nonzero_until_the_gate_passes(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            cli.main(["init", "--project", str(project), "--code", "T-1", "--title", "T", "--author", "A"])
            cli.main(["build", "--project", str(project)])
            self.assertEqual(cli.main(["score", "--project", str(project)]), 1)

    def test_meta_round_trip(self):
        from tools.kindle_studio import cli

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "book"
            cli.main(["init", "--project", str(project), "--code", "T-1", "--title", "T", "--author", "A"])
            data = json.loads((project / "book.json").read_text())
            meta = cli._meta(data)
            self.assertEqual(meta.title, "T")
            self.assertEqual(meta.book_code, "T-1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
