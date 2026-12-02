"""Console d'administration INDPNS Market.

Réservée au propriétaire : compte ADMIN_EMAIL (par défaut parisienthis@gmail.com) avec e-mail CONFIRMÉ.
Aucun autre compte n'y accède, quel que soit son rôle (voir apps/core/permissions.py : owner_required).

Même organisation que le tableau de bord administrateur de Mindus Forge : vue d'ensemble, utilisateurs (suspension,
sessions), produits et modération, commandes et remboursements, reversements, vérifications d'identité, signalements,
offres vendeurs, messages reçus, annonces, sécurité, journal d'audit et état du système.
Chaque action sensible est écrite dans le journal d'audit (apps.core.services.audit).
"""
import platform
from datetime import timedelta
from decimal import Decimal

import django
from django.conf import settings
from django.contrib import messages
from django.contrib.sessions.models import Session
from django.db import connection
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _

from apps.accounts.models import LoginEvent, User, UserSession
from apps.commissions.services import platform_revenue
from apps.core.models import AuditLog, ContactMessage
from apps.core.permissions import owner_email, owner_required
from apps.core.services import audit
from apps.core.storage import missing_media_names
from apps.moderation.services import ModerationError, decide
from apps.notifications.models import Notification
from apps.orders.models import Order
from apps.orders.services import OrderError, refund_order
from apps.payouts.models import Payout
from apps.payouts.services import PayoutError, approve_payout, mark_paid, reject_payout
from apps.products.models import Product, ProductImage, ProductReport
from apps.sellers.models import IdentityVerification, SellerPlan

from .forms_admin import AnnouncementForm, PlanAdminForm
from .navigation import context
from .views import paginate


def _ctx(request, **extra):
    return context(request, "admin", **extra)


def _next_or(request, fallback):
    """Redirection après une action : retour à la page d'origine si l'adresse est sûre."""
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(nxt)
    return redirect(fallback)


def _revoke_sessions(user):
    """Ferme toutes les sessions d'un utilisateur (même logique que « fermer les autres sessions » côté compte)."""
    sessions = UserSession.objects.filter(user=user)
    Session.objects.filter(session_key__in=list(sessions.values_list("session_key", flat=True))).delete()
    n = sessions.count()
    sessions.delete()
    return n


# ======================================================================
# VUE D'ENSEMBLE
# ======================================================================
@owner_required
def admin_home(request):
    now = timezone.now()
    paid = Order.objects.filter(status="paid")
    product_counts = dict(Product.objects.order_by().values_list("status").annotate(c=Count("id")))

    # Ventes des 14 derniers jours (une ligne par jour, jours sans vente inclus)
    start = now - timedelta(days=13)
    by_day = {r["d"]: r for r in paid.filter(created_at__gte=start).order_by().annotate(d=TruncDate("created_at"))
              .values("d").annotate(n=Count("id"), amount=Sum("total"))}
    daily = []
    for i in range(13, -1, -1):
        d = timezone.localtime(now - timedelta(days=i)).date()
        r = by_day.get(d)
        daily.append({"date": d, "n": r["n"] if r else 0, "total": (r["amount"] if r else None) or Decimal("0")})
    top = max((x["total"] for x in daily), default=Decimal("0"))
    for x in daily:
        x["pct"] = int((x["total"] / top) * 100) if top else 0

    pending_products = product_counts.get("pending", 0)
    pending_kyc = IdentityVerification.objects.filter(status="pending").count()
    pending_payouts = Payout.objects.filter(status="requested").count()
    open_reports = ProductReport.objects.filter(status="open").count()
    new_messages = ContactMessage.objects.filter(handled=False).count()
    attention = [
        {"label": _("Products waiting for review"), "n": pending_products, "url": "dashboard:admin_moderation"},
        {"label": _("Identity checks to review"), "n": pending_kyc, "url": "dashboard:admin_kyc"},
        {"label": _("Payouts to process"), "n": pending_payouts, "url": "dashboard:admin_payouts"},
        {"label": _("Open reports"), "n": open_reports, "url": "dashboard:admin_reports"},
        {"label": _("Unread messages"), "n": new_messages, "url": "dashboard:admin_messages"},
    ]
    return render(request, "dashboard/admin/home.html", _ctx(
        request,
        n_users=User.objects.count(), n_new_users=User.objects.filter(date_joined__gte=now - timedelta(days=7)).count(),
        n_suspended=User.objects.filter(is_active=False).count(),
        n_sellers=User.objects.filter(shop__isnull=False).count(),
        n_buyers=User.objects.filter(licenses__isnull=False).distinct().count(),
        products=product_counts, n_orders=paid.count(), gmv=paid.aggregate(s=Sum("total"))["s"] or Decimal("0"),
        revenue=platform_revenue(), n_refunds=Order.objects.filter(status="refunded").count(),
        attention=attention, daily=daily, recent=AuditLog.objects.select_related("actor")[:10]))


# ======================================================================
# UTILISATEURS
# ======================================================================
USER_FILTERS = ("all", "active", "suspended", "unverified", "sellers")


@owner_required
def admin_users(request):
    q = request.GET.get("q", "").strip()
    flt = request.GET.get("filter", "all")
    if flt not in USER_FILTERS:
        flt = "all"
    qs = User.objects.select_related("shop")
    if q:
        qs = qs.filter(Q(email__icontains=q) | Q(display_name__icontains=q) | Q(username__icontains=q))
    if flt == "active":
        qs = qs.filter(is_active=True)
    elif flt == "suspended":
        qs = qs.filter(is_active=False)
    elif flt == "unverified":
        qs = qs.filter(email_verified=False)
    elif flt == "sellers":
        qs = qs.filter(shop__isnull=False)
    page = paginate(request, qs.order_by("-date_joined"), 25)
    counts = {"all": User.objects.count(), "active": User.objects.filter(is_active=True).count(),
              "suspended": User.objects.filter(is_active=False).count(),
              "unverified": User.objects.filter(email_verified=False).count(),
              "sellers": User.objects.filter(shop__isnull=False).count()}
    return render(request, "dashboard/admin/users.html", _ctx(request, page=page, q=q, flt=flt, counts=counts, owner=owner_email()))


@owner_required
def admin_user_detail(request, pk):
    target = get_object_or_404(User.objects.select_related("shop"), pk=pk)
    me = request.user
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "suspend":
            reason = request.POST.get("reason", "").strip()
            if target.pk == me.pk:
                messages.error(request, _("You cannot suspend your own account."))
            elif len(reason) < 3:
                messages.error(request, _("A reason is required."))
            else:
                target.is_active = False
                target.save(update_fields=["is_active"])
                _revoke_sessions(target)
                audit(me, "user.suspended", target, request, reason=reason[:300])
                messages.success(request, _("Account suspended. Its sessions were closed."))
        elif action == "reactivate":
            target.is_active = True
            target.save(update_fields=["is_active"])
            audit(me, "user.reactivated", target, request)
            messages.success(request, _("Account reactivated."))
        elif action == "verify_email":
            target.email_verified = True
            target.save(update_fields=["email_verified"])
            audit(me, "user.email_verified_by_admin", target, request)
            messages.success(request, _("Email marked as verified."))
        elif action == "logout_all":
            n = _revoke_sessions(target)
            audit(me, "user.sessions_closed_by_admin", target, request, count=n)
            messages.success(request, _("All sessions were closed."))
        return redirect("dashboard:admin_user_detail", pk=target.pk)

    shop = getattr(target, "shop", None)
    paid = Order.objects.filter(buyer=target, status="paid")
    last_suspension = (AuditLog.objects.filter(action="user.suspended", target_type="User", target_id=str(target.pk))
                       .order_by("-created_at").first())
    return render(request, "dashboard/admin/user_detail.html", _ctx(
        request, target=target, shop=shop, is_me=target.pk == me.pk,
        n_orders=paid.count(), spent=paid.aggregate(s=Sum("total"))["s"] or Decimal("0"),
        n_products=shop.products.count() if shop else 0,
        logins=LoginEvent.objects.filter(user=target)[:10],
        sessions=UserSession.objects.filter(user=target)[:10],
        history=AuditLog.objects.filter(target_type="User", target_id=str(target.pk)).select_related("actor")[:10],
        last_suspension=last_suspension if not target.is_active else None))


# ======================================================================
# PRODUITS ET MODÉRATION
# ======================================================================
PRODUCT_STATUSES = ("all", "pending", "approved", "suspended", "rejected", "draft", "archived")


@owner_required
def admin_products(request):
    status = request.GET.get("status", "all")
    if status not in PRODUCT_STATUSES:
        status = "all"
    q = request.GET.get("q", "").strip()
    if request.method == "POST":
        product = get_object_or_404(Product.objects.select_related("shop__user"), pk=request.POST.get("product_id"))
        action = request.POST.get("action")
        try:
            if action == "suspend":
                decide(product, request.user, "suspended", request.POST.get("reason", ""), request)
                messages.success(request, _("Product suspended."))
            elif action == "reinstate":
                decide(product, request.user, "reinstated", "", request)
                messages.success(request, _("Product reinstated."))
        except ModerationError as e:
            messages.error(request, str(e))
        return _next_or(request, "dashboard:admin_products")
    qs = Product.objects.select_related("shop", "category")
    if status != "all":
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(shop__name__icontains=q) | Q(slug__icontains=q))
    counts = dict(Product.objects.order_by().values_list("status").annotate(c=Count("id")))
    counts["all"] = sum(counts.values())
    return render(request, "dashboard/admin/products.html", _ctx(
        request, page=paginate(request, qs.order_by("-created_at"), 25), status=status, q=q, counts=counts,
        statuses=PRODUCT_STATUSES))


@owner_required
def admin_moderation(request):
    status = request.GET.get("status", "pending")
    qs = Product.objects.filter(status=status).select_related("shop", "category").order_by("created_at")
    return render(request, "dashboard/admin/moderation.html", _ctx(request, page=paginate(request, qs), status=status))


@owner_required
def admin_moderation_detail(request, pk):
    product = get_object_or_404(Product.objects.select_related("shop", "category").prefetch_related(
        "versions", "images", "decisions__moderator", "technologies"), pk=pk)
    if request.method == "POST":
        try:
            decide(product, request.user, request.POST.get("decision", ""), request.POST.get("reason", ""), request)
            messages.success(request, _("Decision recorded."))
            return redirect("dashboard:admin_moderation")
        except ModerationError as e:
            messages.error(request, str(e))
    return render(request, "dashboard/admin/moderation_detail.html", _ctx(request, product=product))


# ======================================================================
# COMMANDES, REVERSEMENTS, SIGNALEMENTS
# ======================================================================
@owner_required
def admin_orders(request):
    if request.method == "POST":
        try:
            refund_order(request.POST.get("order_id"), request.user, request)
            messages.success(request, _("Order refunded."))
        except (OrderError, Exception) as e:   # PaymentError et OrderError : message sûr
            messages.error(request, str(e) if isinstance(e, OrderError) else _("The refund failed. Check the provider dashboard."))
        return _next_or(request, "dashboard:admin_orders")
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    qs = Order.objects.select_related("buyer").prefetch_related("items")
    if status in dict(Order.STATUS):
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(buyer__email__icontains=q))
    return render(request, "dashboard/admin/orders.html", _ctx(
        request, page=paginate(request, qs, 25), status=status, q=q, statuses=Order.STATUS))


@owner_required
def admin_payouts(request):
    if request.method == "POST":
        action, pid = request.POST.get("action"), request.POST.get("payout_id")
        try:
            if action == "approve":
                approve_payout(pid, request.user, request)
            elif action == "paid":
                mark_paid(pid, request.user, request.POST.get("provider_ref", ""), request)
            elif action == "reject":
                reject_payout(pid, request.user, request.POST.get("note", ""), request)
            messages.success(request, _("Payout updated."))
        except PayoutError as e:
            messages.error(request, str(e))
        return redirect("dashboard:admin_payouts")
    qs = Payout.objects.select_related("shop")
    return render(request, "dashboard/admin/payouts.html", _ctx(request, page=paginate(request, qs)))


@owner_required
def admin_reports(request):
    if request.method == "POST":
        ProductReport.objects.filter(pk=request.POST.get("report_id")).update(status="closed")
        audit(request.user, "report.closed", None, request, id=request.POST.get("report_id"))
        return redirect("dashboard:admin_reports")
    page = paginate(request, ProductReport.objects.select_related("product", "reporter").filter(status=request.GET.get("status", "open")))
    return render(request, "dashboard/admin/reports.html", _ctx(request, page=page))


# ======================================================================
# OFFRES VENDEURS (page Tarifs)
# ======================================================================
@owner_required
def admin_plans(request):
    plans = SellerPlan.objects.annotate(n_shops=Count("shops")).order_by("sort_order", "pk")
    return render(request, "dashboard/admin/plans.html", _ctx(request, plans=plans))


@owner_required
def admin_plan_edit(request, pk=None):
    plan = get_object_or_404(SellerPlan, pk=pk) if pk else None
    form = PlanAdminForm(request.POST or None, plan=plan)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        audit(request.user, "plan.updated" if plan else "plan.created", saved, request,
              price_monthly=saved.price_monthly, price_yearly=saved.price_yearly, commission=saved.commission_rate,
              active=saved.is_active)
        messages.success(request, _("Plan saved. The pricing page is updated."))
        return redirect("dashboard:admin_plans")
    return render(request, "dashboard/admin/plan_form.html", _ctx(request, form=form, plan=plan))


# ======================================================================
# MESSAGES REÇUS (formulaire de contact)
# ======================================================================
@owner_required
def admin_messages(request):
    if request.method == "POST":
        msg = get_object_or_404(ContactMessage, pk=request.POST.get("message_id"))
        action = request.POST.get("action")
        if action == "toggle":
            msg.handled = not msg.handled
            msg.save(update_fields=["handled"])
        elif action == "delete":
            audit(request.user, "contact.deleted", msg, request, subject=msg.subject[:80])
            msg.delete()
            messages.success(request, _("Message deleted."))
        return _next_or(request, "dashboard:admin_messages")
    flt = request.GET.get("filter", "open")
    qs = ContactMessage.objects.all()
    if flt == "open":
        qs = qs.filter(handled=False)
    elif flt == "done":
        qs = qs.filter(handled=True)
    else:
        flt = "all"
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(email__icontains=q) | Q(subject__icontains=q) | Q(message__icontains=q))
    counts = {"open": ContactMessage.objects.filter(handled=False).count(), "done": ContactMessage.objects.filter(handled=True).count()}
    counts["all"] = counts["open"] + counts["done"]
    return render(request, "dashboard/admin/messages.html", _ctx(request, page=paginate(request, qs, 20), flt=flt, q=q, counts=counts))


# ======================================================================
# ANNONCES (notification dans l'application)
# ======================================================================
def _audience(audience, email=""):
    users = User.objects.filter(is_active=True)
    if audience == "sellers":
        return users.filter(shop__isnull=False)
    if audience == "buyers":
        return users.filter(licenses__isnull=False).distinct()
    if audience == "user":
        return users.filter(email__iexact=email.strip())
    return users


@owner_required
def admin_announce(request):
    form = AnnouncementForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        ids = list(_audience(d["audience"], d.get("user_email", "")).values_list("pk", flat=True))
        if not ids:
            messages.error(request, _("No recipient matches this audience."))
        else:
            batch = [Notification(user_id=i, kind="announcement", title=d["title"], body=d["body"], url=d["url"]) for i in ids]
            Notification.objects.bulk_create(batch, batch_size=500)
            audit(request.user, "announcement.sent", None, request, audience=d["audience"], count=len(ids), title=d["title"][:80])
            messages.success(request, _("Announcement sent to %(n)s user(s).") % {"n": len(ids)})
            return redirect("dashboard:admin_announce")
    sent = AuditLog.objects.filter(action="announcement.sent").order_by("-created_at")[:8]
    return render(request, "dashboard/admin/announce.html", _ctx(request, form=form, sent=sent))


# ======================================================================
# SÉCURITÉ ET JOURNAL
# ======================================================================
@owner_required
def admin_security(request):
    since = timezone.now() - timedelta(hours=24)
    last_day = LoginEvent.objects.filter(created_at__gte=since)
    kind = request.GET.get("kind", "failed")
    qs = LoginEvent.objects.select_related("user")
    if kind == "failed":
        qs = qs.filter(success=False)
    elif kind == "success":
        qs = qs.filter(success=True)
    else:
        kind = "all"
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(email__icontains=q) | Q(ip__icontains=q))
    failing = (last_day.filter(success=False).exclude(ip__isnull=True).order_by().values("ip")
               .annotate(n=Count("id")).order_by("-n")[:5])
    return render(request, "dashboard/admin/security.html", _ctx(
        request, page=paginate(request, qs, 40), kind=kind, q=q,
        failed_24h=last_day.filter(success=False).count(), ok_24h=last_day.filter(success=True).count(),
        n_sessions=UserSession.objects.count(), failing=failing))


@owner_required
def admin_audit(request):
    q = request.GET.get("q", "").strip()
    qs = AuditLog.objects.select_related("actor")
    if q:
        qs = qs.filter(Q(action__icontains=q) | Q(actor__email__icontains=q) | Q(target_id=q))
    return render(request, "dashboard/admin/audit.html", _ctx(request, page=paginate(request, qs, 40), q=q))


# ======================================================================
# ÉTAT DU SYSTÈME (lecture seule : jamais de valeur secrète, seulement « configuré / absent »)
# ======================================================================
@owner_required
def admin_system(request):
    from apps.core.crypto import encryption_available
    from apps.payments.registry import payments_enabled

    def row(label, value, state="muted", hint=""):
        return {"label": label, "value": value, "state": state, "hint": hint}

    yes, no = _("Configured"), _("Not configured")
    backend = settings.STORAGES["default"]["BACKEND"]
    if settings.S3_ENABLED:
        storage_row = row(_("Public images storage"), "S3", "ok", _("Images are served from the bucket address: it must allow public reads."))
    elif backend.endswith("DatabaseStorage"):
        storage_row = row(_("Public images storage"), _("Database (permanent)"), "ok")
    else:
        storage_row = row(_("Public images storage"), _("Server disk"), "warn", _("Erased at every deploy on Render. Use S3 or the database storage."))
    refs = list(Product.objects.exclude(cover="").values_list("cover", flat=True)[:2000]) + list(ProductImage.objects.values_list("image", flat=True)[:2000])
    lost = missing_media_names(refs)
    media_row = row(_("Product images"), _("%(ok)s found · %(lost)s missing") % {"ok": len(set(refs)) - len(lost), "lost": len(lost)},
                    "warn" if lost else "ok", _("Sellers must upload these images again. Run: python manage.py check_media") if lost else "")
    ok_or_warn = lambda flag: "ok" if flag else "warn"   # noqa: E731
    groups = [
        (_("Access"), [
            row(_("Administrator account"), owner_email(), "ok", _("Only this account (with a confirmed email) can open this console.")),
            row(_("Email confirmation required"), _("Yes") if settings.EMAIL_VERIFICATION_REQUIRED else _("No"),
                ok_or_warn(settings.EMAIL_VERIFICATION_REQUIRED)),
        ]),
        (_("Platform"), [
            row(_("Environment"), settings.ENVIRONMENT, "muted"),
            row(_("Debug mode"), _("On") if settings.DEBUG else _("Off"), "warn" if settings.DEBUG else "ok",
                _("Must be off in production.") if settings.DEBUG else ""),
            row(_("Site URL"), settings.SITE_URL, "muted"),
            row(_("Database"), connection.vendor, "muted"),
            row("Django / Python", f"{django.get_version()} / {platform.python_version()}", "muted"),
            row(_("Server time"), timezone.now().strftime("%Y-%m-%d %H:%M UTC"), "muted"),
        ]),
        (_("Services"), [
            row(_("Email provider (Brevo)"), yes if settings.BREVO_API_KEY else no, ok_or_warn(settings.BREVO_API_KEY)),
            row(_("Payments"), yes if payments_enabled() else _("Catalog mode (payments off)"), "ok" if payments_enabled() else "warn"),
            row(_("File storage (S3)"), yes if settings.S3_ENABLED else _("Database storage"), "ok" if settings.S3_ENABLED else "muted"),
            row(_("Redis / background tasks"), yes if settings.CELERY_ENABLED else no, "ok" if settings.CELERY_ENABLED else "muted"),
            storage_row, media_row,
            row(_("Identity documents encryption"), yes if encryption_available() else no, ok_or_warn(encryption_available())),
            row(_("Error monitoring (Sentry)"), yes if settings.SENTRY_DSN else no, "ok" if settings.SENTRY_DSN else "muted"),
        ]),
        (_("Data"), [
            row(_("Users"), User.objects.count()), row(_("Products"), Product.objects.count()),
            row(_("Orders"), Order.objects.count()), row(_("Audit entries"), AuditLog.objects.count()),
        ]),
    ]
    return render(request, "dashboard/admin/system.html", _ctx(request, groups=groups))
