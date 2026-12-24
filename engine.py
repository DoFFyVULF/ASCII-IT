import bisect
import math
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg as ff
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

ASSETS = Path(__file__).parent / "assets"
PRESETS = {
    "Classic": " .:-=+*({#%@",
    "Typography": " .'~:/!+<>xX$#@",
    "Binary": " .:01",
    "Blocks": " .░▒▓█",
    "Typewriter": " .,:;!i1tfLCG08@",
    "Engraving": " .-/|+X#%M",
    "Hatching": " .:/\\|xX#",
    "Dots": " .:;oO08@",
    "Brackets": " .()[]{}<>#",
    "Outline": " ._-~=+*#",
    "Digits": " .1724356908",
    "Hexadecimal": " .1F7ACEB08",
    "Matrix": " .:iI17TXZNM",
    "Terminal": " .-+=>|/\\*$@",
    "Waves": " .~-=+*%&@",
    "Verticals": " .!|ilITMH",
    "Pixels": " ▏▎▍▌▋▊▉█",
    "Steps": " ▁▂▃▄▅▆▇█",
    "Dense text": " .'-,_~:;!+=ixtnuvzXLO0Q8%B#@",
    "Two tones": " @",
}
RAMPS = list(PRESETS.values())
BG = (7, 8, 10)
COLORS = [None, (240, 245, 249), (192, 255, 86), (166, 145, 255), (255, 132, 72)]
FPS = 30


@lru_cache(maxsize=32)
def atlas(ramp, w, h):
    font = ImageFont.truetype(str(ASSETS / "mono.ttf"), int(min(w * 1.72, h * 1.25)))
    masks = []
    for c in ramp:
        tile = Image.new("L", (w, h))
        # Exact eighth-cell coverage, independent of the font baseline.
        if c in "▁▂▃▄▅▆▇█":
            extent = (ord(c) - 0x2580) * h / 8
            mask = np.clip(extent - np.arange(h)[::-1], 0, 1) * 255
            masks.append(np.repeat(mask.astype("uint8")[:, None], w, axis=1))
            continue
        if c in "▏▎▍▌▋▊▉":
            extent = (0x2590 - ord(c)) * w / 8
            mask = np.clip(extent - np.arange(w), 0, 1) * 255
            masks.append(np.repeat(mask.astype("uint8")[None, :], h, axis=0))
            continue
        ImageDraw.Draw(tile).text((w / 2, h / 2), c, 255, font=font, anchor="mm")
        if c != " " and not tile.getbbox():
            ImageDraw.Draw(tile).text(
                (w / 2, h / 2 - 1), c, 255, font=font, anchor="mm"
            )
        masks.append(np.asarray(tile))
    return np.stack(masks)


def uhd_layout(size):
    width, height = size
    canvas = (3840, 2160) if width >= height else (2160, 3840)
    factor = min(canvas[0] / width, canvas[1] / height)
    content = (round(width * factor), round(height * factor))
    return canvas, content


def grid_size(size, cols, ultra):
    if ultra:
        # Keep at least six horizontal pixels per character even on narrow sources.
        cols = min(cols, uhd_layout(size)[1][0] // 6)
    return cols, max(1, round(cols * size[1] / size[0] * 0.72))


def sample(image, grid, ultra):
    return (
        image.resize(grid, Image.Resampling.LANCZOS, reducing_gap=2.0)
        if ultra
        else image.resize(grid, Image.Resampling.BOX)
    )


@lru_cache(maxsize=24)
def spans(length, count):
    # Round cell boundaries, not cell widths. Every output pixel belongs to one glyph.
    edges = np.rint(np.linspace(0, length, count + 1)).astype(int)
    widths = np.diff(edges)
    groups = []
    for width in np.unique(widths):
        cells = np.flatnonzero(widths == width)
        pixels = (edges[cells, None] + np.arange(width)).ravel()
        groups.append((int(width), cells, pixels))
    return groups


def native_mask(indices, ramp, size):
    rows, cols = indices.shape
    width, height = size
    mask = np.empty((height, width), np.uint8)
    for h, ys, yp in spans(height, rows):
        for w, xs, xp in spans(width, cols):
            tiles = atlas(ramp, w, h)[indices[np.ix_(ys, xs)]]
            block = tiles.transpose(0, 2, 1, 3).reshape(len(yp), len(xp))
            if len(xp) == width and len(yp) == height:
                return Image.fromarray(block)
            if len(xp) == width:
                mask[yp] = block
            else:
                mask[np.ix_(yp, xp)] = block
    return Image.fromarray(mask)


def render(
    image,
    t,
    settings,
    as_text=False,
    sampled=False,
    *,
    ultra=False,
    preview=False,
    source_size=None,
    pad=True,
):
    cols, contrast, light, palette, ramp, invert, motion, glow = settings
    aspect = source_size or image.size
    cols, rows = image.size if sampled else grid_size(aspect, cols, ultra)
    rgb = np.asarray(
        image if sampled else sample(image, (cols, rows), ultra), np.float32
    )
    rgb = (rgb - 90) * (contrast / 100) + 90 + light
    if invert:
        rgb = 255 - rgb
    if motion:
        y, x = np.ogrid[:rows, :cols]
        phase = 2 * np.pi * t / 3
        if motion == 1:
            rgb *= (1 + 0.34 * np.sin(x * 0.085 + y * 0.055 - phase))[..., None]
        elif motion == 2:
            rgb = rgb[
                np.arange(rows)[:, None],
                (x + np.rint(3 * np.sin(y * 0.15 + phase)).astype(int)) % cols,
            ]
        else:
            rgb *= 0.92 + 0.42 * math.sin(phase)
    rgb = rgb.clip(0, 255)
    if ultra:
        # Perceived brightness keeps saturated blues and reds visible in shadow cells.
        lum = np.sqrt((rgb * rgb) @ np.array([0.2126, 0.7152, 0.0722], np.float32))
        peak = rgb.max(axis=2)
        lum += 0.18 * (peak - lum)
    else:
        lum = rgb @ np.array([0.27, 0.56, 0.17], np.float32)
    indices = np.minimum((lum * (len(ramp) / 255)).astype(int), len(ramp) - 1)
    if as_text:
        return "\n".join("".join(row) for row in np.array(list(ramp))[indices])
    if palette:
        rgb = np.asarray(COLORS[palette], np.float32) * (0.35 + lum[..., None] / 350)
    if ultra:
        canvas, size = uhd_layout(aspect)
        if preview:
            factor = max(0.5, 4 * cols / size[0])
            size = tuple(max(1, round(x * factor)) for x in size)
        # Apply the same gain to all channels, rolling off highlights without whitening them.
        peak = rgb.max(axis=2, keepdims=True) if palette else peak[..., None]
        rgb *= 1 + (glow / 100) * np.maximum(0, 1 - peak / 255)
        ink = Image.fromarray(rgb.clip(0, 255).astype("uint8")).resize(
            size, Image.Resampling.NEAREST
        )
        mask = native_mask(indices, ramp, size)
        result = Image.new("RGB", size if preview or not pad else canvas, BG)
        result.paste(
            ink, ((result.width - size[0]) // 2, (result.height - size[1]) // 2), mask
        )
        return result
    w = max(4, round(1440 / cols))
    h = max(5, round(w / 0.72))
    mask = atlas(ramp, w, h)[indices].transpose(0, 2, 1, 3)
    # Multiply the glyph alpha by the cell color without per-character draw calls.
    size = (cols * w, rows * h)
    ink = Image.fromarray((rgb * (1 + glow / 100)).clip(0, 255).astype("uint8")).resize(
        size, Image.Resampling.NEAREST
    )
    return Image.composite(
        ink, Image.new("RGB", size, BG), Image.fromarray(mask.reshape(size[::-1]))
    )


@lru_cache(maxsize=1)
def knot():
    u, v = np.mgrid[0 : 2 * np.pi : 620j, 0 : 2 * np.pi : 120j]
    center = np.stack(
        [
            (2 + np.cos(3 * u)) * np.cos(2 * u),
            (2 + np.cos(3 * u)) * np.sin(2 * u),
            np.sin(3 * u),
        ],
        -1,
    )

    def unit(a):
        return a / np.linalg.norm(a, axis=-1, keepdims=True)

    tangent = unit(np.gradient(center, axis=0))
    n = unit(np.cross(tangent, [0, 0, 1]))
    normal = n * np.cos(v[..., None]) + np.cross(tangent, n) * np.sin(v[..., None])
    return tuple(a.reshape(-1, 3).astype("f") for a in (center + 0.79 * normal, normal))


def demo(t):
    p, n = knot()
    a = t * np.pi / 6
    c, s = math.cos(a), math.sin(a)
    rot = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]], "f") @ np.array(
        [[1, 0, 0], [0, 0.91, 0.415], [0, -0.415, 0.91]], "f"
    )
    x, y, z = (p @ rot).T
    nx, ny, nz = (n @ rot).T
    idx = (190 + y * 46).astype(int) * 440 + (220 + x * 46).astype(int)
    depth = np.full(440 * 380, -9, "f")
    np.maximum.at(depth, idx, z)
    visible = (z == depth[idx]) & (nz > 0)
    k = np.clip(0.45 - 0.39 * nx - 0.5 * ny + 0.24 * nz + 0.11 * z, 0.11, 1)
    color = np.stack([140 + 95 * k, 102 + 143 * k, 255 + 0 * k], 1) * k[:, None]
    canvas = np.zeros((380 * 440, 3), "uint8")
    for offset in (0, 1, 440, 441):
        canvas[idx[visible] + offset] = color[visible]
    return Image.fromarray(canvas.reshape(380, 440, 3))


class Source:
    def __init__(self, path=None, ultra=False):
        self.ultra = ultra
        self.grid = {}
        self.path = path
        self.video = self.pic = None
        self.duration = 12
        self.size = (440, 380)
        if path is None:
            return
        try:
            self.pic = Image.open(path)
        except UnidentifiedImageError:
            self.start_video(0)
            self.duration = self.meta["duration"]
            self.size = self.meta["source_size"]
            if not 0 < self.duration < 86400:
                raise ValueError("Unable to determine duration")
        else:
            self.size = self.pic.size
            self.times = []
            if getattr(self.pic, "is_animated", False):
                total = 0
                for i in range(self.pic.n_frames):
                    self.pic.seek(i)
                    total += max(10, self.pic.info.get("duration", 100))
                    self.times.append(total)
                self.duration = total / 1000
                self.pic.seek(0)
            else:
                self.duration = 3
                self.pic = ImageOps.exif_transpose(self.pic)
                self.size = self.pic.size
        if not 0.2 <= self.size[0] / self.size[1] <= 8:
            raise ValueError("Supported aspect ratios range from 1:5 to 8:1")

    def start_video(self, t):
        self.close()
        # Decode to an oversampled grid, never enlarge a small video in FFmpeg.
        scale = (
            "scale='min(iw,1280)':'min(ih,1280)':force_original_aspect_ratio=decrease:flags=lanczos"
            if self.ultra
            else "scale=640:-1"
        )
        self.video = ff.read_frames(
            str(self.path),
            input_params=["-protocol_whitelist", "file,pipe", "-ss", str(t)],
            output_params=["-vf", f"fps={FPS},{scale}"],
        )
        self.meta = next(self.video)
        self.index = round(t * FPS) - 1

    def frame_index(self, t):
        return min(len(self.times) - 1, bisect.bisect_right(self.times, t * 1000))

    def set_quality(self, ultra, t):
        if self.ultra != ultra:
            self.ultra = ultra
            self.grid.clear()
            if self.video:
                self.start_video(round(t * FPS) / FPS)

    def preview_sample(self, t, cols):
        # Store only cell colors for loops that fit within 32 MiB (4 bytes per RGB pixel in Pillow).
        if self.pic is None or not self.times:
            return self.frame(t)
        cols, rows = grid_size(self.size, cols, self.ultra)
        if self.grid and next(iter(self.grid.values())).width != cols:
            self.grid.clear()
        if cols * rows * 4 * len(self.times) > 32 * 1024**2:
            return self.frame(t)
        i = self.frame_index(t)
        if i not in self.grid:
            self.grid[i] = sample(self.frame(t), (cols, rows), self.ultra)
        return self.grid[i]

    def frame(self, t):
        if self.path is None:
            return demo(t)
        if self.pic is not None:
            if self.times:
                self.pic.seek(self.frame_index(t))
            if "A" in self.pic.getbands() or "transparency" in self.pic.info:
                layer = self.pic.convert("RGBA")
                out = Image.new("RGB", layer.size)
                out.paste(layer, mask=layer.getchannel("A"))
                return out
            return self.pic.convert("RGB")
        i = round(t * FPS)
        if i < self.index or i - self.index > 12:
            self.start_video(i / FPS)
        while self.index < i:
            data = next(self.video, None)
            if data is None:
                if hasattr(self, "last"):
                    break
                raise ValueError("No frames")
            self.last = Image.frombytes("RGB", self.meta["size"], data)
            self.index += 1
        return self.last

    def close(self):
        if self.video:
            self.video.close()
        if self.pic:
            self.pic.close()
