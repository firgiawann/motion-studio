"""Comprehensive unit tests for BiDi/RTL typography shaping and Analytical MSDF."""

from __future__ import annotations

import unittest
from unittest.mock import patch

import numpy as np

from kine.coords import CanvasSpec
from kine.typography import (
    MSDFGlyph,
    generate_glyph_msdf,
    layout_text_units,
    measure_text,
    render_msdf_alpha,
    render_text_mask,
    shape_text_bidi,
)


class TestBiDiShaping(unittest.TestCase):
    def setUp(self) -> None:
        self.canvas = CanvasSpec(1920, 1080, 60)

    def test_pure_latin_and_ascii_identity(self) -> None:
        self.assertEqual(shape_text_bidi(""), "")
        self.assertEqual(shape_text_bidi("Hello World 2026!"), "Hello World 2026!")
        self.assertEqual(shape_text_bidi("Kinetic Engine v4.0"), "Kinetic Engine v4.0")
        # Non-ASCII LTR (accented Latin) remains untouched
        self.assertEqual(shape_text_bidi("Café résumé naïve 123"), "Café résumé naïve 123")

    def test_hebrew_rtl_reversal(self) -> None:
        self.assertEqual(shape_text_bidi("שלום"), "םולש")
        self.assertEqual(shape_text_bidi("שלום\nעולם"), "םולש\nםלוע")

    def test_arabic_contextual_joining_and_rtl_reversal(self) -> None:
        # "مرحبا" = Meem(ini \uFEE3), Reh(fin \uFEAE), Hah(ini \uFEA3), Beh(med \uFE92), Alef(fin \uFE8E)
        # Reversed into visual RTL order:
        shaped = shape_text_bidi("مرحبا")
        self.assertEqual(shaped, "\uFE8E\uFE92\uFEA3\uFEAE\uFEE3")
        # All characters are Arabic Presentation Forms-B
        self.assertTrue(all(0xFE70 <= ord(c) <= 0xFEFF for c in shaped))

        # Lam-Alef ligature: "سلام" = Seen(ini \uFEB3) + Lam-Alef(fin \uFEFC) + Meem(iso \uFEE1)
        shaped_salam = shape_text_bidi("سلام")
        self.assertIn("\uFEFC", shaped_salam)
        self.assertEqual(shaped_salam, "\uFEE1\uFEFC\uFEB3")

        # Isolated Lam-Alef ligature: "لا" -> "\uFEFB"
        self.assertEqual(shape_text_bidi("لا"), "\uFEFB")

    def test_mixed_rtl_and_ltr_numerals_and_words(self) -> None:
        # Hebrew + LTR numerals: "2026" stays LTR while Hebrew reverses
        mixed_he = shape_text_bidi("שלום 2026")
        self.assertIn("2026", mixed_he)
        self.assertNotIn("6202", mixed_he)
        self.assertEqual(mixed_he, "2026 םולש")

        # Arabic + LTR numerals: "2026" stays LTR while Arabic shapes & reverses
        mixed_ar = shape_text_bidi("مرحبا 2026")
        self.assertTrue(mixed_ar.startswith("2026 "))
        self.assertNotIn("6202", mixed_ar)

        # Embedded RTL inside LTR paragraph keeps LTR base direction
        embedded = shape_text_bidi("Hello שלום World")
        self.assertEqual(embedded, "Hello םולש World")

    def test_raqm_passthrough_toggle(self) -> None:
        with patch("kine.typography.pil_features.check", return_value=True):
            self.assertEqual(shape_text_bidi("שלום 2026", allow_raqm_passthrough=True), "שלום 2026")
        with patch("kine.typography.pil_features.check", return_value=False):
            self.assertEqual(shape_text_bidi("שלום 2026", allow_raqm_passthrough=True), "2026 םולש")

    def test_integration_in_measure_render_and_layout(self) -> None:
        # Pure ASCII remains fast and identical
        m = measure_text("Hello 2026", "sans-bold", 48.0, self.canvas)
        self.assertGreater(m.typo_w_anc, 0.0)
        mask, (w, h) = render_text_mask("Hello 2026", "sans-bold", 40)
        self.assertGreater(w, 0)
        self.assertGreater(h, 0)
        self.assertEqual(mask.mode, "L")

        # RTL text integrates cleanly even when raqm is unavailable
        with patch("kine.typography.pil_features.check", return_value=False):
            m_rtl = measure_text("שלום 2026", "sans-bold", 48.0, self.canvas)
            self.assertGreater(m_rtl.typo_w_anc, 0.0)
            mask_rtl, (wr, hr) = render_text_mask("שלום 2026", "sans-bold", 40)
            self.assertGreater(wr, 0)
            self.assertGreater(hr, 0)
            self.assertEqual(mask_rtl.mode, "L")

        # layout_text_units emits visual-order boxes for RTL+LTR text
        units = layout_text_units("שלום 2026", font_name="sans-bold", size_anc=48.0, canvas=self.canvas, mode="word")
        self.assertEqual([u.text for u in units], ["2026", "םולש"])


class TestAnalyticalMSDF(unittest.TestCase):
    def test_generate_glyph_msdf_properties_A_K_O(self) -> None:
        for ch in ("A", "K", "O"):
            glyph = generate_glyph_msdf(ch, font_name="sans-bold", grid_size=32, px_range=4.0)
            self.assertIsInstance(glyph, MSDFGlyph)
            self.assertEqual(glyph.char, ch)
            self.assertEqual(glyph.msdf.shape, (32, 32, 3))
            self.assertEqual(glyph.msdf.dtype, np.float32)
            self.assertEqual(glyph.px_range, 4.0)
            self.assertGreater(glyph.advance_em, 0.0)

            # Finite values strictly in [0, 1]
            self.assertTrue(np.all(np.isfinite(glyph.msdf)))
            self.assertGreaterEqual(float(glyph.msdf.min()), 0.0)
            self.assertLessEqual(float(glyph.msdf.max()), 1.0)

            # Interior median > 0.5 and exterior median < 0.5
            med = np.median(glyph.msdf, axis=-1)
            self.assertGreater(int((med > 0.5).sum()), 50, f"{ch} should have substantial interior")
            self.assertGreater(int((med < 0.5).sum()), 200, f"{ch} should have substantial exterior")

            # Outer corners of the padded 32x32 grid must be exterior (< 0.5)
            self.assertLess(float(med[0, 0]), 0.5)
            self.assertLess(float(med[0, -1]), 0.5)
            self.assertLess(float(med[-1, 0]), 0.5)
            self.assertLess(float(med[-1, -1]), 0.5)

        # Verify 'O' inner hole center is exterior (< 0.5)
        glyph_o = generate_glyph_msdf("O", font_name="sans-bold", grid_size=32, px_range=4.0)
        med_o = np.median(glyph_o.msdf, axis=-1)
        self.assertLess(float(med_o[16, 16]), 0.5)

        # Edge coloring produces distinct R/G/B channel differences at sharp corners for 'A' and 'K'
        for sharp_ch in ("A", "K"):
            g = generate_glyph_msdf(sharp_ch, font_name="sans-bold", grid_size=32, px_range=4.0)
            rgb_spread = np.max(g.msdf, axis=-1) - np.min(g.msdf, axis=-1)
            self.assertGreater(
                float(rgb_spread.max()),
                0.25,
                f"Expected strong RGB channel separation at sharp corners of {sharp_ch!r}",
            )
            self.assertGreater(
                int((rgb_spread > 0.05).sum()),
                20,
                f"Expected multiple multi-channel pixels near corners of {sharp_ch!r}",
            )

    def test_render_msdf_alpha_8x_upscaling_sharpness(self) -> None:
        for ch in ("A", "K", "O"):
            glyph = generate_glyph_msdf(ch, font_name="sans-bold", grid_size=32, px_range=4.0)
            alpha = render_msdf_alpha(glyph, out_h=256, out_w=256)

            self.assertEqual(alpha.shape, (256, 256))
            self.assertEqual(alpha.dtype, np.uint8)
            self.assertTrue(np.all(np.isfinite(alpha)))

            # Non-trivial foreground and background separation
            fg_frac = float((alpha > 200).mean())
            bg_frac = float((alpha < 55).mean())
            edge_frac = float(((alpha >= 55) & (alpha <= 200)).mean())

            self.assertGreater(fg_frac, 0.15, f"{ch} should have clear foreground coverage")
            self.assertGreater(bg_frac, 0.40, f"{ch} should have clear background coverage")
            # Crisp 1px screen-space AA band even at 8x upscaling
            self.assertLess(edge_frac, 0.05, f"{ch} edge transition should stay razor-sharp at 8x")

            # High gradient sharpness across edges
            gx = np.abs(np.diff(alpha.astype(np.float32), axis=1))
            gy = np.abs(np.diff(alpha.astype(np.float32), axis=0))
            max_grad = max(float(gx.max()), float(gy.max()))
            self.assertGreaterEqual(max_grad, 180.0, f"{ch} should exhibit crisp edge gradient at 8x")

    def test_render_msdf_alpha_10x_and_space_graceful(self) -> None:
        glyph_a = generate_glyph_msdf("A", font_name="sans-bold", grid_size=32, px_range=4.0)
        alpha_10x = render_msdf_alpha(glyph_a, out_h=320, out_w=320)
        self.assertEqual(alpha_10x.shape, (320, 320))
        self.assertEqual(alpha_10x.dtype, np.uint8)
        edge_frac_10x = float(((alpha_10x >= 55) & (alpha_10x <= 200)).mean())
        self.assertLess(edge_frac_10x, 0.04)

        # Whitespace glyph has no contours -> cleanly returns all-zero exterior MSDF & alpha
        glyph_sp = generate_glyph_msdf(" ", font_name="sans-bold", grid_size=32, px_range=4.0)
        self.assertEqual(glyph_sp.msdf.shape, (32, 32, 3))
        self.assertEqual(float(glyph_sp.msdf.max()), 0.0)
        alpha_sp = render_msdf_alpha(glyph_sp, out_h=64, out_w=64)
        self.assertEqual(alpha_sp.shape, (64, 64))
        self.assertEqual(int(alpha_sp.max()), 0)


if __name__ == "__main__":
    unittest.main()
