import subprocess
import sys

from imageio_ffmpeg import get_ffmpeg_exe

args = [
    "--noconfirm",
    "--windowed",
    "--name",
    "ASCII-IT",
    "--add-data",
    "assets:assets",
    "--add-binary",
    get_ffmpeg_exe() + ":imageio_ffmpeg/binaries",
]
if sys.platform in ("win32", "darwin"):
    args += ["--icon", "assets/icon." + ("ico" if sys.platform == "win32" else "icns")]
subprocess.run([sys.executable, "-m", "PyInstaller", *args, "app.py"], check=True)
