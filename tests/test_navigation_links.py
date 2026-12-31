"""Liens de navigation : vérification d'identité et moyens de paiement visibles dans la barre latérale UNIQUE
(ordinateur et téléphone), et pas d'icône clair/sombre dans les barres horizontales du haut."""
import re

from django.test import TestCase
from django.urls import reverse

from .conftest_helpers import make_owner, make_seller, make_user, seed


def segment(html, start, end):
    m = re.search(re.escape(start) + r".*?" + re.escape(end), html, re.S)
    return m.group(0) if m else ""


class SellerLinksTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.user = make_seller("seller@example.com")
        self.client.force_login(self.user)
        self.methods = reverse("dashboard:seller_payout_methods")
        self.verif = reverse("dashboard:seller_verification")

    def html(self, name):
        return self.client.get(reverse(name)).content.decode()

    def test_both_links_in_the_single_sidebar(self):
        html = self.html("dashboard:seller_home")
        sidebar = segment(html, '<aside class="sidebar"', "</aside>")
        for url in (self.methods, self.verif):
            self.assertIn(f'href="{url}"', sidebar, url)
        self.assertEqual(html.count('<aside class="sidebar"'), 1)                    # une seule barre latérale
        self.assertNotIn('id="app-sidebar"', html)

    def test_seller_in_buyer_space_still_finds_the_links(self):
        sidebar = segment(self.html("dashboard:buyer_home"), '<aside class="sidebar"', "</aside>")
        for url in (self.methods, self.verif):
            self.assertIn(f'href="{url}"', sidebar, url)

    def test_buyer_without_shop_does_not_see_seller_links(self):
        buyer = self.client_class()
        buyer.force_login(make_user("buyer@example.com"))
        html = buyer.get(reverse("dashboard:buyer_home")).content.decode()
        self.assertNotIn(self.methods, html)
        self.assertNotIn(self.verif, html)

    def test_action_banner_until_identity_is_verified(self):
        html = self.html("dashboard:seller_home")
        self.assertIn("sb-alert", html)
        self.assertIn("Action needed", html)
        self.user.shop.kyc_status = "verified"
        self.user.shop.save()
        html = self.html("dashboard:seller_home")
        self.assertNotIn("sb-alert", html)
        self.assertNotIn("Action needed", html)


class AdminLinkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def test_admin_sees_identity_checks_in_the_sidebar(self):
        self.client.force_login(make_owner())
        url = reverse("dashboard:admin_kyc")
        html = self.client.get(reverse("dashboard:admin_home")).content.decode()
        self.assertIn(f'href="{url}"', segment(html, '<aside class="sidebar"', "</aside>"))

    def test_plain_buyer_never_sees_admin_link(self):
        self.client.force_login(make_user("buyer@example.com"))
        self.assertNotIn(reverse("dashboard:admin_kyc"), self.client.get(reverse("dashboard:buyer_home")).content.decode())


class ThemeToggleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def test_no_theme_toggle_in_dashboard_top_bar_but_kept_in_menu(self):
        self.client.force_login(make_user("u@example.com"))
        html = self.client.get(reverse("dashboard:buyer_home")).content.decode()
        self.assertNotIn("data-theme-toggle", segment(html, '<header class="topbar">', "</header>"))
        self.assertEqual(html.count("data-theme-toggle"), 1)                        # reste accessible dans le menu ☰

    def test_no_theme_toggle_in_auth_top_bar(self):
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertNotIn("data-theme-toggle", segment(html, '<header class="auth-top">', "</header>"))
        self.assertIn("data-theme-toggle", html)                                    # toujours dans le menu et le pied de page
