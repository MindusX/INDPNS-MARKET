"""Pages qui ne dépassent pas de l'écran (téléphone) : règles de mise en page et gabarits concernés."""
import re
from pathlib import Path

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .conftest_helpers import make_owner, make_product, make_seller, seed

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "static" / "css" / "pro.css").read_text(encoding="utf-8")


class ResponsiveRulesTests(SimpleTestCase):
    """Les corrections de mise en page sont bien présentes (elles se vérifient mal autrement sans navigateur)."""

    def test_single_column_grids_can_shrink(self):
        # « 1fr » = largeur minimale du contenu : une grande image ou des onglets élargissent la page. minmax(0, 1fr) l'évite.
        for cls in (".product-layout", ".explore", ".page-hero", ".auth-split", ".contact-layout", ".dash"):
            self.assertRegex(CSS, re.escape(cls))
        self.assertIn("grid-template-columns: minmax(0, 1fr)", CSS)
        self.assertRegex(CSS, r":where\([^)]*\.product-layout[^)]*\) > \* \{ min-width: 0; \}")

    def test_images_tables_and_text_are_bounded(self):
        for rule in ("max-width: 100%", "overflow-wrap: anywhere", "overflow-x: auto", "min(260px, 100%)", ".mod-cover"):
            self.assertIn(rule, CSS)

    def test_pro_css_is_loaded_by_the_three_base_templates(self):
        for tpl, cls in (("public/base.html", "pro-public"), ("dashboard/base_dashboard.html", "pro-dash"), ("auth/base_auth.html", "pro-auth")):
            html = (ROOT / "templates" / tpl).read_text(encoding="utf-8")
            self.assertIn("css/pro.css", html, tpl)
            self.assertIn(f'class="pro {cls}"', html, tpl)

    def test_no_fixed_pixel_width_images_left_in_admin_templates(self):
        html = (ROOT / "templates" / "dashboard" / "admin" / "moderation_detail.html").read_text(encoding="utf-8")
        self.assertNotIn("max-width:360px", html)
        self.assertIn('class="mod-cover"', html)
        self.assertIn('<div class="table-wrap"><table class="table">', html)


class ResponsivePagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def test_moderation_page_uses_the_bounded_image_and_scrolling_table(self):
        seller = make_seller("seller@example.com")
        product = make_product(seller, status="pending")
        product.cover = "covers/1/wide.jpg"
        product.save()
        self.client.force_login(make_owner())
        html = self.client.get(reverse("dashboard:admin_moderation_detail", args=[product.pk])).content.decode()
        self.assertIn('class="mod-cover"', html)
        self.assertIn('class="table-wrap"', html)

    def test_product_page_keeps_its_layout_hooks(self):
        seller = make_seller("seller@example.com")
        product = make_product(seller, status="approved")
        html = self.client.get(product.get_absolute_url()).content.decode()
        for hook in ('class="product-layout"', 'class="tabs"', 'class="card buybox"', 'class="sticky-cta"'):
            self.assertIn(hook, html)
