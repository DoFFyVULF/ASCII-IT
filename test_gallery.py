import json
import os
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from engine import RAMPS, atlas
from giphy import PAGE, looks_like_link, media_url, public_results, search, validate


class GalleryTests(unittest.TestCase):
    def setUp(self):
        self.items = [
            {
                "title": "Test",
                "images": {
                    "preview_gif": {
                        "url": "https://media3.giphy.com/media/abcd/preview.gif"
                    },
                    "original": {
                        "url": "https://media3.giphy.com/media/abcd/giphy.gif?x=5"
                    },
                },
            }
        ]

    def test_public_page(self):
        body = json.dumps({"initialGifs": self.items}, separators=(",", ":"))
        html = "".join(
            "<script>self.__next_f.push(" + json.dumps([1, x]) + ")</script>"
            for x in [body[:18], body[18:]]
        )
        self.assertEqual(public_results(html), self.items)
        with (
            patch.dict(os.environ, GIPHY_API_KEY=""),
            patch("giphy.fetch", return_value=html.encode()),
        ):
            results, total = search("кот")
            self.assertEqual(total, 1)
            self.assertEqual(results[0].url, self.items[0]["images"]["original"]["url"])

    def test_api_pagination(self):
        data = json.dumps(
            {"data": self.items, "pagination": {"total_count": 11}}
        ).encode()
        with (
            patch.dict(os.environ, GIPHY_API_KEY="example"),
            patch("giphy.fetch", return_value=data) as get,
        ):
            results, total = search("a & b", 1)
            params = parse_qs(urlsplit(get.call_args.args[0]).query)
            self.assertEqual(params["offset"], [str(PAGE)])
            self.assertEqual(params["q"], ["a & b"])
            self.assertEqual(len(results), 1)
            self.assertEqual(total, 11)

    def test_link_or_query(self):
        self.assertFalse(looks_like_link("formula 1"))
        for link in [
            "giphy.com/gifs/very-long-name-3ohc0Sm6Sg84NphJCM?utm_source=clipboard",
            "https://media3.giphy.com/media/v1.abc/3ohc0Sm6Sg84NphJCM/200w.webp",
            "https://i.giphy.com/3ohc0Sm6Sg84NphJCM.gif",
            "https://giphy.com/embed/3ohc0Sm6Sg84NphJCM",
        ]:
            self.assertTrue(looks_like_link(link))
            self.assertEqual(
                media_url(link),
                "https://media.giphy.com/media/3ohc0Sm6Sg84NphJCM/giphy.gif",
            )
        with self.assertRaises(ValueError):
            media_url("https://giphy.com.example.org/gifs/abcd")

    def test_external_media(self):
        for url in (
            "https://giphy.com.example.net",
            "https://giphy.com@elsewhere.org",
            "http://media.giphy.com",
        ):
            with self.assertRaises(ValueError):
                validate(url)

    def test_presets(self):
        self.assertEqual(len(set(RAMPS)), 20)
        chars = "".join(sorted(set("".join(RAMPS)) - {" "}))
        for w in range(5, 34):
            for char, mask in zip(chars, atlas(chars, w, round(w / 0.72))):
                self.assertTrue(mask.any(), (char, w))
