"""Affiliation : un lien par utilisateur, clics, commandes attribuées, commissions et retraits.

La commission affilié est prise sur la commission de la plateforme : le gain du vendeur ne change pas."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Affiliate(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="affiliate")
    code = models.SlugField(max_length=32, unique=True)
    payout_email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.code


class AffiliateDay(models.Model):
    """Clics agrégés par jour : aucune adresse IP ni identité de visiteur n'est enregistrée."""
    affiliate = models.ForeignKey(Affiliate, on_delete=models.CASCADE, related_name="days")
    day = models.DateField()
    clicks = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["affiliate", "day"], name="uniq_affiliate_day")]


class Referral(models.Model):
    order = models.OneToOneField("orders.Order", on_delete=models.CASCADE, related_name="referral")
    affiliate = models.ForeignKey(Affiliate, on_delete=models.PROTECT, related_name="referrals")
    created_at = models.DateTimeField(auto_now_add=True)


class AffiliatePayout(models.Model):
    STATUS = [("requested", _("Requested")), ("paid", _("Paid")), ("rejected", _("Rejected"))]
    affiliate = models.ForeignKey(Affiliate, on_delete=models.PROTECT, related_name="payouts")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    destination = models.EmailField()
    status = models.CharField(max_length=10, choices=STATUS, default="requested")
    provider_ref = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class AffiliateCommission(models.Model):
    STATUS = [("earned", _("Earned")), ("cancelled", _("Cancelled"))]
    order = models.OneToOneField("orders.Order", on_delete=models.PROTECT, related_name="affiliate_commission")
    affiliate = models.ForeignKey(Affiliate, on_delete=models.PROTECT, related_name="commissions")
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    currency = models.CharField(max_length=3, default="USD")
    status = models.CharField(max_length=10, choices=STATUS, default="earned")
    payout = models.ForeignKey(AffiliatePayout, null=True, blank=True, on_delete=models.SET_NULL, related_name="commissions")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
