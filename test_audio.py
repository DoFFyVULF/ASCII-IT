import subprocess
import tempfile
import unittest
from pathlib import Path

from engine import RAMPS, Source, ff
from output import save


def ffmpeg(*args):
    return subprocess.check_output([ff.get_ffmpeg_exe(), "-v", "error", *args])


class AudioExportTests(unittest.TestCase):
    def test_audio_and_silent_export(self):
        settings = (80, 100, 0, 0, RAMPS[0], False, 0, 0)
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / "input.mp4"
            # Use a short excerpt of the launch film already tracked in the repository.
            ffmpeg(
                "-i",
                str(Path(__file__).with_name("ASCII-IT.mp4")),
                "-t",
                "0.5",
                "-c",
                "copy",
                str(original),
            )
            for enabled in (True, False):
                out = Path(folder) / f"out-{enabled}.mp4"
                save(out, original, settings, 0, lambda n: True, include_audio=enabled)
                src = Source(out)
                try:
                    self.assertEqual(bool(src.meta.get("audio_codec")), enabled)
                finally:
                    src.close()
                if enabled:

                    def stream(path):
                        return ffmpeg(
                            "-i",
                            str(path),
                            "-map",
                            "0:a:0",
                            "-c:a",
                            "copy",
                            "-f",
                            "adts",
                            "-",
                        )

                    self.assertTrue(stream(original))
                    self.assertEqual(stream(original), stream(out))
