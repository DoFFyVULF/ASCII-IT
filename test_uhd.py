import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from engine import BG, RAMPS, grid_size, render, uhd_layout
from output import save


class UltraTests(unittest.TestCase):
    settings = (384, 100, 0, 0, RAMPS[0], False, 0, 38)

    def test_orientation(self):
        for size in [(1920, 1080), (1080, 1920)]:
            canvas, content = uhd_layout(size)
            self.assertEqual(canvas, content)
            self.assertEqual(canvas, tuple(2 * x for x in size))
        self.assertEqual(grid_size((1080, 1920), 640, True)[0], 360)

    def test_color_padding_and_uneven_cells(self):
        image = Image.new("RGB", (100, 100), (240, 120, 60))
        opts = (317, 100, 0, 0, "█", False, 0, 38)
        result = render(image, 0, opts, ultra=True)
        self.assertEqual(result.size, (3840, 2160))
        self.assertEqual(result.getpixel((839, 0)), BG)
        for pos in [(840, 0), (2999, 2159), (1920, 1080)]:
            r, g, b = result.getpixel(pos)
            self.assertLessEqual(abs(r - 2 * g), 1)
            self.assertLessEqual(abs(g - 2 * b), 1)
            self.assertGreater(r, 240)

    def test_png_and_preview(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "input.png"
            out = Path(folder) / "frame.png"
            image = Image.new("RGB", (160, 90), "white")
            image.save(src)
            self.assertEqual(
                render(image, 0, self.settings, ultra=True, preview=True).size,
                (1920, 1080),
            )
            save(out, src, self.settings, 0, lambda _: True, ultra=True)
            with Image.open(out) as frame:
                self.assertEqual(frame.size, (3840, 2160))

    def test_repeat_frame_reuse(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "input.gif"
            Image.new("RGB", (64, 36), "red").save(
                src,
                save_all=True,
                append_images=[Image.new("RGB", (64, 36), "blue")],
                duration=150,
            )
            with patch("output.render", wraps=render) as draw:
                save(src.with_suffix(".mp4"), src, self.settings, 0, lambda _: True)
                self.assertEqual(draw.call_count, 2)
