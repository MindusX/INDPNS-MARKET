"""Barrière « mot de passe administrateur » : le propriétaire connecté doit ressaisir le mot de passe avant l'administration."""
import time
from unittest import mock

from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core import admin_gate
from apps.core.models import AuditLog

from .conftest_helpers import make_owner, make_user, seed

PW = "correct horse battery staple"


def gate(**kw):
    kw.setdefault("ADMIN_GATE_ENABLED", True)
    kw.setdefault("ADMIN_PANEL_PASSWORD_HASH", make_password(PW))
    kw.setdefault("ADMIN_PANEL_PASSWORD", "")
    return override_settings(**kw)


ADMIN_HOME = "dashboard:admin_home"
GATE = "dashboard:admin_gate"


@gate()
class GateFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        cache.clear()
        self.owner = make_owner()
        self.client.force_login(self.owner)

    def unlock(self):
        return self.client.post(reverse(GATE), {"password": PW})

    def test_locked_admin_redirects_to_the_gate_with_next(self):
        r = self.client.get(reverse("dashboard:admin_users"))
        self.assertRedirects(r, reverse(GATE) + "?next=" + reverse("dashboard:admin_users"), fetch_redirect_response=False)

    def test_login_lands_on_the_normal_dashboard_not_the_admin(self):
        self.assertRedirects(self.client.get(reverse("dashboard:home")), reverse("dashboard:buyer_home"), fetch_redirect_response=False)

    def test_right_password_unlocks_and_goes_to_next(self):
        r = self.client.post(reverse(GATE), {"password": PW, "next": reverse("dashboard:admin_users")})
        self.assertRedirects(r, reverse("dashboard:admin_users"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse(ADMIN_HOME)).status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="admin.unlocked").exists())

    def test_wrong_password_is_refused_and_audited(self):
        r = self.client.post(reverse(GATE), {"password": "nope"})
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "4 attempt(s) left", status_code=403)
        self.assertEqual(self.client.get(reverse(ADMIN_HOME)).status_code, 302)
        self.assertTrue(AuditLog.objects.filter(action="admin.unlock_failed").exists())

    def test_five_failures_block_even_the_right_password(self):
        for _ in range(5):
            self.client.post(reverse(GATE), {"password": "bad"})
        r = self.client.post(reverse(GATE), {"password": PW})
        self.assertEqual(r.status_code, 429)
        self.assertEqual(self.client.get(reverse(ADMIN_HOME)).status_code, 302)

    def test_next_cannot_leave_the_admin(self):
        for evil in ("https://evil.example/x", "//evil.example", "/accounts/login/", reverse(GATE)):
            cache.clear()
            r = self.client.post(reverse(GATE), {"password": PW, "next": evil})
            self.assertRedirects(r, reverse(ADMIN_HOME), fetch_redirect_response=False, msg_prefix=evil)
            self.client.post(reverse("dashboard:admin_gate_lock"))

    def test_idle_timeout_relocks(self):
        self.unlock()
        with mock.patch("apps.core.admin_gate.time.time", return_value=time.time() + 31 * 60):
            self.assertEqual(self.client.get(reverse(ADMIN_HOME)).status_code, 302)

    def test_activity_keeps_it_open_but_the_absolute_limit_closes_it(self):
        self.unlock()
        t = time.time()
        for minutes in range(20, 481, 20):                 # une requête toutes les 20 min pendant 8 h : jamais 30 min d'inactivité
            with mock.patch("apps.core.admin_gate.time.time", return_value=t + minutes * 60):
                self.assertEqual(self.client.get(reverse(ADMIN_HOME)).status_code, 200, minutes)
        with mock.patch("apps.core.admin_gate.time.time", return_value=t + 500 * 60):    # actif, mais > 8 h depuis le déverrouillage
            self.assertEqual(self.client.get(reverse(ADMIN_HOME)).status_code, 302)

    def test_lock_button_relocks(self):
        self.unlock()
        self.client.post(reverse("dashboard:admin_gate_lock"))
        self.assertEqual(self.client.get(reverse(ADMIN_HOME)).status_code, 302)

    def test_unlock_does_not_carry_over_to_another_user(self):
        self.unlock()
        other_owner_session = self.client.session
        self.assertEqual(other_owner_session[admin_gate.SESSION_UID], self.owner.pk)
        s = self.client.session
        s[admin_gate.SESSION_UID] = self.owner.pk + 999
        s.save()
        self.assertEqual(self.client.get(reverse(ADMIN_HOME)).status_code, 302)

    def test_django_admin_is_behind_the_gate_too(self):
        from django.conf import settings
        r = self.client.get("/" + settings.ADMIN_URL)
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse(GATE), r["Location"])
        self.unlock()
        self.assertEqual(self.client.get("/" + settings.ADMIN_URL).status_code, 200)


@gate()
class GateAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        cache.clear()

    def test_non_owner_gets_403_on_the_gate(self):
        self.client.force_login(make_user("someone@example.com"))
        self.assertEqual(self.client.get(reverse(GATE)).status_code, 403)
        self.assertEqual(self.client.post(reverse(GATE), {"password": PW}).status_code, 403)

    def test_anonymous_is_sent_to_login(self):
        self.assertEqual(self.client.get(reverse(GATE)).status_code, 302)

    def test_plain_password_variable_works_and_hash_wins_when_both_set(self):
        self.client.force_login(make_owner())
        with gate(ADMIN_PANEL_PASSWORD_HASH="", ADMIN_PANEL_PASSWORD="plain-secret-123"):
            self.assertEqual(self.client.post(reverse(GATE), {"password": "plain-secret-123"}).status_code, 302)
        self.client.post(reverse("dashboard:admin_gate_lock"))
        with gate(ADMIN_PANEL_PASSWORD="other-plain"):
            self.assertEqual(self.client.post(reverse(GATE), {"password": "other-plain"}).status_code, 403)
            self.assertEqual(self.client.post(reverse(GATE), {"password": PW}).status_code, 302)

    def test_not_configured_means_closed(self):
        self.client.force_login(make_owner())
        with gate(ADMIN_PANEL_PASSWORD_HASH="", ADMIN_PANEL_PASSWORD=""):
            r = self.client.get(reverse(GATE))
            self.assertEqual(r.status_code, 503)
            self.assertContains(r, "ADMIN_PANEL_PASSWORD_HASH", status_code=503)
            self.assertEqual(self.client.post(reverse(GATE), {"password": ""}).status_code, 503)
            self.assertEqual(self.client.get(reverse(ADMIN_HOME)).status_code, 302)

    def test_malformed_hash_refuses_instead_of_crashing(self):
        with gate(ADMIN_PANEL_PASSWORD_HASH="not-a-hash"):
            self.assertFalse(admin_gate.verify_password("anything"))


class AdminButtonTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def test_owner_sees_a_single_admin_panel_button_and_others_do_not(self):
        self.client.force_login(make_owner())
        html = self.client.get(reverse("dashboard:buyer_home")).content.decode()
        self.assertIn("Admin panel", html)
        self.assertNotIn(reverse("dashboard:admin_users"), html)            # plus de liste de liens admin dans le menu public
        self.client.force_login(make_user("buyer@example.com"))
        self.assertNotIn("Admin panel", self.client.get(reverse("dashboard:buyer_home")).content.decode())
