from django.test import TestCase
from django.urls import reverse

from apps.products.models import Product
from apps.products.services import publish_product

from .conftest_helpers import make_product, make_seller, seed


def step_url(p, step):
    return reverse("dashboard:product_edit", args=[p.pk, step])


class WizardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.seller = make_seller()
        self.client.force_login(self.seller)

    def test_cannot_skip_an_incomplete_step(self):
        p = make_product(self.seller, status="draft")          # ni logo ni couverture
        self.assertRedirects(self.client.get(step_url(p, "review")), step_url(p, "project"))
        p.logo = "logos/x.png"
        p.save()
        self.assertRedirects(self.client.get(step_url(p, "pricing")), step_url(p, "media"))

    def test_open_source_product_publishes_with_a_repository_only(self):
        p = make_product(self.seller, status="draft")
        p.versions.all().delete()
        p.distribution, p.oss_license, p.repository_url = "opensource", "MIT", "https://github.com/example/repo"
        p.cover, p.logo = "covers/x.png", "logos/x.png"
        p.save()
        self.assertEqual(publish_product(Product.objects.get(pk=p.pk)), [])
        p.refresh_from_db()
        self.assertEqual(p.base_price, 0)


class SettingsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def test_preferences_are_saved_and_language_applied(self):
        user = make_seller()
        self.client.force_login(user)
        url = reverse("dashboard:settings")
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {"action": "preferences", "theme": "system", "language": "fr"})
        user.refresh_from_db()
        self.assertEqual((user.theme, user.preferred_language), ("system", "fr"))
        self.assertContains(self.client.get(url), "Paramètres")
