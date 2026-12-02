"""Formulaires de la console d'administration (offres vendeurs, annonces). Aucun modèle nouveau : pas de migration."""
from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.sellers.models import SellerPlan

MAX_FEATURES = 20


class PlanAdminForm(forms.Form):
    """Crée ou modifie une offre vendeur : la page Tarifs lit directement ces valeurs.
    La commission est saisie en pourcentage ; elle est figée à chaque achat, donc un changement ne touche que les ventes futures."""
    code = forms.SlugField(label=_("Code"), max_length=50, required=False, help_text=_("Identifier used in URLs. Cannot be changed later."))
    name = forms.CharField(label=_("Name"), max_length=40)
    tagline = forms.CharField(label=_("Tagline"), max_length=160, required=False)
    price_monthly = forms.DecimalField(label=_("Monthly price"), min_value=Decimal("0"), max_value=Decimal("99999.99"), decimal_places=2, max_digits=7)
    price_yearly = forms.DecimalField(label=_("Yearly price"), min_value=Decimal("0"), max_value=Decimal("99999.99"), decimal_places=2, max_digits=7)
    commission_percent = forms.DecimalField(label=_("Commission per sale (%)"), min_value=Decimal("0"), max_value=Decimal("50"), decimal_places=2, max_digits=5)
    features_text = forms.CharField(label=_("Included features (one per line)"), widget=forms.Textarea(attrs={"rows": 6}), required=False)
    sort_order = forms.IntegerField(label=_("Display order"), min_value=0, max_value=999, initial=0)
    is_featured = forms.BooleanField(label=_("Highlight as popular"), required=False)
    is_active = forms.BooleanField(label=_("Visible on the pricing page"), required=False, initial=True)
    contact_only = forms.BooleanField(label=_("Contact us instead of buying"), required=False)

    def __init__(self, *args, plan=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.plan = plan
        if plan is not None and not self.is_bound:
            self.initial = {
                "code": plan.code, "name": plan.name, "tagline": plan.tagline, "price_monthly": plan.price_monthly,
                "price_yearly": plan.price_yearly, "commission_percent": (plan.commission_rate * 100).quantize(Decimal("0.01")),
                "features_text": "\n".join(plan.features or []), "sort_order": plan.sort_order,
                "is_featured": plan.is_featured, "is_active": plan.is_active, "contact_only": plan.contact_only,
            }
        if plan is not None:
            self.fields["code"].disabled = True      # le code identifie l'offre : on ne le change pas

    def clean_code(self):
        if self.plan is not None:
            return self.plan.code
        code = (self.cleaned_data.get("code") or "").strip().lower()
        if not code:
            raise forms.ValidationError(_("A code is required."))
        if SellerPlan.objects.filter(code=code).exists():
            raise forms.ValidationError(_("This code is already used."))
        return code

    def clean_features_text(self):
        lines = [ln.strip() for ln in (self.cleaned_data.get("features_text") or "").splitlines() if ln.strip()]
        if len(lines) > MAX_FEATURES:
            raise forms.ValidationError(_("At most %(n)s features.") % {"n": MAX_FEATURES})
        if any(len(ln) > 120 for ln in lines):
            raise forms.ValidationError(_("Each feature must be 120 characters or fewer."))
        return "\n".join(lines)

    def save(self):
        d = self.cleaned_data
        plan = self.plan or SellerPlan(code=d["code"])
        plan.name, plan.tagline = d["name"], d["tagline"]
        plan.price_monthly, plan.price_yearly = d["price_monthly"], d["price_yearly"]
        plan.commission_rate = (d["commission_percent"] / Decimal("100")).quantize(Decimal("0.0001"))
        plan.features = [ln for ln in d["features_text"].splitlines() if ln]
        plan.sort_order = d["sort_order"]
        plan.is_featured, plan.is_active, plan.contact_only = d["is_featured"], d["is_active"], d["contact_only"]
        plan.save()
        return plan


class AnnouncementForm(forms.Form):
    """Annonce affichée dans les notifications des utilisateurs choisis (pas d'e-mail envoyé)."""
    AUDIENCES = [("all", _("All active users")), ("sellers", _("Sellers")), ("buyers", _("Buyers")), ("user", _("One user (by email)"))]
    audience = forms.ChoiceField(label=_("Audience"), choices=AUDIENCES, initial="all")
    user_email = forms.EmailField(label=_("User email"), required=False)
    title = forms.CharField(label=_("Title"), max_length=160)
    body = forms.CharField(label=_("Message"), max_length=500, required=False, widget=forms.Textarea(attrs={"rows": 4}))
    url = forms.CharField(label=_("Link (optional)"), max_length=300, required=False, help_text=_("A page of this site, e.g. /pricing/"))

    def clean_url(self):
        url = (self.cleaned_data.get("url") or "").strip()
        if url and (not url.startswith("/") or url.startswith("//")):
            raise forms.ValidationError(_("Use a path of this site that starts with a single “/”."))
        return url

    def clean(self):
        data = super().clean()
        if data.get("audience") == "user" and not data.get("user_email"):
            self.add_error("user_email", _("Enter the user's email."))
        return data
