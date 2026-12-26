import io
import unittest
import urllib.error
import urllib.request
from email.message import Message
from unittest import mock

from fetcher import FetchError, PoliteFetcher

SHOP = "https://shop.example.com"


class FakeResponse(io.BytesIO):
    def __init__(self, body, content_type="text/html; charset=utf-8"):
        super().__init__(body)
        self.headers = Message()
        self.headers["Content-Type"] = content_type


class PoliteFetcherTests(unittest.TestCase):
    """Every request is answered from a dict: the network is never used."""

    def setUp(self):
        self.now = 0.0
        self.sleeps = []
        self.requested = []
        self.pages = {}
        self.fetcher = PoliteFetcher(delay=5, sleep=self.sleep, clock=lambda: self.now)
        patcher = mock.patch.object(self.fetcher, "_open", side_effect=self.open)
        patcher.start()
        self.addCleanup(patcher.stop)

    def sleep(self, duration):
        self.sleeps.append(duration)
        self.now += duration

    def open(self, _opener, url):
        self.requested.append(url)
        page = self.pages.get(url, 404)
        if isinstance(page, int):
            raise urllib.error.HTTPError(url, page, "error", Message(), io.BytesIO())
        if isinstance(page, Exception):
            raise page
        return FakeResponse(page)

    def test_fetch_without_robots(self):
        self.pages[SHOP + "/a"] = "precio €".encode()
        self.assertEqual(self.fetcher.fetch(SHOP + "/a"), "precio €")

    def test_robots_disallow(self):
        self.pages[SHOP + "/robots.txt"] = b"User-agent: *\nDisallow: /private"
        self.pages[SHOP + "/private/a"] = b"x"
        with self.assertRaisesRegex(FetchError, "robots.txt no permite"):
            self.fetcher.fetch(SHOP + "/private/a")
        self.assertNotIn(SHOP + "/private/a", self.requested)

    def test_unavailable_robots_blocks(self):
        for failure in (500, 403, OSError("caído")):
            with self.subTest(failure=failure):
                self.pages[SHOP + "/robots.txt"] = failure
                with self.assertRaises(FetchError):
                    self.fetcher.fetch(SHOP + "/a")
        self.assertNotIn(SHOP + "/a", self.requested)

    def test_delay_only_for_same_host_and_robots_cached(self):
        for url in (SHOP + "/a", SHOP + "/b", "https://other.example.com/a"):
            self.pages[url] = b"x"
            self.fetcher.fetch(url)
        self.assertEqual(self.sleeps, [5])
        self.assertEqual(self.requested.count(SHOP + "/robots.txt"), 1)

    def test_crawl_delay_is_honoured(self):
        self.pages[SHOP + "/robots.txt"] = b"User-agent: *\nCrawl-delay: 20\nDisallow:"
        self.pages[SHOP + "/a"] = b"x"
        self.fetcher.fetch(SHOP + "/a")
        self.fetcher.fetch(SHOP + "/a")
        self.assertEqual(self.sleeps, [20])

    def test_redirect_target_is_checked(self):
        self.pages[SHOP + "/robots.txt"] = b"User-agent: *\nDisallow: /private"
        guard = next(handler for handler in self.fetcher._page_opener.handlers
                     if isinstance(handler, urllib.request.HTTPRedirectHandler))
        request = urllib.request.Request(SHOP + "/a")
        with self.assertRaises(FetchError):
            guard.redirect_request(request, None, 302, "", Message(), SHOP + "/private/b")
        redirected = guard.redirect_request(request, None, 302, "", Message(), SHOP + "/b")
        self.assertEqual(redirected.full_url, SHOP + "/b")

    def test_http_error(self):
        with self.assertRaisesRegex(FetchError, "HTTP 404"):
            self.fetcher.fetch(SHOP + "/missing")

    def test_minimum_delay(self):
        self.assertEqual(PoliteFetcher(delay=0).delay, 1.0)

    def test_invalid_urls(self):
        for url in ("file:///etc/hosts", "shop.example.com", "https://", "http://[bad"):
            with self.subTest(url=url), self.assertRaises(FetchError):
                self.fetcher.fetch(url)


if __name__ == "__main__":
    unittest.main()
