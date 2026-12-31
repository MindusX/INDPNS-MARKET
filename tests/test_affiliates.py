from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.affiliates.models import Affiliate, AffiliateCommission, Referral
from apps.affiliates.services import AffiliateError, create_affiliate, request_payout, summary
from apps.orders.services import create_order, mark_order_paid, refund_order

from .conftest_helpers import make_owner, make_product, make_seller, make_user, seed


class AffiliateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.promoter = make_user("promo@example.com")
        self.buyer = make_user("buyer@example.com")
        self.product = make_product(make_seller(), price="10000.00")
        self.affiliate = create_affiliate(self.promoter)

    def _paid_order(self):
        order = create_order(self.buyer, self.product, "personal")
        Referral.objects.create(order=order, affiliate=self.affiliate)
        mark_order_paid(order.pk, "manual", "ref-1")
        return order

    def test_link_counts_click_once_and_sets_cookie(self):
        url = reverse("core:home") + "?ref=" + self.affiliate.code
        self.client.get(url)
        self.client.get(url)
        self.assertEqual(summary(self.affiliate)["clicks"], 1)
        self.assertIn("im_ref", self.client.cookies)

    def test_commission_is_created_once_and_cancelled_on_refund(self):
        order = self._paid_order()
        mark_order_paid(order.pk, "manual", "ref-1")
        self.assertEqual(AffiliateCommission.objects.count(), 1)
        self.assertGreater(AffiliateCommission.objects.get().amount, Decimal("0"))
        refund_order(order.pk, make_owner())
        self.assertEqual(AffiliateCommission.objects.get().status, "cancelled")

    def test_payout_waits_for_hold_period(self):
        self._paid_order()
        self.affiliate.payout_email = "pay@example.com"
        self.affiliate.save()
        with self.assertRaises(AffiliateError):
            request_payout(self.affiliate)
        AffiliateCommission.objects.update(created_at=timezone.now() - timedelta(days=60))
        payout = request_payout(self.affiliate)
        self.assertEqual(payout.amount, AffiliateCommission.objects.get().amount)

    def test_dashboard_creates_link_only_with_acceptance(self):
        self.client.force_login(self.buyer)
        url = reverse("dashboard:affiliate")
        self.client.post(url, {"action": "create"})
        self.assertFalse(Affiliate.objects.filter(user=self.buyer).exists())
        self.client.post(url, {"action": "create", "accept": "on"})
        self.assertTrue(Affiliate.objects.filter(user=self.buyer).exists())
