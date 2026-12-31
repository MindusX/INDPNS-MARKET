from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from apps.core.permissions import owner_required
from apps.core.ratelimit import ratelimit
from apps.core.services import audit
from apps.dashboard.navigation import context
from apps.dashboard.views import paginate

from . import services
from .models import Affiliate, AffiliatePayout


@login_required
@ratelimit("affiliate", limit=30, window=600)
def dashboard(request):
    affiliate = Affiliate.objects.filter(user=request.user).first()
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "create":
                if request.POST.get("accept") != "on":
                    raise services.AffiliateError(_("Accept the program terms to create your link."))
                services.create_affiliate(request.user)
                messages.success(request, _("Your affiliate link is ready."))
            elif affiliate and action == "email":
                email = request.POST.get("payout_email", "").strip()
                try:
                    validate_email(email)
                except ValidationError:
                    raise services.AffiliateError(_("Enter a valid email address.")) from None
                affiliate.payout_email = email
                affiliate.save(update_fields=["payout_email"])
                audit(request.user, "affiliate.payout_email", affiliate, request)
                messages.success(request, _("Saved."))
            elif affiliate and action == "payout":
                services.request_payout(affiliate)
                messages.success(request, _("Payout requested."))
        except services.AffiliateError as e:
            messages.error(request, str(e))
        return redirect("dashboard:affiliate")
    extra = {"affiliate": affiliate, "share": int(services.share() * 100), "cookie_days": settings.AFFILIATE_COOKIE_DAYS,
             "hold_days": settings.PAYOUT_HOLD_DAYS, "minimum": settings.MIN_PAYOUT_AMOUNT}
    if affiliate:
        extra.update(stats=services.summary(affiliate), link=f"{settings.SITE_URL}/?ref={affiliate.code}",
                     page=paginate(request, affiliate.commissions.select_related("order", "payout")),
                     payouts=affiliate.payouts.all()[:10])
    return render(request, "dashboard/affiliate.html", context(request, "buyer", **extra))


@owner_required
def admin_affiliates(request):
    if request.method == "POST":
        try:
            if request.POST.get("action") == "toggle":
                affiliate = Affiliate.objects.get(pk=request.POST.get("affiliate_id"))
                affiliate.is_active = not affiliate.is_active
                affiliate.save(update_fields=["is_active"])
                audit(request.user, "affiliate.toggled", affiliate, request, active=affiliate.is_active)
            else:
                services.process_payout(request.POST.get("payout_id"), request.POST.get("action"), request.user,
                                        request.POST.get("provider_ref", "").strip(), request)
            messages.success(request, _("Saved."))
        except (services.AffiliateError, Affiliate.DoesNotExist, AffiliatePayout.DoesNotExist, ValueError) as e:
            messages.error(request, str(e))
        return redirect("dashboard:admin_affiliates")
    page = paginate(request, Affiliate.objects.select_related("user").order_by("-created_at"))
    rows = [(a, services.summary(a)) for a in page]
    payouts = AffiliatePayout.objects.filter(status="requested").select_related("affiliate__user")
    return render(request, "dashboard/admin/affiliates.html", context(request, "admin", page=page, rows=rows, payouts=payouts))
