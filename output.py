import subprocess
import tempfile
from pathlib import Path

from engine import FPS, Source, ff, render


def save(path, media, settings, time, progress, include_audio=False):
    ext = path.suffix.lower()
    src = Source(media)
    proc = None
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=ext, delete=False) as f:
        tmp = Path(f.name)
    try:
        if ext == ".txt":
            tmp.write_text(
                render(src.frame(time), time, settings, True), encoding="utf8"
            )
        elif ext == ".png":
            render(src.frame(time), time, settings).save(tmp)
        else:
            audio = []
            if (
                ext == ".mp4"
                and include_audio
                and src.video
                and src.meta.get("audio_codec")
            ):
                # Input 0 is rendered RGB, input 1 supplies only the original audio.
                audio = [
                    "-protocol_whitelist",
                    "file,pipe",
                    "-i",
                    str(media),
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                ]
                if src.meta["audio_codec"] in {"aac", "alac", "mp3", "ac3", "eac3"}:
                    audio += ["-c:a", "copy"]
                else:
                    audio += ["-c:a", "aac", "-b:a", "192k"]
            fps = 20 if ext == ".gif" else FPS
            count = max(1, round(src.duration * fps))
            for i in range(count):
                if not progress(i * 100 // count):
                    return
                t = i / fps
                frame = render(src.frame(t), t, settings)
                if not proc:
                    codec = (
                        [
                            "-vf",
                            "split[a][b];[a]palettegen=stats_mode=single[p];[b][p]paletteuse=new=1:dither=bayer",
                            "-loop",
                            "0",
                        ]
                        if ext == ".gif"
                        else [
                            "-vf",
                            "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                            "-c:v",
                            "libx264",
                            "-preset",
                            "veryfast",
                            "-crf",
                            "16",
                            "-pix_fmt",
                            "yuv420p",
                        ]
                    )
                    proc = subprocess.Popen(
                        [
                            ff.get_ffmpeg_exe(),
                            "-loglevel",
                            "error",
                            "-y",
                            "-f",
                            "rawvideo",
                            "-pix_fmt",
                            "rgb24",
                            "-s",
                            f"{frame.width}x{frame.height}",
                            "-r",
                            str(fps),
                            "-i",
                            "-",
                            *audio,
                            *codec,
                            str(tmp),
                        ],
                        stdin=subprocess.PIPE,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                proc.stdin.write(frame.tobytes())
            proc.stdin.close()
            if proc.wait():
                raise RuntimeError("FFmpeg export failed")
        src.close()
        tmp.replace(path)
        progress(100)
    finally:
        if proc and proc.poll() is None:
            proc.kill()
            proc.wait()
        src.close()
        tmp.unlink(missing_ok=True)
