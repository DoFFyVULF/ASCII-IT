# ASCII-IT

Turn a photo, GIF or video into animated text on Windows, macOS or Linux. Preview the result in real time, tune the characters and colors, then export a clip or a single frame.

[Download builds](https://github.com/DoFFyVULF/ASCII-IT/actions/workflows/build.yml) · [Watch the launch trailer](ASCII-IT.mp4) · [Русская версия](README.ru.md)

![ASCII-IT editor with a rotating torus knot, character ramp and color controls](preview.png)

## Install

Open the latest successful **Desktop** run and download the artifact for your platform. Extract the entire archive.

| Platform | Start the app |
| --- | --- |
| Windows | Run `ASCII-IT.exe` with the `_internal` folder next to it. |
| macOS | Extract the inner `mac.zip` and open `ASCII-IT.app`. |
| Linux | Extract `linux.tar.gz` and run `./ASCII-IT/ASCII-IT`. |

Builds are unsigned. English is the default. Choose **Settings → Language → Русский** to switch to Russian. The app remembers your language and playback volume.

## Make your first clip

1. Drag a file into the editor or click **Open**. For a GIF from Tenor or GIPHY, copy its page link or direct GIF URL and press **Ctrl+V**. You can also use **Open link**. No API key is required.
2. Start with **Classic**, **110 columns** and **Original** color. Raise brightness if shadows disappear. Choose from 20 character sets or enter a custom ramp from sparse to dense. A leading space keeps the darkest cells blank.
3. For still images, try **Light wave**, **Distortion** or **Pulse**. Each effect loops over three seconds. Use **Original** above the preview to compare the source with the result.
4. Click **Export** and choose a file type. For MP4 with an audio source, leave **Keep original audio** checked to include the first audio track, or clear it for a silent clip.

Local files are processed on your device. Link imports contact the selected service, use temporary files and accept GIFs up to 40 MiB. Search for GIFs on the provider's site and paste individual links into ASCII-IT.

## Ultra HD

Enable **Ultra HD · 4K** at the top of Settings. The button applies to preview and export. Start with 384 columns, reduce the count for larger, more readable characters, or increase it to show finer details. The maximum is 640 columns for 16∶9 and 360 for 9∶16.

- MP4, PNG and GIF use a 3840 × 2160 canvas for landscape and square media or 2160 × 3840 for portraits. The full frame fits without stretching. Unused space stays dark. TXT uses the selected character grid.
- Playback uses a lighter preview. Pause for full detail and zoom in to inspect the glyphs. The app renders each glyph at the final pixel size on export. Video sampling is limited to 1280 pixels on the longest side before conversion to the character grid.
- MP4 uses BT.709 color and supports the original audio. Choose PNG for a lossless still. GIF has a 256-color palette per frame and can get very large at 4K.

## Sound and export

Videos open muted. Click the speaker or move the adjacent volume slider to listen. The slider changes app playback from 0 to 100%. Muting and playback volume have no effect on the exported track.

| Format | Output |
| --- | --- |
| MP4 | H.264 at 30 fps. Optional audio. AAC, ALAC, MP3, AC-3 and E-AC-3 are copied directly. Other audio codecs are converted to AAC at 192 kb/s. |
| GIF | Silent looping animation at 20 fps. |
| PNG | Current ASCII frame in color. |
| TXT | Current frame as UTF-8 text without color. |

Exports use the entire processed frame, even when comparing the original or zooming in. Fullscreen playback fills the display while preserving the aspect ratio, so the edges may be cropped on screen.

## Shortcuts

| Keys | Action |
| --- | --- |
| Ctrl+O / Ctrl+G | Open a file / enter a link |
| Ctrl+V | Import a copied Tenor or GIPHY link |
| Space | Play or pause |
| M | Mute or unmute |
| ↑ / ↓ | Raise or lower playback volume by 5 percentage points |
| F, F11 or double-click the preview | Toggle fullscreen playback |
| Ctrl+mouse wheel | Zoom around the pointer from 10% to 800% in fullscreen playback |
| Ctrl+0 | Reset zoom |
| Esc | Return to the editor, leave fullscreen or close the window |
| Ctrl+S | Export |

Use ⌘ in place of Ctrl on macOS. The window control next to Close toggles the editor between fullscreen and windowed mode.

## Supported media

Open JPEG, PNG, GIF, WebP, BMP, TIFF, MP4, MOV, WebM, MKV or AVI. Video support depends on FFmpeg. Supported aspect ratios range from 1:5 to 8:1. The preview skips stale frames under load and limits its animated cell-color cache to 32 MiB. Export streams frames to FFmpeg.

## Development

Use Python 3.11. Create an environment with `python -m venv .venv`. Activate it with `.venv\Scripts\Activate.ps1` on Windows or `source .venv/bin/activate` on Linux and macOS.

```sh
python -m pip install -r requirements.txt
python -m unittest
python app.py
python build.py
```

PyInstaller writes the native build to `dist/`. The app uses PySide6 and Qt Multimedia for the interface and audio playback, NumPy and Pillow for rendering, and imageio-ffmpeg for video decoding and export. The audio test uses a short excerpt of the included launch trailer.

To rebuild the trailer, install FFmpeg on PATH and run `python trailer.py Verstappen.gif RB.gif soundtrack.wav` with your own inputs. This overwrites `ASCII-IT.mp4`. The original GIFs and 18-second Sound track are not included separately.

[JetBrains Mono license](assets/OFL.txt) · [Lucide icon license](assets/icons/LICENSE)
