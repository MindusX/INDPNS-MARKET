"""Images de produits (affichage robuste, fichiers manquants) et lien Administration dans la barre latérale."""
import re
from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.models import StoredFile
from apps.core.storage import DatabaseStorage, guess_content_type, missing_media_names, sniff_image_type
from apps.products.models import ProductImage

from apps.core.permissions import owner_email

from .conftest_helpers import make_owner, make_product, make_seller, make_user, seed

DB_STORAGE = {**settings.STORAGES, "default": {"BACKEND": "apps.core.storage.DatabaseStorage"}}      # le stockage de production sans S3

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 24
GIF = b"GIF89a" + b"\x00" * 24
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 16


class SniffTests(TestCase):
    def test_real_type_is_found_from_the_bytes(self):
        self.assertEqual(sniff_image_type(PNG), "image/png")
        self.assertEqual(sniff_image_type(JPEG), "image/jpeg")
        self.assertEqual(sniff_image_type(GIF), "image/gif")
        self.assertEqual(sniff_image_type(WEBP), "image/webp")
        self.assertIsNone(sniff_image_type(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"))
        self.assertIsNone(sniff_image_type(b"MZ\x90\x00 not an image"))
        self.assertIsNone(sniff_image_type(b""))

    def test_content_wins_over_a_missing_or_wrong_extension(self):
        self.assertEqual(guess_content_type("covers/1/abc", PNG), "image/png")             # pas d'extension
        self.assertEqual(guess_content_type("covers/1/abc.PNG", JPEG), "image/jpeg")        # extension trompeuse
        self.assertEqual(guess_content_type("covers/1/abc.webp", b"???"), "image/webp")     # .webp connu même sans contenu reconnu
        self.assertEqual(guess_content_type("x.unknown", b"???"), "application/octet-stream")

    def test_database_storage_records_the_right_type(self):
        st = DatabaseStorage()
        from django.core.files.base import ContentFile
        name = st.save("gallery/9/noext", ContentFile(PNG))
        self.assertEqual(StoredFile.objects.get(name=name).content_type, "image/png")
        self.assertTrue(st.url(name).startswith("/media/gallery/9/noext?v="))               # adresse versionnée : contourne les anciens caches


class ServeMediaTests(TestCase):
    def serve(self, name, data, ctype):
        StoredFile.objects.create(name=name, content=data, content_type=ctype, size=len(data))
        return self.client.get("/media/" + name)

    def test_image_stored_with_a_wrong_type_is_still_displayed(self):
        for data, expected in ((PNG, "image/png"), (JPEG, "image/jpeg"), (WEBP, "image/webp"), (GIF, "image/gif")):
            r = self.serve(f"covers/1/{expected.split('/')[1]}", data, "application/octet-stream")
            self.assertEqual((r.status_code, r["Content-Type"]), (200, expected))
            self.assertNotIn("Content-Disposition", r)

    def test_wrongly_labelled_image_gets_its_real_type(self):
        r = self.serve("covers/1/liar.jpg", PNG, "image/jpeg")
        self.assertEqual(r["Content-Type"], "image/png")

    def test_non_images_and_svg_are_still_forced_to_download(self):
        r = self.serve("covers/1/evil.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "image/svg+xml")
        self.assertEqual((r["Content-Type"], r["Content-Disposition"]), ("application/octet-stream", "attachment"))
        r = self.serve("covers/1/doc.pdf", b"%PDF-1.4", "application/pdf")
        self.assertEqual(r["Content-Disposition"], "attachment")
        self.assertIn("sandbox", r["Content-Security-Policy"])
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")

    def test_unknown_file_is_404_and_etag_is_honoured(self):
        self.assertEqual(self.client.get("/media/covers/1/nope.jpg").status_code, 404)
        r = self.serve("covers/1/a.png", PNG, "image/png")
        self.assertEqual(self.client.get("/media/covers/1/a.png", HTTP_IF_NONE_MATCH=r["ETag"]).status_code, 304)


@override_settings(STORAGES=DB_STORAGE)
class MissingMediaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.seller = make_seller("seller@example.com")
        self.product = make_product(self.seller, status="draft")

    def lose_cover_and_one_image(self):
        self.product.cover = "covers/1/lost.jpg"
        self.product.save()
        StoredFile.objects.create(name="gallery/1/kept.png", content=PNG, content_type="image/png", size=len(PNG))
        ProductImage.objects.create(product=self.product, image="gallery/1/kept.png")
        ProductImage.objects.create(product=self.product, image="gallery/1/lost.png")

    def test_missing_media_names(self):
        StoredFile.objects.create(name="a.png", content=PNG, content_type="image/png", size=len(PNG))
        self.assertEqual(missing_media_names(["a.png", "b.png", "", None, "b.png"]), {"b.png"})
        self.assertEqual(missing_media_names([]), set())

    def test_seller_is_told_which_images_are_gone(self):
        self.lose_cover_and_one_image()
        self.client.force_login(self.seller)
        html = self.client.get(reverse("dashboard:product_edit", args=[self.product.pk, "media"])).content.decode()
        self.assertIn("cover image file is missing", html)
        self.assertEqual(html.count("File missing: remove it and upload it again."), 1)       # une seule image de galerie perdue

    def test_no_warning_when_everything_is_there(self):
        self.client.force_login(self.seller)
        html = self.client.get(reverse("dashboard:product_edit", args=[self.product.pk, "media"])).content.decode()
        self.assertNotIn("is missing from storage", html)
        self.assertNotIn("File missing", html)

    def test_check_media_command_reports_and_clears(self):
        self.lose_cover_and_one_image()
        out = StringIO()
        call_command("check_media", stdout=out)
        text = out.getvalue()
        self.assertIn("couverture manquante", text)
        self.assertIn("lost.jpg", text)
        self.assertIn("lost.png", text)
        self.assertNotIn("kept.png", text)
        self.assertEqual(ProductImage.objects.count(), 2)                                  # sans --clear, rien n'est modifié
        call_command("check_media", "--clear", stdout=StringIO())
        self.product.refresh_from_db()
        self.assertFalse(self.product.cover)
        self.assertEqual(list(ProductImage.objects.values_list("image", flat=True)), ["gallery/1/kept.png"])

    def test_admin_system_page_reports_lost_images(self):
        self.lose_cover_and_one_image()
        self.client.force_login(make_owner())
        html = self.client.get(reverse("dashboard:admin_system")).content.decode()
        self.assertIn("2 missing", html)
        self.assertIn("check_media", html)


def space_switch(html):
    m = re.search(r'<div class="space-switch">(.*?)</div>', html, re.S)
    return m.group(1) if m else ""


class AdminLinkInSidebarTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def test_owner_does_not_see_admin_in_the_top_selector_but_in_the_sidebar(self):
        self.client.force_login(make_owner())
        admin_url = reverse("dashboard:admin_home")
        for name in ("buyer_home", "buyer_library"):
            html = self.client.get(reverse(f"dashboard:{name}")).content.decode()
            self.assertNotIn(admin_url, space_switch(html), name)
            self.assertIn("Buyer", space_switch(html))
            sidebar = re.search(r'<aside class="sidebar".*?</aside>', html, re.S).group(0)
            self.assertIn(f'href="{admin_url}"', sidebar, name)

    def test_admin_pages_show_buyer_and_seller_selector_only(self):
        owner = make_seller(email=owner_email())
        self.client.force_login(owner)
        html = self.client.get(reverse("dashboard:admin_users")).content.decode()
        switch = space_switch(html)
        self.assertIn("Buyer", switch)
        self.assertIn("Seller", switch)
        self.assertNotIn("Admin", switch)

    def test_other_users_never_see_the_admin_link(self):
        seller = make_seller("seller@example.com")
        for user in (make_user("buyer@example.com"), seller, make_user("adm@example.com", role="admin", is_staff=True, is_superuser=True)):
            self.client.force_login(user)
            html = self.client.get(reverse("dashboard:buyer_home")).content.decode()
            self.assertNotIn(reverse("dashboard:admin_home"), html, user.email)
