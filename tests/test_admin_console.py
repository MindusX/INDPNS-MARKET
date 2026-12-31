"""Console d'administration : accès réservé au propriétaire (ADMIN_EMAIL) et fonctions de contrôle."""
from decimal import Decimal

from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import LoginEvent, User, UserSession
from apps.core.models import AuditLog, ContactMessage
from apps.core.permissions import DEFAULT_OWNER_EMAIL, is_site_owner, owner_email
from apps.notifications.models import Notification
from apps.products.models import Product
from apps.sellers.models import SellerPlan

from .conftest_helpers import make_owner, make_product, make_seller, make_user, seed

ADMIN_URLS = ["admin_home", "admin_users", "admin_products", "admin_moderation", "admin_orders", "admin_payouts",
              "admin_kyc", "admin_reports", "admin_plans", "admin_plan_new", "admin_messages", "admin_announce",
              "admin_security", "admin_audit", "admin_system", "admin_affiliates"]
NO_KYC = [n for n in ADMIN_URLS if n != "admin_kyc"]      # la file KYC dépend de la clé de chiffrement : testée dans test_kyc.py


def url(name, *args):
    return reverse(f"dashboard:{name}", args=args)


class OwnerAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def test_default_owner_email(self):
        self.assertEqual(DEFAULT_OWNER_EMAIL, "parisienthis@gmail.com")
        self.assertEqual(owner_email(), "parisienthis@gmail.com")

    @override_settings(ADMIN_EMAIL="Boss@Example.com ")
    def test_owner_email_is_configurable_and_normalised(self):
        self.assertEqual(owner_email(), "boss@example.com")
        self.assertTrue(is_site_owner(make_user("boss@example.com")))

    def test_anonymous_is_sent_to_login_and_others_get_403(self):
        other = make_user("someone@example.com")
        for name in ADMIN_URLS:
            self.assertEqual(self.client.get(url(name)).status_code, 302, name)
        self.client.force_login(other)
        for name in ADMIN_URLS:
            self.assertEqual(self.client.get(url(name)).status_code, 403, name)
        self.assertEqual(self.client.get(url("admin_user_detail", other.pk)).status_code, 403)
        self.assertEqual(self.client.get(url("admin_plan_edit", 1)).status_code, 403)

    def test_every_role_is_refused_even_a_superuser(self):
        for role in ("moderator", "support", "admin", "superadmin"):
            u = make_user(f"{role}@example.com", role=role, is_staff=True, is_superuser=True)
            self.client.force_login(u)
            self.assertEqual(self.client.get(url("admin_home")).status_code, 403, role)
            self.assertFalse(u.is_internal, role)

    def test_owner_with_unconfirmed_email_is_refused(self):
        """Sans e-mail confirmé, quelqu'un qui s'inscrit avec l'adresse du propriétaire ne doit rien pouvoir faire."""
        impostor = make_user(owner_email(), verified=False)
        self.client.force_login(impostor)
        self.assertFalse(is_site_owner(impostor))
        for name in NO_KYC:
            self.assertEqual(self.client.get(url(name)).status_code, 403, name)

    def test_owner_email_is_case_insensitive(self):
        u = make_user("ParisienThis@gmail.com")
        self.assertTrue(is_site_owner(u))
        self.client.force_login(u)
        self.assertEqual(self.client.get(url("admin_home")).status_code, 200)

    def test_lookalike_addresses_are_refused(self):
        for email in ("parisienthis+x@gmail.com", "parisient.his@gmail.com", "xparisienthis@gmail.com", "parisienthis@gmail.co"):
            self.assertFalse(is_site_owner(make_user(email)), email)

    def test_owner_opens_every_page(self):
        owner = make_owner()
        self.client.force_login(owner)
        for name in NO_KYC:
            self.assertEqual(self.client.get(url(name)).status_code, 200, name)
        self.assertEqual(self.client.get(url("admin_user_detail", owner.pk)).status_code, 200)
        self.assertEqual(self.client.get(url("admin_plan_edit", SellerPlan.objects.first().pk)).status_code, 200)

    def test_dashboard_home_does_not_send_the_owner_to_the_admin(self):
        self.client.force_login(make_owner())
        self.assertRedirects(self.client.get(url("home")), url("buyer_home"), fetch_redirect_response=False)   # plus de redirection vers l'admin : bouton « Admin panel » + barrière
        self.client.force_login(make_user("buyer@example.com"))
        self.assertNotEqual(self.client.get(url("home")).status_code, 403)
        self.assertNotIn(url("admin_home"), self.client.get(url("buyer_home")).content.decode())

    def test_owner_gets_staff_rights_at_login_others_do_not(self):
        owner, other = make_owner(), make_user("someone@example.com")
        self.assertFalse(owner.is_staff)
        self.client.force_login(owner)
        owner.refresh_from_db()
        self.assertEqual((owner.is_staff, owner.is_superuser, owner.role), (True, True, "superadmin"))
        self.client.force_login(other)
        other.refresh_from_db()
        self.assertEqual((other.is_staff, other.is_superuser, other.role), (False, False, "buyer"))

    def test_django_admin_is_owner_only_too(self):
        self.client.force_login(make_user("root@example.com", is_staff=True, is_superuser=True, role="superadmin"))
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 302)       # renvoyé vers la connexion
        self.client.force_login(make_owner())
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)

    def test_make_owner_command(self):
        with self.assertRaises(CommandError):
            call_command("make_owner", verbosity=0)
        u = make_user(owner_email(), verified=False)
        call_command("make_owner", verbosity=0)
        u.refresh_from_db()
        self.assertEqual((u.email_verified, u.is_staff, u.is_superuser, u.role), (True, True, True, "superadmin"))
        self.assertTrue(is_site_owner(u))


class UsersConsoleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.owner = make_owner()
        self.client.force_login(self.owner)
        self.target = make_user("target@example.com", display_name="Target Person")

    def test_list_search_and_filters(self):
        make_user("gone@example.com", is_active=False)
        make_user("pending@example.com", verified=False)
        r = self.client.get(url("admin_users"), {"q": "target"})
        self.assertContains(r, "target@example.com")
        self.assertNotContains(r, "gone@example.com")
        self.assertContains(self.client.get(url("admin_users"), {"filter": "suspended"}), "gone@example.com")
        self.assertNotContains(self.client.get(url("admin_users"), {"filter": "suspended"}), "target@example.com")
        self.assertContains(self.client.get(url("admin_users"), {"filter": "unverified"}), "pending@example.com")
        self.assertContains(self.client.get(url("admin_users"), {"filter": "nonsense"}), "target@example.com")   # filtre inconnu → « tous »

    def test_suspend_needs_a_reason_then_closes_sessions_and_is_audited(self):
        sess = Session.objects.create(session_key="k" * 32, session_data="x", expire_date="2099-01-01T00:00:00Z")
        UserSession.objects.create(user=self.target, session_key=sess.session_key)
        detail = url("admin_user_detail", self.target.pk)
        self.client.post(detail, {"action": "suspend", "reason": " "})
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_active)
        self.client.post(detail, {"action": "suspend", "reason": "Chargeback fraud"})
        self.target.refresh_from_db()
        self.assertFalse(self.target.is_active)
        self.assertFalse(UserSession.objects.filter(user=self.target).exists())
        self.assertFalse(Session.objects.filter(session_key="k" * 32).exists())
        entry = AuditLog.objects.get(action="user.suspended")
        self.assertEqual((entry.actor, entry.target_id, entry.metadata["reason"]), (self.owner, str(self.target.pk), "Chargeback fraud"))
        self.assertContains(self.client.get(detail), "Chargeback fraud")               # raison visible sur la fiche
        self.assertContains(self.client.get(url("admin_users"), {"filter": "suspended"}), "target@example.com")

    def test_suspended_user_cannot_sign_in_and_can_be_reactivated(self):
        self.client.post(url("admin_user_detail", self.target.pk), {"action": "suspend", "reason": "Spam"})
        self.client.logout()
        self.assertFalse(self.client.login(email=self.target.email, password="Str0ng-pass-123!"))
        self.client.force_login(self.owner)
        self.client.post(url("admin_user_detail", self.target.pk), {"action": "reactivate"})
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_active)
        self.assertTrue(AuditLog.objects.filter(action="user.reactivated").exists())

    def test_cannot_suspend_yourself(self):
        self.client.post(url("admin_user_detail", self.owner.pk), {"action": "suspend", "reason": "oops"})
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_active)
        self.assertFalse(AuditLog.objects.filter(action="user.suspended").exists())

    def test_verify_email_and_close_sessions(self):
        unverified = make_user("new@example.com", verified=False)
        detail = url("admin_user_detail", unverified.pk)
        self.client.post(detail, {"action": "verify_email"})
        unverified.refresh_from_db()
        self.assertTrue(unverified.email_verified)
        UserSession.objects.create(user=unverified, session_key="s" * 32)
        self.client.post(detail, {"action": "logout_all"})
        self.assertFalse(UserSession.objects.filter(user=unverified).exists())
        self.assertTrue(AuditLog.objects.filter(action="user.sessions_closed_by_admin").exists())

    def test_unknown_user_is_404_and_get_is_read_only(self):
        self.assertEqual(self.client.get(url("admin_user_detail", 999999)).status_code, 404)
        self.client.get(url("admin_user_detail", self.target.pk))
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_active)


class ProductsOrdersConsoleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.client.force_login(make_owner())
        self.seller = make_seller("seller@example.com")

    def test_products_list_filters_by_status_and_search(self):
        a = make_product(self.seller, status="approved", title="Alpha kit")
        b = make_product(self.seller, status="pending", title="Beta kit")
        r = self.client.get(url("admin_products"))
        self.assertContains(r, "Alpha kit")
        self.assertContains(r, "Beta kit")
        r = self.client.get(url("admin_products"), {"status": "pending"})
        self.assertContains(r, "Beta kit")
        self.assertNotContains(r, "Alpha kit")
        self.assertContains(self.client.get(url("admin_products"), {"q": "alpha"}), "Alpha kit")
        self.assertEqual(self.client.get(url("admin_products"), {"status": "bogus"}).status_code, 200)
        self.assertTrue(a.pk and b.pk)

    def test_suspend_and_reinstate_a_product(self):
        p = make_product(self.seller, status="approved")
        self.client.post(url("admin_products"), {"product_id": p.pk, "action": "suspend", "reason": ""})
        p.refresh_from_db()
        self.assertEqual(p.status, "approved")                                         # raison obligatoire
        self.client.post(url("admin_products"), {"product_id": p.pk, "action": "suspend", "reason": "Copyright claim"})
        p.refresh_from_db()
        self.assertEqual((p.status, p.rejection_reason), ("suspended", "Copyright claim"))
        self.client.post(url("admin_products"), {"product_id": p.pk, "action": "reinstate"})
        p.refresh_from_db()
        self.assertEqual(p.status, "approved")
        self.assertEqual(p.decisions.count(), 2)

    def test_next_parameter_cannot_redirect_off_site(self):
        p = make_product(self.seller, status="approved")
        r = self.client.post(url("admin_products"), {"product_id": p.pk, "action": "suspend", "reason": "x" * 5, "next": "https://evil.example/"})
        self.assertRedirects(r, url("admin_products"), fetch_redirect_response=False)
        r = self.client.post(url("admin_products"), {"product_id": p.pk, "action": "reinstate", "next": "/dashboard/admin/products/?status=suspended"})
        self.assertEqual(r["Location"], "/dashboard/admin/products/?status=suspended")

    def test_moderation_queue_still_works(self):
        p = make_product(self.seller, status="pending", title="Queue item")
        self.assertContains(self.client.get(url("admin_moderation")), "Queue item")
        r = self.client.post(url("admin_moderation_detail", p.pk), {"decision": "approved"})
        self.assertRedirects(r, url("admin_moderation"))
        p.refresh_from_db()
        self.assertEqual(p.status, "approved")

    def test_orders_page_filters(self):
        r = self.client.get(url("admin_orders"), {"status": "paid", "q": "IM-"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get(url("admin_orders"), {"status": "bogus"}).status_code, 200)


class PlansConsoleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.client.force_login(make_owner())

    def valid(self, **over):
        data = {"code": "studio", "name": "Studio", "tagline": "For studios", "price_monthly": "29.00", "price_yearly": "290.00",
                "commission_percent": "7.5", "features_text": "Unlimited products\n\n  Priority review  ", "sort_order": "5",
                "is_active": "on", "is_featured": "on"}
        data.update(over)
        return data

    def test_create_plan_shows_on_public_pricing_page(self):
        r = self.client.post(url("admin_plan_new"), self.valid())
        self.assertRedirects(r, url("admin_plans"))
        p = SellerPlan.objects.get(code="studio")
        self.assertEqual((p.commission_rate, p.price_monthly, p.features, p.is_featured, p.contact_only),
                         (Decimal("0.0750"), Decimal("29.00"), ["Unlimited products", "Priority review"], True, False))
        self.assertTrue(AuditLog.objects.filter(action="plan.created").exists())
        self.assertContains(self.client.get(reverse("sellers:pricing")), "Studio")

    def test_edit_plan_keeps_its_code_and_hides_it_when_inactive(self):
        plan = SellerPlan.objects.exclude(code="starter").first()
        data = self.valid(code="hacked", name="Renamed", commission_percent="12")
        data.pop("is_active")
        self.client.post(url("admin_plan_edit", plan.pk), data)
        plan.refresh_from_db()
        self.assertEqual((plan.code != "hacked", plan.name, plan.commission_rate, plan.is_active), (True, "Renamed", Decimal("0.1200"), False))
        self.assertNotContains(self.client.get(reverse("sellers:pricing")), "Renamed")
        self.assertTrue(AuditLog.objects.filter(action="plan.updated").exists())

    def test_validation(self):
        for bad in ({"commission_percent": "80"}, {"price_monthly": "-1"}, {"name": ""}, {"code": "starter"},
                    {"features_text": "\n".join(f"f{i}" for i in range(25))}, {"features_text": "x" * 121}, {"code": "Not A Slug!"}):
            r = self.client.post(url("admin_plan_new"), self.valid(**bad))
            self.assertEqual(r.status_code, 200, bad)
            self.assertFalse(SellerPlan.objects.filter(code="studio").exists(), bad)

    def test_list_shows_plans_with_shop_counts(self):
        r = self.client.get(url("admin_plans"))
        for plan in SellerPlan.objects.all():
            self.assertContains(r, plan.name)


class MessagesAnnouncementsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.owner = make_owner()
        self.client.force_login(self.owner)

    def test_contact_inbox_toggle_and_delete(self):
        m = ContactMessage.objects.create(name="Joao", email="joao@example.com", subject="Refund question", message="Hello there")
        r = self.client.get(url("admin_messages"))
        self.assertContains(r, "Refund question")
        self.assertContains(r, "mailto:joao@example.com")
        self.client.post(url("admin_messages"), {"message_id": m.pk, "action": "toggle"})
        m.refresh_from_db()
        self.assertTrue(m.handled)
        self.assertNotContains(self.client.get(url("admin_messages")), "Refund question")                # « à traiter » par défaut
        self.assertContains(self.client.get(url("admin_messages"), {"filter": "done"}), "Refund question")
        self.assertContains(self.client.get(url("admin_messages"), {"filter": "all", "q": "refund"}), "Refund question")
        self.client.post(url("admin_messages"), {"message_id": m.pk, "action": "delete"})
        self.assertFalse(ContactMessage.objects.exists())
        self.assertTrue(AuditLog.objects.filter(action="contact.deleted").exists())

    def test_announce_to_everyone_sellers_buyers_or_one_user(self):
        seller = make_seller("seller@example.com")
        plain = make_user("plain@example.com")
        suspended = make_user("off@example.com", is_active=False)
        base = {"title": "Payouts are faster", "body": "Now within 3 days.", "url": "/pricing/"}
        self.client.post(url("admin_announce"), {**base, "audience": "sellers"})
        self.assertEqual(Notification.objects.filter(kind="announcement").count(), 1)
        self.assertTrue(Notification.objects.filter(user=seller, title="Payouts are faster", url="/pricing/").exists())
        self.client.post(url("admin_announce"), {**base, "audience": "all"})
        self.assertTrue(Notification.objects.filter(user=plain).exists())
        self.assertFalse(Notification.objects.filter(user=suspended).exists())                       # comptes suspendus exclus
        self.client.post(url("admin_announce"), {**base, "audience": "user", "user_email": "PLAIN@example.com", "title": "Just you"})
        self.assertEqual(Notification.objects.filter(user=plain, title="Just you").count(), 1)
        self.assertEqual(Notification.objects.filter(title="Just you").count(), 1)
        entry = AuditLog.objects.filter(action="announcement.sent").first()
        self.assertEqual(entry.metadata["audience"], "user")

    def test_announce_validation(self):
        base = {"title": "T", "audience": "all"}
        for bad in ({"url": "//evil.example"}, {"url": "https://evil.example"}, {"title": ""}, {"audience": "user"},
                    {"audience": "user", "user_email": "nobody@example.com"}):
            n = Notification.objects.count()
            self.client.post(url("admin_announce"), {**base, **bad})
            self.assertEqual(Notification.objects.count(), n, bad)

    def test_announce_page_lists_recent_sends(self):
        self.client.post(url("admin_announce"), {"title": "Welcome back", "audience": "all"})
        self.assertContains(self.client.get(url("admin_announce")), "Welcome back")


class SecurityAuditSystemTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.client.force_login(make_owner())

    def test_security_lists_failed_attempts_and_top_addresses(self):
        for _ in range(3):
            LoginEvent.objects.create(email="victim@example.com", success=False, ip="203.0.113.4", user_agent="curl")
        LoginEvent.objects.create(email="fine@example.com", success=True, ip="198.51.100.7")
        r = self.client.get(url("admin_security"))
        self.assertContains(r, "victim@example.com")
        self.assertContains(r, "203.0.113.4")
        self.assertNotContains(r, "fine@example.com")                                             # onglet « échecs » par défaut
        self.assertContains(self.client.get(url("admin_security"), {"kind": "success"}), "fine@example.com")
        self.assertContains(self.client.get(url("admin_security"), {"kind": "all", "q": "198.51"}), "fine@example.com")

    def test_audit_search(self):
        AuditLog.objects.create(action="plan.updated", metadata={})
        AuditLog.objects.create(action="user.suspended", metadata={"reason": "spam"})
        r = self.client.get(url("admin_audit"), {"q": "suspended"})
        self.assertContains(r, "user.suspended")
        self.assertNotContains(r, "plan.updated")

    @override_settings(BREVO_API_KEY="SECRET-BREVO-KEY-123", SENTRY_DSN="https://secret-dsn@sentry.example/1", DEBUG=False)
    def test_system_page_never_shows_secret_values(self):
        r = self.client.get(url("admin_system"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, owner_email())
        self.assertNotContains(r, "SECRET-BREVO-KEY-123")
        self.assertNotContains(r, "secret-dsn")

    def test_home_counts_and_attention_list(self):
        seller = make_seller("seller@example.com")
        make_product(seller, status="pending")
        ContactMessage.objects.create(name="A", email="a@example.com", subject="S", message="M")
        r = self.client.get(url("admin_home"))
        self.assertEqual(r.status_code, 200)
        by_label = {a["label"]: a["n"] for a in r.context["attention"]}
        self.assertEqual(by_label["Products waiting for review"], 1)
        self.assertEqual(by_label["Unread messages"], 1)
        self.assertEqual(len(r.context["daily"]), 14)

    def test_admin_menu_lists_every_section(self):
        html = self.client.get(url("admin_home")).content.decode()
        for name in NO_KYC + ["admin_kyc"]:
            if name in ("admin_plan_new",):
                continue
            self.assertIn(f'href="{url(name)}"', html, name)

    def test_product_model_untouched_by_listing(self):
        before = Product.objects.count()
        self.client.get(url("admin_products"))
        self.assertEqual(Product.objects.count(), before)
