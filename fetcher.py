"""Polite HTTP client: honours robots.txt and spaces out requests per host."""

import http.client
import time
import urllib.error
import urllib.request
from typing import Callable, Dict
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

USER_AGENT = "product-price-tracker/1.0"
MAX_BYTES = 5 * 1024 * 1024
MIN_DELAY = 1.0


class FetchError(Exception):
    """The page could not be downloaded, or must not be."""


def validate_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        valid = False
    if not valid:
        raise FetchError(f"URL no válida (se espera http o https): {url}")
    return url


class PoliteFetcher:
    def __init__(
        self,
        delay: float = 5.0,
        timeout: float = 15.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.delay = max(delay, MIN_DELAY)
        self.timeout = timeout
        self._sleep = sleep
        self._clock = clock
        self._robots: Dict[str, RobotFileParser] = {}
        self._last_request: Dict[str, float] = {}

        fetcher = self

        class RedirectGuard(urllib.request.HTTPRedirectHandler):
            """Apply robots.txt and the delay to redirect targets too."""

            def redirect_request(self, req, fp, code, msg, headers, newurl):
                validate_url(newurl)
                fetcher._prepare(newurl)
                return super().redirect_request(req, fp, code, msg, headers, newurl)

        self._page_opener = urllib.request.build_opener(RedirectGuard())
        self._robots_opener = urllib.request.build_opener()

    def fetch(self, url: str) -> str:
        """Download a page as text."""
        validate_url(url)
        self._prepare(url)
        try:
            with self._open(self._page_opener, url) as response:
                body = response.read(MAX_BYTES + 1)
                charset = response.headers.get_content_charset() or "utf-8"
        except urllib.error.HTTPError as error:
            error.close()
            raise FetchError(f"el servidor respondió HTTP {error.code}") from error
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise FetchError(f"no se pudo descargar la página: {error}") from error
        if len(body) > MAX_BYTES:
            raise FetchError("la página supera el tamaño máximo de 5 MB")
        try:
            return body.decode(charset, errors="replace")
        except LookupError:
            return body.decode("utf-8", errors="replace")

    def _open(self, opener, url: str):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        return opener.open(request, timeout=self.timeout)

    def _prepare(self, url: str) -> None:
        """Check robots.txt, then wait for this host's turn."""
        host = urlsplit(url).netloc
        robots = self._get_robots(url)
        if not robots.can_fetch(USER_AGENT, url):
            raise FetchError("robots.txt no permite acceder a esta página")
        delay = max(self.delay, float(robots.crawl_delay(USER_AGENT) or 0))
        if host in self._last_request:
            remaining = delay - (self._clock() - self._last_request[host])
            if remaining > 0:
                self._sleep(remaining)
        self._last_request[host] = self._clock()

    def _get_robots(self, url: str) -> RobotFileParser:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            parser = RobotFileParser()
            try:
                with self._open(self._robots_opener, origin + "/robots.txt") as response:
                    text = response.read(MAX_BYTES).decode("utf-8", errors="replace")
                parser.parse(text.splitlines())
            except urllib.error.HTTPError as error:
                error.close()
                # Missing file means no rules; anything else is treated as a no.
                if error.code in (404, 410):
                    parser.parse([])
                else:
                    raise FetchError(
                        f"no se pudo comprobar robots.txt (HTTP {error.code})"
                    ) from error
            except (OSError, ValueError, http.client.HTTPException) as error:
                raise FetchError(f"no se pudo comprobar robots.txt: {error}") from error
            self._robots[origin] = parser
        return self._robots[origin]
