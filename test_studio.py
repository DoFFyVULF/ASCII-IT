import tempfile
import unittest
from pathlib import Path

from PIL import Image

from engine import RAMPS, Source, render
from giphy import media_url
from output import save

opts = (100, 110, 0, 0, RAMPS[0], False, 1, 25)


class StudioTests(unittest.TestCase):
    def test_links(self):
        for url in [
            "https://giphy.com/gifs/test-abcd",
            "https://media3.giphy.com/media/abcd/giphy.gif?x=5",
        ]:
            self.assertEqual(
                media_url(url), "https://media.giphy.com/media/abcd/giphy.gif"
            )
        with self.assertRaises(ValueError):
            media_url("https://giphy.com.example.org/gifs/abcd")

    def test_motion(self):
        pic = Image.new("RGB", (200, 100), "gray")
        a, b = [render(pic, t, opts, True) for t in (0, 1)]
        self.assertNotEqual(a, b)
        self.assertEqual(len(a.splitlines()), 36)
        self.assertEqual(len(a.splitlines()[0]), 100)

    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "src.gif"
            Image.new("RGB", (64, 48), "red").save(
                path,
                save_all=True,
                append_images=[Image.new("RGB", (64, 48), "blue")],
                duration=[120, 180],
            )
            s = Source(path)
            self.assertAlmostEqual(s.duration, 0.3)
            for cols in (100, 110, 100):
                cfg = (cols, *opts[1:])
                cached = render(s.preview_sample(0, cols), 0, cfg, sampled=True)
                self.assertEqual(cached.tobytes(), render(s.frame(0), 0, cfg).tobytes())
            self.assertEqual(s.frame(0.13).getpixel((0, 0)), (0, 0, 255))
            s.close()
            for ext in [".gif", ".mp4", ".txt", ".png"]:
                out = path.with_name("result" + ext)
                save(out, path, opts, 0, lambda n: True)
                self.assertGreater(out.stat().st_size, 100)
                if ext != ".txt":
                    s = Source(out)
                    self.assertGreater(s.frame(0).width, 50)
                    s.close()
            save(out.with_suffix(".mp4"), path, opts, 0, lambda n: False)
            self.assertEqual(len(list(Path(folder).iterdir())), 5)
