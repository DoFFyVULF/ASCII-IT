"""Render the launch film from two local GIFs and the supplied soundtrack."""

import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtGui import QImage

from app import Studio, create, preview, stamp
from engine import ASSETS, RAMPS, Source, render

W, H = 1920, 1080
lime = "#c1fc6b"
white = "#f1efff"
black = "#07080a"
violet = "#ad98ff"


@lru_cache(None)
def font(size):
    return ImageFont.truetype(str(ASSETS / "mono.ttf"), size)


def write(im, x, y, s, size=28, c=white, anc="lm"):
    ImageDraw.Draw(im).text((x, y), s, font=font(size), fill=c, anchor=anc)


def glyph(im, t, cols=138, pal=0):
    return render(im, t, (cols, 117, 6, pal, RAMPS[0], False, 0, 45))


def wipe(a, b, f):
    w = min(a.width, max(0, int(a.width * f)))
    if w:
        a.paste(b.crop((0, 0, w, a.height)))
    if 0 < w < a.width:
        ImageDraw.Draw(a).rectangle((w - 2, 0, w + 2, a.height), lime)
    return a


def title(pic, word, scale):
    small = Image.new("L", (len(word) * 15, 32))
    ImageDraw.Draw(small).text((0, 14), word, font=font(24), fill=255, anchor="lm")
    small = small.crop(small.getbbox())
    sw, sh = small.size
    for y in range(sh):
        for x in range(sw):
            if small.getpixel((x, y)) > 90:
                write(
                    pic,
                    960 + (x - sw / 2) * scale,
                    540 + (y - sh / 2) * scale,
                    "#" if x < sw * 0.64 else "@",
                    int(scale * 1.6),
                    white if x < sw * 0.64 else lime,
                )


def screen(pal, t):
    studio.palette_set(pal)
    studio.title.setText("  ◈  Verstappen.gif")
    studio.status.setText("●  480 × 476")
    studio.info.setText("144 × 103")
    studio.timer_label.setText(stamp(t) + " / " + stamp(face.duration))
    studio.seek.setValue(round(10000 * t / face.duration))
    studio.stage.frame = preview(face, t, studio.settings(), False)
    app.processEvents()
    pic = studio.grab().toImage().convertToFormat(QImage.Format_RGB888)
    return Image.frombytes("RGB", (pic.width(), pic.height()), bytes(pic.bits()))


def shot(i):
    t = i / 30
    pic = Image.new("RGB", (W, H), black)
    d = ImageDraw.Draw(pic)
    if t < 2 or t >= 15.8:
        if t < 2:
            for j in range(5):
                x = 740 + j * 110
                d.ellipse(
                    (x - 35, 280, x + 35, 350), lime if t > j * 0.28 else "#222328"
                )
            write(
                pic,
                960,
                530,
                "> " + "ЗАПУСК ASCII-IT"[0 : int(t * 13)] + "_",
                102,
                white,
                "mm",
            )
            write(
                pic,
                960,
                770,
                "[ " + "#" * int(t * 16) + "." * (32 - int(t * 16)) + " ]",
                35,
                violet,
                "mm",
            )
        else:
            title(pic, "ASCII-IT", 16)
            write(pic, 960, 810, "WINDOWS    /    macOS    /    LINUX", 32, lime, "mm")
            write(pic, 960, 276, "[   КАЖДЫЙ КАДР В СИМВОЛАХ   ]", 32, violet, "mm")
            if i > 527:
                pic = Image.blend(
                    pic, Image.new("RGB", pic.size, black), (i - 527) / 12
                )
    elif t < 6:
        k = t - 2
        im = face.frame(k % face.duration)
        ascii_im = glyph(im, t, 106 if k < 3 else 142, 0 if k < 3 else 3)
        size = (896, 888)
        pic.paste(
            wipe(im.resize(size), ascii_im.resize(size), k * 0.85 - 0.4), (950, 96)
        )
        write(pic, 95, 160, "01    /    VERSTAPPEN.GIF", 32, lime)
        write(pic, 88, 425, "ПИКСЕЛИ", 133)
        write(pic, 88, 585, "В ТЕКСТ_", 133, lime)
        write(pic, 95, 866, " . : - = + * ( { # % @", 48, violet)
        d.line((96, 934, 818, 934), "#35383d", 3)
        d.line((96, 934, 96 + 180 * k, 934), lime, 4)
    elif t < 10:
        k = t - 6
        palette = [0, 2, 3, 4][int(k)]
        ui = screen(palette, k % face.duration)
        pic.paste(ui, (240, 90))
        write(pic, 240, 45, "02    /    СМЕНА ПАЛИТРЫ", 26, lime)
        write(pic, 1680, 45, f"[ 0{int(k) + 1} / 04 ]", 26, violet, "rm")
        if 9.43 < t < 9.96:
            for j in range(8):
                y = (i * 27 + j * 173) % 1080
                pic.paste(pic.crop((0, y, W, y + 26)), ((j % 3 - 1) * 87, y))
    else:
        k = (t - 10) / 5.8
        im = race.frame(k * race.duration)
        full = glyph(im, t, 156 if k < 0.7 else 200, 0)
        pic = wipe(im.resize((W, H)), full.resize((W, H)), k * 3.4 - 0.2)
        d = ImageDraw.Draw(pic)
        d.rectangle((0, 0, W, 90), black)
        d.rectangle((0, 990, W, H), black)
        write(pic, 62, 47, "03    /    RB.GIF", 29, lime)
        write(pic, 1858, 47, "REC  ●   " + f"{i - 300:03d}", 29, white, "rm")
        write(pic, 62, 1035, "GIF   +   MP4   +   PNG   +   TXT", 28, white)
        for j in range(54):
            write(pic, 775 + j * 20, 1035, "/", 32, lime if j < 54 * k else "#393a43")
    return pic


if __name__ == "__main__":
    face, race = Source(Path(sys.argv[1])), Source(Path(sys.argv[2]))
    app = create()
    studio = Studio()
    studio.timer.stop()
    studio.resize(1440, 900)
    studio.show()
    pipe = subprocess.Popen(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "1920x1080",
            "-r",
            "30",
            "-i",
            "-",
            "-i",
            sys.argv[3],
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "15",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "224k",
            "-movflags",
            "+faststart",
            "ASCII-IT.mp4",
        ],
        stdin=subprocess.PIPE,
    )
    for i in range(540):
        pipe.stdin.write(shot(i).tobytes())
    pipe.stdin.close()
    sys.exit(pipe.wait())
