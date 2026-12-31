import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core.services import audit
from apps.core.utils import money

from .models import Affiliate, AffiliateCommission, AffiliateDay, AffiliatePayout, Referral

COOKIE = "im_ref"
ZERO = Decimal("0.00")


class AffiliateError(Exception):
    pass


def share():
    return min(max(Decimal(str(settings.AFFILIATE_COMMISSION_SHARE)), ZERO), Decimal("1"))


def create_affiliate(user):
    existing = Affiliate.objects.filter(user=user).first()
    if existing:
        return existing
    for _attempt in range(5):
        try:
            with transaction.atomic():
                return Affiliate.objects.create(user=user, code=secrets.token_hex(4))
        except IntegrityError:
            existing = Affiliate.objects.filter(user=user).first()
            if existing:
                return existing
    raise AffiliateError(_("Could not create your link. Try again."))


def record_click(affiliate):
    row, created = AffiliateDay.objects.get_or_create(affiliate=affiliate, day=timezone.localdate(), defaults={"clicks": 1})
    if not created:
        AffiliateDay.objects.filter(pk=row.pk).update(clicks=F("clicks") + 1)


def attach_referral(order, request):
    """Attribue la commande au dernier lien suivi (cookie signé). Jamais à soi-même."""
    code = request.get_signed_cookie(COOKIE, default=None, max_age=settings.AFFILIATE_COOKIE_DAYS * 86400)
    if not code or order.total <= 0:
        return
    affiliate = Affiliate.objects.filter(code=code, is_active=True).exclude(user=order.buyer).first()
    if affiliate:
        Referral.objects.get_or_create(order=order, defaults={"affiliate": affiliate})


def record_commission(order):
    """Appelée quand une commande est payée (idempotent : une commission par commande)."""
    referral = Referral.objects.select_related("affiliate").filter(order=order).first()
    if referral is None or not referral.affiliate.is_active:
        return
    platform = order.items.aggregate(s=Sum("commission_amount"))["s"] or ZERO
    amount = money(platform * share())
    if amount > 0:
        AffiliateCommission.objects.get_or_create(order=order, defaults={"affiliate": referral.affiliate, "amount": amount, "currency": order.currency})


def cancel_commission(order):
    """Commande remboursée : la commission est annulée, sauf si elle a déjà été versée."""
    commission = AffiliateCommission.objects.select_related("payout").filter(order=order, status="earned").first()
    if commission is None:
        return
    payout = commission.payout
    if payout and payout.status == "paid":
        return
    commission.status, commission.payout = "cancelled", None
    commission.save(update_fields=["status", "payout"])
    if payout:
        payout.amount -= commission.amount
        if payout.amount <= 0:
            payout.status, payout.amount, payout.processed_at = "rejected", ZERO, timezone.now()
        payout.save(update_fields=["amount", "status", "processed_at"])


def _available(affiliate):
    cutoff = timezone.now() - timedelta(days=settings.PAYOUT_HOLD_DAYS)
    return AffiliateCommission.objects.filter(affiliate=affiliate, status="earned", payout__isnull=True, created_at__lte=cutoff)


def summary(affiliate):
    def total(qs):
        return qs.aggregate(s=Sum("amount"))["s"] or ZERO
    earned = AffiliateCommission.objects.filter(affiliate=affiliate, status="earned")
    available = total(_available(affiliate))
    requested = total(earned.filter(payout__status="requested"))
    paid = total(earned.filter(payout__status="paid"))
    return {"clicks": affiliate.days.aggregate(s=Sum("clicks"))["s"] or 0, "sales": earned.count(),
            "available": available, "requested": requested, "paid": paid,
            "pending": total(earned) - available - requested - paid}


@transaction.atomic
def request_payout(affiliate):
    affiliate = Affiliate.objects.select_for_update().get(pk=affiliate.pk)
    if not affiliate.is_active:
        raise AffiliateError(_("Your affiliate account is suspended."))
    if not affiliate.payout_email:
        raise AffiliateError(_("Add your PayPal email first."))
    rows = list(_available(affiliate).select_for_update())
    amount = sum((r.amount for r in rows), ZERO)
    minimum = Decimal(str(settings.MIN_PAYOUT_AMOUNT))
    if amount < minimum:
        raise AffiliateError(_("Minimum payout is %(m)s.") % {"m": minimum})
    payout = AffiliatePayout.objects.create(affiliate=affiliate, amount=amount, destination=affiliate.payout_email)
    AffiliateCommission.objects.filter(pk__in=[r.pk for r in rows]).update(payout=payout)
    return payout


@transaction.atomic
def process_payout(payout_id, action, admin_user, provider_ref="", request=None):
    payout = AffiliatePayout.objects.select_for_update().get(pk=payout_id)
    if payout.status != "requested":
        raise AffiliateError(_("This payout was already processed."))
    if action == "paid":
        if not provider_ref:
            raise AffiliateError(_("Enter the provider reference."))
        payout.status, payout.provider_ref = "paid", provider_ref
    elif action == "reject":
        payout.status = "rejected"
        payout.commissions.update(payout=None)
    else:
        raise AffiliateError(_("Unknown action."))
    payout.processed_at = timezone.now()
    payout.save()
    audit(admin_user, f"affiliate.payout_{payout.status}", payout, request, amount=str(payout.amount))
