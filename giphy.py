"""Client-side GIPHY search. Only parse JSON, never execute page scripts."""

import json
import os
import re
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

PAGE = 9


@dataclass(frozen=True)
class Gif:
    title: str
    preview: str
    url: str


def validate(url):
    p = urlsplit(url)
    if (
        p.scheme != "https"
        or not re.fullmatch(
            r"(?:(?:www|i|media\d*|api)\.)?giphy\.com", p.hostname or ""
        )
        or p.username
        or p.port
    ):
        raise ValueError("Нужна HTTPS-ссылка с giphy.com")
    return p


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, mb=4):
    validate(url)
    limit = mb * 1024 * 1024
    with urllib.request.build_opener(Redirect).open(url, timeout=12) as res:
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Файл превышает {mb} МБ")
    return data


def looks_like_link(text):
    return bool(
        re.match(
            r"(?i)^(?:https?://|(?:[a-z0-9]+\.)?giphy\.com/|gph\.is/)", text.strip()
        )
    )


def normalize(link):
    link = link.strip()
    if "://" not in link:
        link = "https://" + link
    if link.lower().startswith("http://"):
        link = "https://" + link[7:]
    return link


def media_url(link):
    url = validate(normalize(link))
    parts = url.path.strip("/").split("/")
    if parts[0] in ("gifs", "stickers") and len(parts) == 2:
        code = parts[-1].split("-")[-1]
    elif parts[0] == "media" and len(parts) >= 3:
        code = parts[-2]
    elif len(parts) == 1 and url.hostname == "i.giphy.com":
        code = parts[0].split(".")[0]
    elif parts[0] == "embed" and len(parts) == 2:
        code = parts[-1]
    else:
        raise ValueError("Скопируйте ссылку на отдельную GIF")
    if not re.fullmatch("[a-zA-Z0-9]{4,80}", code):
        raise ValueError("Не удалось определить ID")
    return f"https://media.giphy.com/media/{code}/giphy.gif"


def download(link, folder):
    if isinstance(link, Gif):
        url = link.url
    else:
        link = normalize(link)
        if re.fullmatch(r"https://gph\.is/(?:g/)?[a-zA-Z0-9]+(?:\?[^\s]*)?", link):
            with urllib.request.build_opener(Redirect).open(
                link, timeout=12
            ) as response:
                link = response.geturl()
        url = media_url(link)
    data = fetch(url, 40)
    if not data.startswith((b"GIF87a", b"GIF89a")):
        raise ValueError("GIF недоступна")
    with tempfile.NamedTemporaryFile(
        dir=folder, prefix="GIPHY-", suffix=".gif", delete=False
    ) as file:
        file.write(data)
        return Path(file.name)


def public_results(html):
    # The public search page serializes its first set of GIFs in JSON chunks.
    chunks = []
    for raw in re.findall(r"self\.__next_f\.push\((.*?)\)</script>", html, re.S):
        try:
            part = json.loads(raw)
        except ValueError:
            continue
        if isinstance(part, list) and len(part) > 1 and isinstance(part[1], str):
            chunks.append(part[1])
    payload = "".join(chunks)
    marker = '"initialGifs":'
    if marker in payload:
        return json.JSONDecoder().raw_decode(payload.split(marker, 1)[1].lstrip())[0]
    # Some layouts only expose structured image metadata.
    for block in re.findall(
        r'<script type="application/ld\+json">(.*?)</script>', html, re.S
    ):
        images = json.loads(block).get("image", [])
        if isinstance(images, list) and images:
            items = []
            for im in images:
                url = media_url(im["contentUrl"])
                items.append(
                    {
                        "title": im.get("name"),
                        "images": {
                            "original": {"url": url},
                            "fixed_width_small": {
                                "url": url.replace("/giphy.gif", "/100w.gif")
                            },
                        },
                    }
                )
            return items
    raise ValueError("Не удалось прочитать выдачу GIPHY")


def search(query, page=0):
    key = os.getenv("GIPHY_API_KEY", "").strip()
    if key:
        params = dict(
            api_key=key, limit=PAGE, offset=page * PAGE, rating="pg-13", lang="ru"
        )
        if query:
            params["q"] = query
        endpoint = "search" if query else "trending"
        reply = json.loads(
            fetch("https://api.giphy.com/v1/gifs/" + endpoint + "?" + urlencode(params))
        )
        items = reply["data"]
        total = reply["pagination"]["total_count"]
    else:
        slug = quote("-".join((query or "trending").split()), safe="")
        items = public_results(fetch("https://giphy.com/search/" + slug).decode())
        total = len(items)
    results = []
    for entry in items:
        imgs = entry["images"]
        thumb = next(
            (
                imgs[x]["url"]
                for x in ("preview_gif", "fixed_width_small", "fixed_width", "original")
                if imgs.get(x, {}).get("url")
            ),
            None,
        )
        results.append(
            Gif(entry.get("title") or "GIPHY", thumb, imgs["original"]["url"])
        )
    return results, total
