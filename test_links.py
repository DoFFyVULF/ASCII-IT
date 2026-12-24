import unittest
from unittest.mock import patch

from engine import RAMPS, atlas
from links import looks_like_link, media_url, validate


class LinkTests(unittest.TestCase):
    def test_tenor(self):
        image = "https://media1.tenor.com/m/abcdef/car.gif"
        self.assertTrue(looks_like_link(image))
        self.assertEqual(media_url(image), image)
        html = f'<meta content="{image}" property="og:image">'.encode()
        with patch("links.fetch", return_value=html):
            self.assertEqual(media_url("tenor.com/ru/view/car-gif-12345"), image)
        with patch(
            "links.fetch",
            return_value=b'<meta property="og:image" content="https://example.net/image.gif">',
        ):
            with self.assertRaises(ValueError):
                media_url("tenor.com/view/car-gif-12345")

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
