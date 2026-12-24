"""Optional live HTTP integration check using a dedicated temporary test database.

Run: python manage.py test shop.tests.livecheck --noinput -v 2
Django starts a real HTTP server on loopback and destroys the test DB afterwards.
"""
from http.cookiejar import CookieJar
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPCookieProcessor
from django.test import LiveServerTestCase
from django.urls import reverse
from shop.models import Product, Purchase


class TokenParser(HTMLParser):
    token = ""
    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "input" and values.get("name") == "csrfmiddlewaretoken":
            self.token = values["value"]


class RealHttpCheck(LiveServerTestCase):
    def test_purchase_through_http_then_reject_stale_form(self):
        product = Product.objects.create(name="Контрольный образец", price=1000, stock=1)
        browser = build_opener(HTTPCookieProcessor(CookieJar()))
        catalog = self.live_server_url + reverse("index")
        path = reverse("buy", args=[product.pk])
        url = self.live_server_url + path
        with browser.open(catalog, timeout=8) as response:
            self.assertEqual(response.status, 200)
            self.assertIn(path, response.read().decode())
        with browser.open(url, timeout=8) as response:
            self.assertEqual(response.status, 200)
            parser = TokenParser()
            parser.feed(response.read().decode())
            self.assertTrue(parser.token)
        data = urlencode({"csrfmiddlewaretoken": parser.token, "person": "Проверка", "address": "Демо"}).encode()
        with browser.open(url, data, timeout=8) as response:
            self.assertEqual(response.status, 200)  # urllib followed the redirect
            self.assertEqual(response.geturl(), catalog)
            page = response.read().decode()
            self.assertIn("Покупка оформлена", page)
            self.assertNotIn(path, page)
        with self.assertRaises(HTTPError) as failure:
            browser.open(url, data, timeout=8)
        try:
            self.assertEqual(failure.exception.code, 409)
            self.assertIn("Товар закончился", failure.exception.read().decode())
        finally:
            failure.exception.close()
        product.refresh_from_db()
        self.assertEqual((product.stock, Purchase.objects.filter(product=product).count()), (0, 1))
