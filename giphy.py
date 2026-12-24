import re
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit


def media_url(link):
    url = urlsplit(link.strip())
    if url.scheme != "https" or not re.fullmatch(
        r"(?:(?:www|i|media\d*)\.)?giphy\.com", url.hostname or ""
    ):
        raise ValueError("Нужна HTTPS-ссылка с giphy.com")
    parts = url.path.strip("/").split("/")
    if parts[0] in ("gifs", "stickers") and len(parts) == 2:
        code = parts[-1].split("-")[-1]
    elif parts[0] == "media" and len(parts) >= 3:
        code = parts[-2]
    elif parts[0] == "embed" and len(parts) == 2:
        code = parts[-1]
    else:
        raise ValueError("Скопируйте ссылку на отдельную GIF")
    if not re.fullmatch("[a-zA-Z0-9]{4,80}", code):
        raise ValueError("Не удалось определить ID")
    return f"https://media.giphy.com/media/{code}/giphy.gif"


def download(link, folder):
    url = media_url(link)
    with urllib.request.urlopen(url, timeout=15) as response:
        data = response.read(40 * 1024 * 1024 + 1)
    if len(data) > 40 * 1024 * 1024 or not data.startswith((b"GIF87a", b"GIF89a")):
        raise ValueError("GIF недоступна или превышает 40 МБ")
    with tempfile.NamedTemporaryFile(
        dir=folder, prefix="GIPHY-", suffix=".gif", delete=False
    ) as file:
        file.write(data)
        return Path(file.name)
