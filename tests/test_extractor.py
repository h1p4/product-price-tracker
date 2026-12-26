import unittest
from decimal import Decimal

from extractor import ExtractionError, extract_price, parse_amount


def json_ld(body):
    return f'<script type="application/ld+json">{body}</script>'


class ParseAmountTests(unittest.TestCase):
    def test_formats(self):
        cases = {
            "1.299,99 €": "1299.99", "$1,299.99": "1299.99", "1 299,00": "1299.00",
            "1\u00a0299,00": "1299.00", "1'299.50": "1299.50", "19,9": "19.9",
            "1.299": "1299", "1,234,567": "1234567", "0.125": "0.125", "42": "42",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_amount(text), Decimal(expected))

    def test_without_number(self):
        with self.assertRaises(ExtractionError):
            parse_amount("Agotado")


class ExtractPriceTests(unittest.TestCase):
    def check(self, html, amount, currency, source, pattern=None):
        self.assertEqual(extract_price(html, pattern), (Decimal(amount), currency, source))

    def test_json_ld_product(self):
        self.check(json_ld('{"@type":"Product","offers":{"@type":"Offer",'
                           '"price":"19.99","priceCurrency":"EUR"}}'),
                   "19.99", "EUR", "json-ld")

    def test_json_ld_graph_and_aggregate_offer(self):
        self.check(json_ld('{"@graph":[{"@type":"WebPage"},{"@type":["Product"],"offers":'
                           '{"@type":"AggregateOffer","lowPrice":10.5,"priceCurrency":"USD"}}]}'),
                   "10.5", "USD", "json-ld")

    def test_product_offer_wins_over_other_offers(self):
        self.check(json_ld('[{"@type":"Offer","price":"1"},{"@type":"Product",'
                           '"offers":[{"@type":"Offer","price":"2","priceCurrency":"EUR"}]}]'),
                   "2", "EUR", "json-ld")

    def test_price_specification(self):
        self.check(json_ld('{"@type":"Product","offers":{"@type":"Offer","priceSpecification":'
                           '{"price":7,"priceCurrency":"GBP"}}}'), "7", "GBP", "json-ld")

    def test_broken_json_ld_falls_back_to_meta(self):
        self.check(json_ld("{oops") +
                   '<meta property="product:price:amount" content="5.00">'
                   '<meta property="product:price:currency" content="EUR">',
                   "5.00", "EUR", "meta")

    def test_microdata_content(self):
        self.check('<meta itemprop="priceCurrency" content="USD">'
                   '<span itemprop="price" content="1.299">x</span>',
                   "1.299", "USD", "microdata")

    def test_microdata_text(self):
        self.check('<p itemprop="price"><b>1.299</b>,50 &euro;</p>',
                   "1299.50", "EUR", "microdata")

    def test_custom_pattern(self):
        self.check('<div class="now">24,90 €</div>', "24.90", "EUR", "regex",
                   r'class="now">([^<]+)')

    def test_pattern_without_match(self):
        with self.assertRaises(ExtractionError):
            extract_price("<p>nada</p>", r"precio: (\d+)")

    def test_no_price(self):
        with self.assertRaises(ExtractionError):
            extract_price("<p>Envío gratis desde 30</p>")


if __name__ == "__main__":
    unittest.main()
