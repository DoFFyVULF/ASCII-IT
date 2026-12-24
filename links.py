"""Import individual GIPHY and Tenor GIFs without a search service."""

import re
import tempfile
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

HOSTS = (
    r"(?:(?:www|i|media\d*)\.)?giphy\.com|(?:(?:www|media\d*|c)\.)?tenor\.com|gph\.is"
)


def validate(url):
    p = urlsplit(url)
    if (
        p.scheme != "https"
        or not re.fullmatch(HOSTS, p.hostname or "")
        or p.username is not None
        or p.port is not None
    ):
        raise ValueError("Paste a GIPHY or Tenor link")
    return p


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, mb=40):
    validate(url)
    limit = mb * 1024 * 1024
    with urllib.request.build_opener(Redirect).open(url, timeout=15) as res:
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Download too large")
    return data


def looks_like_link(text):
    return bool(re.match(r"^(?:https?://)?(?:" + HOSTS + r")/", text.strip(), re.I))


class TenorImage(HTMLParser):
    image = None

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if tag == "meta" and props.get("property") == "og:image":
            self.image = props.get("content")


def normalize(link):
    link = link.strip()
    if "://" not in link:
        link = "https://" + link
    if link.lower().startswith("http://"):
        link = "https://" + link[7:]
    return link


def media_url(link):
    link = normalize(link)
    url = validate(link)
    if url.hostname == "gph.is":
        with urllib.request.build_opener(Redirect).open(link, timeout=12) as res:
            link = res.geturl()
        url = validate(link)
    if url.hostname.endswith("tenor.com"):
        if url.hostname not in (
            "tenor.com",
            "www.tenor.com",
        ) or url.path.lower().endswith(".gif"):
            return link
        parser = TenorImage()
        parser.feed(fetch(link, 4).decode("utf8", "replace"))
        if not parser.image or not validate(parser.image).hostname.endswith(
            ".tenor.com"
        ):
            raise ValueError("No GIF found on this Tenor page")
        return parser.image
    parts = url.path.strip("/").split("/")
    if parts[0] in ("gifs", "stickers", "embed") and len(parts) == 2:
        code = parts[-1].split("-")[-1]
    elif parts[0] == "media" and len(parts) >= 3:
        code = parts[-2]
    elif len(parts) == 1 and url.hostname == "i.giphy.com":
        code = parts[0].split(".")[0]
    else:
        raise ValueError("Paste a link to a single GIF")
    if not re.fullmatch("[a-zA-Z0-9]{4,80}", code):
        raise ValueError("Invalid GIF ID")
    return f"https://media.giphy.com/media/{code}/giphy.gif"


def download(link, folder):
    url = media_url(link)
    data = fetch(url)
    if not data.startswith((b"GIF87a", b"GIF89a")):
        raise ValueError("GIF unavailable")
    prefix = "Tenor-" if urlsplit(url).hostname.endswith("tenor.com") else "GIPHY-"
    with tempfile.NamedTemporaryFile(
        dir=folder, prefix=prefix, suffix=".gif", delete=False
    ) as file:
        file.write(data)
        return Path(file.name)
