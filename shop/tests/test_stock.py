from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.db import IntegrityError, close_old_connections, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from shop.models import Product, Purchase
from shop.services import OutOfStock, purchase_one


class StockTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(name="Перо", price=12000, stock=2)

    def test_purchase_reduces_exactly_one(self):
        purchase = purchase_one(self.product.pk, person="А", address="Б")
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 1)
        self.assertEqual((purchase.product_id, purchase.person, purchase.address),
                         (self.product.pk, "А", "Б"))

    def test_zero_refuses_with_no_new_purchase(self):
        Product.objects.filter(pk=self.product.pk).update(stock=0)
        with self.assertRaises(OutOfStock):
            purchase_one(self.product.pk, person="А", address="Б")
        self.assertFalse(Purchase.objects.exists())

    def test_two_units_allow_only_two_purchases(self):
        for _ in range(2):
            purchase_one(self.product.pk, person="А", address="Б")
        with self.assertRaises(OutOfStock):
            purchase_one(self.product.pk, person="А", address="Б")
        self.product.refresh_from_db()
        self.assertEqual((self.product.stock, Purchase.objects.count()), (0, 2))

    def test_rollback_when_record_insert_fails(self):
        with patch("shop.services.Purchase.objects.create", side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                purchase_one(self.product.pk, person="А", address="Б")
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 2)
        self.assertFalse(Purchase.objects.exists())

    def test_database_rejects_negative_stock(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.filter(pk=self.product.pk).update(stock=-1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 2)

    def test_new_product_empty_by_default(self):
        self.assertEqual(Product.objects.create(name="Часы", price=500).stock, 0)
        self.assertEqual(str(self.product), "Перо")


class ShopWebTests(TestCase):
    fixtures = ["products.yaml"]

    def setUp(self):
        self.form = {"person": "Учебный покупатель", "address": "Учебный адрес"}
        self.buy = reverse("buy", args=[2])

    def test_catalog_lists_fixture_and_hides_sold_out_link(self):
        response = self.client.get(reverse("index"))
        self.assertContains(response, "Шёлковый платок")
        self.assertContains(response, "Нет в наличии")
        self.assertContains(response, self.buy)
        self.assertNotContains(response, reverse("buy", args=[3]))

    def test_empty_catalog(self):
        Product.objects.all().delete()
        self.assertContains(self.client.get(reverse("index")), "Каталог пока пуст")

    def test_get_only_displays_form(self):
        self.assertContains(self.client.get(self.buy), "Подтвердить покупку")
        self.assertEqual(Product.objects.get(pk=2).stock, 1)
        self.assertFalse(Purchase.objects.exists())

    def test_success_redirect_and_refresh(self):
        response = self.client.post(self.buy, self.form, follow=True)
        self.assertRedirects(response, reverse("index"))
        self.assertContains(response, "Покупка оформлена")
        self.client.get(reverse("index"))
        self.assertEqual(Purchase.objects.count(), 1)
        self.assertEqual(Product.objects.get(pk=2).stock, 0)

    def test_stale_form_cannot_purchase_again(self):
        self.client.get(self.buy)
        self.client.post(self.buy, self.form)
        response = self.client.post(self.buy, self.form)
        self.assertContains(response, "Товар закончился", status_code=409)
        self.assertEqual(Purchase.objects.count(), 1)

    def test_invalid_form_does_not_change_stock(self):
        response = self.client.post(self.buy, {"person": " ", "address": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.context["form"].errors), {"person", "address"})
        self.assertEqual(Product.objects.get(pk=2).stock, 1)
        self.assertFalse(Purchase.objects.exists())

    def test_sold_out_direct_get_has_no_submit(self):
        response = self.client.get(reverse("buy", args=[3]))
        self.assertContains(response, "Нет в наличии")
        self.assertNotContains(response, 'type="submit"')

    def test_url_selects_product_not_extra_form_field(self):
        self.client.post(self.buy, {**self.form, "product": "1"})
        self.assertEqual(Purchase.objects.get().product_id, 2)
        self.assertEqual(Product.objects.get(pk=1).stock, 3)

    def test_missing_product_returns_404_for_get_and_post(self):
        url = reverse("buy", args=[9999])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, self.form).status_code, 404)

    def test_csrf_required_for_purchase(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(self.buy, self.form).status_code, 403)
        self.assertFalse(Purchase.objects.exists())
        client.get(self.buy)
        token = client.cookies["csrftoken"].value
        response = client.post(self.buy, {**self.form,"csrfmiddlewaretoken":token})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Purchase.objects.count(), 1)

    def test_catalog_does_not_accept_post(self):
        self.assertEqual(self.client.post(reverse("index")).status_code, 405)


class ConcurrentSaleTests(TransactionTestCase):
    def test_two_buyers_one_last_unit(self):
        product = Product.objects.create(name="Медальон", price=40000, stock=1)
        gate = Barrier(2, timeout=10)
        def buy(person):
            close_old_connections()
            try:
                gate.wait()
                try:
                    purchase_one(product.pk, person=person, address="Демо")
                    return "куплено"
                except OutOfStock:
                    return "закончился"
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(buy, ["Первый", "Второй"]))
        product.refresh_from_db()
        self.assertCountEqual(result, ["куплено", "закончился"])
        self.assertEqual((product.stock, Purchase.objects.count()), (0, 1))
