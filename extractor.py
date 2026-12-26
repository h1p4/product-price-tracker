"""Extract a product price from HTML using only the standard library."""

import json
import re
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Any, Iterator, NamedTuple, Optional

SYMBOLS = {"€": "EUR", "£": "GBP", "$": "USD", "¥": "JPY"}
PRICE_META = ("product:price:amount", "og:price:amount")
CURRENCY_META = ("product:price:currency", "og:price:currency")
NUMBER_RE = re.compile(r"\d(?:[\d.,'’\s]*\d)?")


class ExtractionError(Exception):
    """No usable price was found."""


class Price(NamedTuple):
    amount: Decimal
    currency: str
    source: str


def parse_amount(value: Any) -> Decimal:
    """Parse a price such as '1.299,99 €', '$1,299.99' or 1299.99.

    A lone separator followed by exactly three digits ('1.299') is read as a
    thousands separator. Machine-readable values should use parse_structured.
    """
    match = NUMBER_RE.search(str(value))
    if not match:
        raise ExtractionError(f"no hay ningún número en {str(value)[:60]!r}")
    text = re.sub(r"[\s'’]", "", match.group())
    last_dot, last_comma = text.rfind("."), text.rfind(",")
    if last_dot >= 0 and last_comma >= 0:
        decimal_sep = "." if last_dot > last_comma else ","
        thousands_sep = "," if decimal_sep == "." else "."
        text = text.replace(thousands_sep, "").replace(decimal_sep, ".")
    else:
        sep = "." if last_dot >= 0 else ","
        parts = text.split(sep)
        is_thousands = len(parts) > 2 or (
            len(parts) == 2 and len(parts[1]) == 3 and parts[0] != "0"
        )
        text = "".join(parts) if is_thousands else ".".join(parts)
    try:
        return Decimal(text)
    except InvalidOperation:
        raise ExtractionError(f"precio no válido: {match.group()!r}") from None


def parse_structured(value: Any) -> Decimal:
    """Parse a machine-readable price, where a dot is always the decimal mark."""
    text = str(value).strip()
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return Decimal(text)
    return parse_amount(text)


def detect_currency(text: str) -> str:
    for symbol, code in SYMBOLS.items():
        if symbol in text:
            return code
    match = re.search(r"\b(EUR|USD|GBP|JPY|CHF|MXN|ARS|CLP|COP|PEN|BRL)\b", text)
    return match.group() if match else ""


class _PageParser(HTMLParser):
    """Collect JSON-LD blocks, meta tags and itemprop price/currency values."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.json_ld = []
        self.meta = {}
        self.itemprops = {}
        self._json_buffer = None
        self._itemprop = None  # (name, tag, text parts)

    def handle_starttag(self, tag, attrs):
        attributes = {key: value or "" for key, value in attrs}
        if tag == "script":
            if attributes.get("type", "").strip().lower() == "application/ld+json":
                self._json_buffer = []
            return
        if tag == "meta":
            name = (attributes.get("property") or attributes.get("name", "")).lower()
            if name and "content" in attributes:
                self.meta.setdefault(name, attributes["content"])
        for prop in attributes.get("itemprop", "").split():
            if prop not in ("price", "priceCurrency"):
                continue
            if "content" in attributes:
                self.itemprops.setdefault(prop, (attributes["content"], True))
            elif self._itemprop is None and tag != "meta":
                self._itemprop = (prop, tag, [])

    def handle_data(self, data):
        if self._json_buffer is not None:
            self._json_buffer.append(data)
        elif self._itemprop is not None:
            self._itemprop[2].append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._json_buffer is not None:
            self.json_ld.append("".join(self._json_buffer))
            self._json_buffer = None
        elif self._itemprop is not None and tag == self._itemprop[1]:
            name, _, parts = self._itemprop
            text = "".join(parts).strip()
            if text:
                self.itemprops.setdefault(name, (text, False))
            self._itemprop = None


def _walk(node: Any) -> Iterator[dict]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _has_type(node: dict, *names: str) -> bool:
    types = node.get("@type", [])
    types = types if isinstance(types, list) else [types]
    return any(str(item).rsplit("/", 1)[-1] in names for item in types)


def _from_json_ld(blocks) -> Optional[Price]:
    for block in blocks:
        try:
            data = json.loads(block)
        except (ValueError, RecursionError):
            continue
        # Offers inside a Product win over unrelated offers on the page.
        products = [n for n in _walk(data) if _has_type(n, "Product", "ProductGroup")]
        for root in products + [data]:
            for node in _walk(root):
                if not _has_type(node, "Offer", "AggregateOffer"):
                    continue
                for candidate in _walk(node):
                    raw = candidate.get("price", candidate.get("lowPrice"))
                    if not isinstance(raw, (str, int, float)):
                        continue
                    try:
                        amount = parse_structured(raw)
                    except ExtractionError:
                        continue
                    currency = candidate.get("priceCurrency") or node.get("priceCurrency")
                    return Price(amount, str(currency or detect_currency(str(raw))), "json-ld")
    return None


def _from_meta(meta) -> Optional[Price]:
    for name in PRICE_META:
        if name in meta:
            try:
                amount = parse_structured(meta[name])
            except ExtractionError:
                continue
            currency = next((meta[key] for key in CURRENCY_META if meta.get(key)), "")
            return Price(amount, currency or detect_currency(meta[name]), "meta")
    return None


def _from_microdata(itemprops) -> Optional[Price]:
    if "price" not in itemprops:
        return None
    text, structured = itemprops["price"]
    try:
        amount = parse_structured(text) if structured else parse_amount(text)
    except ExtractionError:
        return None
    currency = itemprops.get("priceCurrency", ("", True))[0]
    return Price(amount, currency or detect_currency(text), "microdata")


def extract_price(html: str, pattern: Optional[str] = None) -> Price:
    """Return the page price; a custom regex takes over automatic detection."""
    if pattern:
        match = re.search(pattern, html, re.DOTALL)
        if not match:
            raise ExtractionError("la expresión regular no coincide con la página")
        text = match.group(1) if match.re.groups else match.group()
        return Price(parse_amount(text or ""), detect_currency(match.group()), "regex")
    parser = _PageParser()
    parser.feed(html)
    parser.close()
    price = (
        _from_json_ld(parser.json_ld)
        or _from_meta(parser.meta)
        or _from_microdata(parser.itemprops)
    )
    if price is None:
        raise ExtractionError("no se encontró ningún precio; prueba con --pattern")
    return price
