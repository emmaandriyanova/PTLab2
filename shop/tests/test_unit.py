from unittest.mock import patch

from django.test import SimpleTestCase
from shop.forms import PurchaseForm
from shop.services import OutOfStock, purchase_one


class PurchaseFormTests(SimpleTestCase):
    def test_strips_whitespace(self):
        form = PurchaseForm({"person": "  Мария ", "address": "  Учебная, 1 "})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data, {"person": "Мария", "address": "Учебная, 1"})

    def test_both_fields_required(self):
        form = PurchaseForm({})
        self.assertFalse(form.is_valid())
        self.assertEqual(set(form.errors), {"person", "address"})

    def test_spaces_are_not_a_name(self):
        self.assertFalse(PurchaseForm({"person": "   ", "address": "A"}).is_valid())

    def test_limit_is_inclusive(self):
        self.assertTrue(PurchaseForm({"person": "X"*200, "address": "Y"*200}).is_valid())

    def test_limits(self):
        for field in ("person", "address"):
            with self.subTest(field=field):
                self.assertIn(field, PurchaseForm({"person":"X","address":"A",field:"Y"*201}).errors)


class BusinessRuleTests(SimpleTestCase):
    # Isolate the service decision; actual transaction is tested against PostgreSQL.
    @patch("shop.services.Purchase.objects.create")
    @patch("shop.services.Product.objects.filter")
    def test_no_row_updated_means_no_purchase(self, filter_product, create):
        filter_product.return_value.update.return_value = 0
        with self.assertRaises(OutOfStock):
            purchase_one.__wrapped__(4, person="А", address="Б")
        filter_product.assert_called_once_with(pk=4, stock__gt=0)
        create.assert_not_called()

    @patch("shop.services.Purchase.objects.create")
    @patch("shop.services.Product.objects.filter")
    def test_updated_row_authorizes_one_purchase(self, filter_product, create):
        filter_product.return_value.update.return_value = 1
        result = purchase_one.__wrapped__(2, person="А", address="Б")
        create.assert_called_once_with(product_id=2, person="А", address="Б")
        self.assertIs(result, create.return_value)
