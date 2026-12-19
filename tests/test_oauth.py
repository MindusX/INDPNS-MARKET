"""Connexion / inscription par Google et GitHub (sans réseau : les appels HTTP sont simulés)."""
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts import oauth
from apps.accounts.models import User, UserSession

from .conftest_helpers import make_user, seed

KEYS = dict(GOOGLE_CLIENT_ID="gid", GOOGLE_CLIENT_SECRET="gsecret", GITHUB_CLIENT_ID="hid", GITHUB_CLIENT_SECRET="hsecret",
            SITE_URL="https://market.example.com")


def fake_http(google=None, github_user=None, github_emails=None):
    def http(url, data=None, headers=None, timeout=10):
        if url == oauth.PROVIDERS["google"]["token"] or url == oauth.PROVIDERS["github"]["token"]:
            return {"access_token": "tok"}
        if url == oauth.PROVIDERS["google"]["userinfo"]:
            return google
        if url == oauth.PROVIDERS["github"]["userinfo"]:
            return github_user
        if url == oauth.PROVIDERS["github"]["emails"]:
            return github_emails
        raise AssertionError(url)
    return http


class PureHelpersTests(TestCase):
    def test_pkce_challenge_matches_verifier(self):
        import base64, hashlib
        v, c = oauth.new_pkce()
        self.assertEqual(c, base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode())

    def test_github_email_choice(self):
        e = [{"email": "a@x.com", "verified": False, "primary": True}, {"email": "B@x.com", "verified": True, "primary": False},
             {"email": "c@x.com", "verified": True, "primary": True}]
        self.assertEqual(oauth.pick_github_email(e), "c@x.com")
        self.assertEqual(oauth.pick_github_email(e[:2]), "b@x.com")
        self.assertEqual(oauth.pick_github_email(e[:1]), "")

    def test_google_requires_verified_email(self):
        with self.assertRaises(oauth.OAuthError):
            oauth.fetch_profile("google", "t", http=fake_http(google={"email": "a@x.com", "email_verified": False}))


@override_settings(**KEYS)
class OAuthFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        cache.clear()

    def start(self, provider="google", next_url=""):
        r = self.client.get(reverse("accounts:oauth_start", args=[provider]), {"next": next_url} if next_url else {})
        self.assertEqual(r.status_code, 302)
        q = parse_qs(urlparse(r["Location"]).query)
        return r, q

    def callback(self, state, provider="google", **http):
        with mock.patch("apps.accounts.oauth.http_json", fake_http(**http)):
            return self.client.get(reverse("accounts:oauth_callback", args=[provider]), {"code": "abc", "state": state})

    def test_buttons_only_show_when_configured(self):
        self.assertContains(self.client.get(reverse("accounts:login")), "Continue with Google")
        with override_settings(GITHUB_CLIENT_SECRET=""):
            html = self.client.get(reverse("accounts:login")).content.decode()
            self.assertIn("Continue with Google", html)
            self.assertNotIn("Continue with GitHub", html)
        with override_settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET=""):
            self.assertEqual(self.client.get(reverse("accounts:oauth_start", args=["google"])).status_code, 404)

    def test_start_sends_state_pkce_and_exact_redirect_uri(self):
        r, q = self.start()
        self.assertTrue(r["Location"].startswith("https://accounts.google.com/"))
        self.assertEqual(q["redirect_uri"], ["https://market.example.com/accounts/oauth/google/callback/"])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertTrue(q["state"][0])

    def test_new_user_is_created_verified_with_unusable_password_and_logged_in(self):
        _, q = self.start()
        r = self.callback(q["state"][0], google={"email": "New@Example.com", "email_verified": True, "name": "New Person"})
        self.assertRedirects(r, reverse("dashboard:home"), fetch_redirect_response=False)
        u = User.objects.get(email="new@example.com")
        self.assertTrue(u.email_verified)
        self.assertFalse(u.has_usable_password())
        self.assertEqual(u.display_name, "New Person")
        self.assertEqual(int(self.client.session["_auth_user_id"]), u.pk)

    def test_existing_verified_account_is_linked_not_duplicated(self):
        u = make_user("me@example.com")
        _, q = self.start("github")
        r = self.callback(q["state"][0], "github", github_user={"login": "me", "name": "Me"},
                          github_emails=[{"email": "me@example.com", "verified": True, "primary": True}])
        self.assertEqual(r.status_code, 302)
        self.assertEqual(User.objects.filter(email="me@example.com").count(), 1)
        self.assertEqual(int(self.client.session["_auth_user_id"]), u.pk)
        self.assertTrue(User.objects.get(pk=u.pk).has_usable_password())     # compte vérifié : mot de passe conservé

    def test_unverified_preregistered_account_loses_its_password(self):
        squat = make_user("victim@example.com", verified=False)
        _, q = self.start()
        self.callback(q["state"][0], google={"email": "victim@example.com", "email_verified": True, "name": "V"})
        squat.refresh_from_db()
        self.assertFalse(squat.has_usable_password())
        self.assertTrue(squat.email_verified)

    def test_bad_or_reused_state_is_rejected(self):
        _, q = self.start()
        r = self.callback("wrong", google={"email": "a@example.com", "email_verified": True})
        self.assertRedirects(r, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)
        r = self.callback(q["state"][0], google={"email": "a@example.com", "email_verified": True})   # état déjà consommé
        self.assertRedirects(r, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertFalse(User.objects.filter(email="a@example.com").exists())

    def test_unverified_provider_email_never_logs_in(self):
        _, q = self.start()
        r = self.callback(q["state"][0], google={"email": "a@example.com", "email_verified": False})
        self.assertRedirects(r, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertFalse(User.objects.filter(email="a@example.com").exists())

    def test_disabled_account_is_refused(self):
        make_user("off@example.com", is_active=False)
        _, q = self.start()
        r = self.callback(q["state"][0], google={"email": "off@example.com", "email_verified": True})
        self.assertRedirects(r, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_next_is_kept_only_when_safe(self):
        _, q = self.start(next_url="/explore/")
        r = self.callback(q["state"][0], google={"email": "n@example.com", "email_verified": True})
        self.assertRedirects(r, "/explore/", fetch_redirect_response=False)
        self.client.logout()
        _, q = self.start(next_url="https://evil.example/")
        r = self.callback(q["state"][0], google={"email": "n@example.com", "email_verified": True})
        self.assertRedirects(r, reverse("dashboard:home"), fetch_redirect_response=False)

    def test_owner_email_via_google_gets_owner_rights_but_lands_on_normal_dashboard(self):
        from apps.core.permissions import owner_email
        _, q = self.start()
        r = self.callback(q["state"][0], google={"email": owner_email(), "email_verified": True, "name": "Boss"})
        self.assertRedirects(r, reverse("dashboard:home"), fetch_redirect_response=False)
        u = User.objects.get(email=owner_email())
        self.assertTrue(u.is_site_owner)
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 302)
