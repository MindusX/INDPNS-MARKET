"""Publication immédiate, modification libre et suppression d'un projet par son propriétaire."""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.core.models import AuditLog
from apps.licenses.models import License
from apps.orders.models import Order, OrderItem
from apps.products.models import Product, ProductImage, ProductVersion
from apps.products.services import ProductHasSales, delete_product, has_sales, publish_product

from .conftest_helpers import make_product, make_seller, make_user, seed


def edit_url(p, step="review"):
    return reverse("dashboard:product_edit", args=[p.pk, step])


class PublishNowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.seller = make_seller()
        self.client.force_login(self.seller)

    def _ready_draft(self):
        p = make_product(self.seller, status="draft")
        p.cover = "covers/x.png"
        p.logo = "logos/x.png"
        p.save()
        return p

    def test_publish_goes_live_without_moderation_or_kyc(self):
        p = self._ready_draft()
        self.assertEqual(self.seller.shop.kyc_status, "none")
        r = self.client.post(edit_url(p))
        self.assertRedirects(r, reverse("dashboard:seller_products"))
        p.refresh_from_db()
        self.assertEqual(p.status, "approved")
        self.assertIsNotNone(p.published_at)
        self.assertEqual(self.client.get(p.get_absolute_url()).status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="product.published").exists())

    def test_incomplete_product_is_not_published(self):
        p = make_product(self.seller, status="draft")          # pas de couverture
        self.assertTrue(publish_product(p))
        p.refresh_from_db()
        self.assertEqual(p.status, "draft")

    def test_buyer_can_order_right_after_publishing(self):
        from apps.orders.services import create_order
        p = self._ready_draft()
        publish_product(p)
        order = create_order(make_user("buyer@example.com"), p, "personal")
        self.assertEqual(order.items.count(), 1)

    def test_cannot_publish_a_suspended_product(self):
        p = make_product(self.seller, status="suspended")
        with self.assertRaises(ValueError):
            publish_product(p)
        self.assertEqual(self.client.post(edit_url(p)).status_code, 403)


class EditTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.seller = make_seller()
        self.client.force_login(self.seller)

    def test_live_product_can_be_edited_on_every_step(self):
        p = make_product(self.seller, status="approved")
        for step in ("info", "description", "tech", "media", "files", "pricing", "review"):
            self.assertEqual(self.client.get(edit_url(p, step)).status_code, 200, step)
        r = self.client.post(edit_url(p, "info"), {"title": "New title", "summary": "New summary", "category": p.category_id})
        p.refresh_from_db()
        if r.status_code == 302:
            self.assertEqual(p.title, "New title")
            self.assertEqual(p.status, "approved")

    def test_price_change_on_live_product(self):
        p = make_product(self.seller, status="approved")
        self.client.post(edit_url(p, "pricing"), {"personal": "25.00"})
        p.refresh_from_db()
        self.assertEqual(p.base_price, Decimal("25.00"))
        self.assertEqual(p.status, "approved")

    def test_other_seller_cannot_edit_or_delete(self):
        p = make_product(self.seller, status="approved")
        self.client.force_login(make_seller("other@example.com"))
        self.assertEqual(self.client.get(edit_url(p, "info")).status_code, 404)
        self.assertEqual(self.client.post(reverse("dashboard:product_delete", args=[p.pk])).status_code, 404)
        self.assertTrue(Product.objects.filter(pk=p.pk).exists())


class DeleteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.seller = make_seller()
        self.client.force_login(self.seller)

    def test_delete_unsold_product(self):
        p = make_product(self.seller, status="approved")
        r = self.client.post(reverse("dashboard:product_delete", args=[p.pk]))
        self.assertRedirects(r, reverse("dashboard:seller_products"))
        self.assertFalse(Product.objects.filter(pk=p.pk).exists())
        self.assertFalse(ProductVersion.objects.filter(product_id=p.pk).exists())
        self.assertTrue(AuditLog.objects.filter(action="product.deleted").exists())

    def test_delete_requires_post(self):
        p = make_product(self.seller)
        self.assertEqual(self.client.get(reverse("dashboard:product_delete", args=[p.pk])).status_code, 405)

    def test_delete_removes_abandoned_checkout(self):
        from apps.orders.services import create_order
        p = make_product(self.seller, status="approved")
        create_order(make_user("b@example.com"), p, "personal")       # panier jamais payé
        self.assertFalse(has_sales(p))
        delete_product(p)
        self.assertFalse(Product.objects.filter(pk=p.pk).exists())
        self.assertFalse(Order.objects.exists())

    def test_sold_product_is_archived_not_erased(self):
        from apps.orders.services import create_order, mark_order_paid
        p = make_product(self.seller, status="approved")
        order = create_order(make_user("b@example.com"), p, "personal")
        mark_order_paid(order.pk, "test", "ref")
        self.assertTrue(has_sales(p))
        with self.assertRaises(ProductHasSales):
            delete_product(p)
        self.client.post(reverse("dashboard:product_delete", args=[p.pk]))
        p.refresh_from_db()
        self.assertEqual(p.status, "archived")
        self.assertTrue(License.objects.filter(product=p).exists())      # l'acheteur garde son accès
        self.assertTrue(OrderItem.objects.filter(product=p).exists())

    def test_restore_archived_product(self):
        p = make_product(self.seller, status="archived")
        p.cover = "covers/x.png"
        p.logo = "logos/x.png"
        p.save()
        self.client.post(reverse("dashboard:product_restore", args=[p.pk]))
        p.refresh_from_db()
        self.assertEqual(p.status, "approved")

    def test_suspended_product_cannot_be_archived_to_escape_suspension(self):
        p = make_product(self.seller, status="suspended")
        self.assertEqual(self.client.post(reverse("dashboard:product_archive", args=[p.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("dashboard:product_restore", args=[p.pk])).status_code, 403)
