from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Sum
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts.forms import ProfileForm
from apps.accounts.models import LoginEvent, UserSession
from apps.commissions.models import LedgerEntry
from apps.commissions.services import seller_available, seller_balance
from apps.core.permissions import seller_required
from apps.core.utils import set_language_cookie
from apps.core.storage import missing_media_names
from apps.core.ratelimit import ratelimit
from apps.core.services import audit
from apps.licenses.models import License
from apps.notifications.models import Notification
from apps.orders.models import Order, OrderItem
from apps.payouts.models import Payout
from apps.payouts.services import PayoutError, request_payout
from apps.licenses.models import ProductLicensePrice
from apps.products.forms import (DescriptionForm, GalleryForm, MediaForm, OpenSourceForm, PricingForm, ProjectForm,
                                 RepositoryForm, VersionForm)
from apps.products.models import Favorite, Product, ProductImage
from apps.products.services import (ProductHasSales, add_version, delete_product, first_incomplete_step, publish_product,
                                    set_open_source_price, step_complete, submission_problems)
from apps.reviews.models import Review
from apps.sellers.forms import ShopForm, ShopLogoForm

from .navigation import context


def paginate(request, qs, n=20):
    return Paginator(qs, n).get_page(request.GET.get("page"))


@login_required
def home(request):
    u = request.user
    # Le propriétaire arrive comme tout le monde : l'administration s'ouvre via le bouton « Admin panel » (barrière mot de passe).
    if u.is_seller:
        return redirect("dashboard:seller_home")
    return redirect("dashboard:buyer_home")


@login_required
@require_POST
def set_theme(request):
    t = request.POST.get("theme")
    if t in ("light", "dark", "system"):
        request.user.theme = t
        request.user.save(update_fields=["theme"])
    return JsonResponse({"ok": True})


# ======================= BUYER =======================
@login_required
def buyer_home(request):
    u = request.user
    return render(request, "dashboard/buyer/home.html", context(request, "buyer",
        n_licenses=License.objects.filter(buyer=u, revoked_at__isnull=True).count(),
        n_orders=Order.objects.filter(buyer=u, status="paid").count(),
        n_favorites=Favorite.objects.filter(user=u).count(),
        recent=License.objects.filter(buyer=u).select_related("product", "license_type")[:5]))


@login_required
def buyer_library(request):
    lics = License.objects.filter(buyer=request.user).select_related("product__shop", "license_type").prefetch_related("product__versions", "review")
    rows = [{"license": l, "versions": [v for v in l.product.versions.all() if v.is_safe],
             "reviewed": hasattr(l, "review")} for l in paginate(request, lics, 12)]
    return render(request, "dashboard/buyer/library.html", context(request, "buyer", rows=rows, page=paginate(request, lics, 12)))


@login_required
def buyer_orders(request):
    page = paginate(request, Order.objects.filter(buyer=request.user).prefetch_related("items"))
    return render(request, "dashboard/buyer/orders.html", context(request, "buyer", page=page))


@login_required
def buyer_order(request, number):
    order = get_object_or_404(Order.objects.prefetch_related("items__product"), number=number, buyer=request.user)
    return render(request, "dashboard/buyer/order_detail.html", context(request, "buyer", order=order))


@login_required
def buyer_favorites(request):
    page = paginate(request, Favorite.objects.filter(user=request.user, product__status="approved").select_related("product__shop"), 24)
    return render(request, "dashboard/buyer/favorites.html", context(request, "buyer", page=page))


@login_required
def buyer_reviews(request):
    page = paginate(request, Review.objects.filter(user=request.user).select_related("product"))
    return render(request, "dashboard/buyer/reviews.html", context(request, "buyer", page=page))


@login_required
def buyer_notifications(request):
    if request.method == "POST":
        Notification.objects.filter(user=request.user, read_at__isnull=True).update(read_at=timezone.now())
        return redirect("dashboard:buyer_notifications")
    page = paginate(request, Notification.objects.filter(user=request.user))
    return render(request, "dashboard/buyer/notifications.html", context(request, "buyer", page=page))


@login_required
def buyer_security(request):
    u = request.user
    return render(request, "dashboard/buyer/security.html", context(request, "buyer",
        sessions=UserSession.objects.filter(user=u), current_key=request.session.session_key,
        events=LoginEvent.objects.filter(user=u)[:15]))


@login_required
@ratelimit("settings", limit=30, window=600)
def user_settings(request):
    """Page Paramètres (même organisation que Mindus Forge) : une section, un formulaire."""
    u = request.user
    if request.method == "POST":
        action = request.POST.get("action")
        response = redirect("dashboard:settings")
        if action == "identity":
            name = " ".join(request.POST.get("display_name", "").split())[:80]
            if len(name) < 2:
                messages.error(request, _("Please enter at least 2 characters."))
                return response
            u.display_name = name
            u.save(update_fields=["display_name"])
        elif action == "preferences":
            theme, lang = request.POST.get("theme"), request.POST.get("language")
            if theme in dict(u.THEME_CHOICES):
                u.theme = theme
            if lang in dict(settings.LANGUAGES):
                u.preferred_language = lang
                set_language_cookie(response, lang)
                from apps.core.autotranslate import prepare
                prepare(lang)
                translation.activate(lang)          # le message de confirmation sort dans la nouvelle langue
            u.save(update_fields=["theme", "preferred_language"])
        elif action == "notifications":
            u.marketing_consent = request.POST.get("marketing_consent") == "on"
            u.save(update_fields=["marketing_consent"])
        else:
            return response
        audit(u, f"user.settings_{action}", u, request)
        messages.success(request, _("Saved."))
        return response
    return render(request, "dashboard/buyer/settings.html", context(request, "buyer",
        sessions=UserSession.objects.filter(user=u), current_key=request.session.session_key,
        events=LoginEvent.objects.filter(user=u)[:5]))


# Textes affichés par static/js/modules/profile.js (envoi des images, recadrage, cadrage de la couverture)
def profile_js_texts():
    return {
        "photoUpdated": _("Photo updated"), "coverUpdated": _("Cover updated"), "photoRemoved": _("Photo removed"),
        "coverRemoved": _("Cover removed"), "positionSaved": _("Position saved"), "uploadFailed": _("Upload failed. Please try again."),
        "invalidImage": _("This file is not a valid image."), "error": _("Something went wrong."), "linkCopied": _("Link copied"),
        "confirmRemoveAvatar": _("Remove your profile photo?"), "confirmRemoveCover": _("Remove your cover image?"),
        "cropTitle": _("Crop your photo"), "zoom": _("Zoom"), "cancel": _("Cancel"), "save": _("Save"), "savePhoto": _("Save photo"),
        "dragHint": _("Drag the image to reposition it"), "noReposition": _("This image is already fully visible."),
        "changeCover": _("Change cover"), "addCover": _("Add a cover"),
    }


@login_required
@ratelimit("profile", limit=40, window=600)
def buyer_profile(request):
    """Profil avancé : identité publique, photo, couverture, liens, visibilité (multipart)."""
    form = ProfileForm(request.POST or None, request.FILES or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        audit(user, "user.profile_updated", user, request, public=user.profile_public)
        messages.success(request, _("Profile saved."))
        return redirect("dashboard:buyer_profile")
    if request.method == "POST":
        messages.error(request, _("Please fix the highlighted fields."))
    return render(request, "dashboard/buyer/profile.html", context(request, "buyer", form=form, profile_user=request.user, pf_i18n=profile_js_texts(),
                   profile_url=request.build_absolute_uri(request.user.get_public_url()) if request.user.username else ""))


# ======================= SELLER =======================
@seller_required
def seller_home(request):
    shop = request.user.shop
    items = OrderItem.objects.filter(shop=shop, order__status="paid")
    agg = items.aggregate(n=Count("id"), gross=Sum("unit_price"), net=Sum("seller_amount"))
    by_status = dict(Product.objects.filter(shop=shop).values_list("status").annotate(c=Count("id")))
    return render(request, "dashboard/seller/home.html", context(request, "seller", shop=shop,
        n_sales=agg["n"] or 0, gross=agg["gross"] or Decimal("0"), net=agg["net"] or Decimal("0"),
        balance=seller_balance(shop), available=seller_available(shop), by_status=by_status,
        problems_hint=not shop.is_payout_eligible))


@seller_required
def seller_shop(request):
    shop = request.user.shop
    form = ShopForm(request.POST or None, instance=shop, prefix="s")
    lform = ShopLogoForm(request.POST or None, request.FILES or None, instance=shop, prefix="l")
    if request.method == "POST":
        f = lform if "l-logo" in request.FILES else form
        if f.is_valid():
            f.save()
            messages.success(request, _("Shop updated."))
            return redirect("dashboard:seller_shop")
    return render(request, "dashboard/seller/shop.html", context(request, "seller", form=form, lform=lform, shop=shop))


@seller_required
def seller_products(request):
    page = paginate(request, Product.objects.filter(shop=request.user.shop))
    return render(request, "dashboard/seller/products.html", context(request, "seller", page=page))


STEPS = [("project", _("Project")), ("description", _("Description")), ("media", _("Media and files")),
         ("pricing", _("Price and license")), ("review", _("Review and publish"))]
STEP_ALIASES = {"info": "project", "tech": "description", "files": "media"}      # anciennes adresses conservées


def _wizard_context(product, step):
    """Étapes avec leur état : faite, courante, ou verrouillée (brouillon dont une étape précédente est incomplète)."""
    items, open_so_far = [], True
    draft = product is None or product.status in ("draft", "rejected")
    for key, label in STEPS:
        done = bool(product) and key != "review" and step_complete(product, key)
        unlocked = not draft or (product is not None and open_so_far) or key == "project"
        items.append({"key": key, "label": label, "done": done, "locked": not unlocked, "current": key == step})
        open_so_far = open_so_far and done
    keys = [k for k, _l in STEPS]
    i = keys.index(step)
    return {"wizard": items, "step_number": i + 1, "step_total": len(keys), "progress": int((i + 1) * 100 / len(keys)),
            "prev_step": keys[i - 1] if i else None, "next_step": keys[i + 1] if i + 1 < len(keys) else None,
            "step_done": bool(product) and step != "review" and step_complete(product, step)}


@seller_required
def product_new(request):
    form = ProjectForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        from apps.core.utils import unique_slug
        p = form.save(commit=False)
        p.shop, p.slug = request.user.shop, unique_slug(Product, p.title, max_len=70)
        p.save()
        return redirect("dashboard:product_edit", pk=p.pk, step="description")
    return render(request, "dashboard/seller/product_edit.html",
                  context(request, "seller", form=form, product=None, step="project", editable=True, **_wizard_context(None, "project")))


@seller_required
def product_edit(request, pk, step="project"):
    product = get_object_or_404(Product.objects.prefetch_related("versions", "images"), pk=pk, shop=request.user.shop)
    step = STEP_ALIASES.get(step, step)
    keys = [s for s, _l in STEPS]
    if step not in keys:
        raise Http404
    # pas de saut d'étape : un brouillon revient à la première étape incomplète
    if product.status in ("draft", "rejected"):
        first = first_incomplete_step(product)
        if keys.index(step) > keys.index(first):
            messages.warning(request, _("Complete this step before moving on."))
            return redirect("dashboard:product_edit", pk=product.pk, step=first)
    editable, form, extra = True, None, {}
    action = request.POST.get("action", "")

    def go(to, message=_("Saved.")):
        messages.success(request, message)
        return redirect("dashboard:product_edit", pk=product.pk, step=to)

    if step in ("project", "description"):
        Form = ProjectForm if step == "project" else DescriptionForm
        if request.method == "POST":
            form = Form(request.POST, request.FILES, instance=product)
            if form.is_valid():
                form.save()
                return go(keys[keys.index(step) + 1])
            product.refresh_from_db()
        else:
            form = Form(instance=product)
    elif step == "media":
        def bound(name):
            return (request.POST, request.FILES) if request.method == "POST" and action == name else (None, None)
        cover_form = MediaForm(*bound("cover"), instance=product)
        gform = GalleryForm(*bound("gallery"))
        vform = VersionForm(*bound("file"))
        rform = RepositoryForm(*bound("repository"), instance=product)
        if action == "cover" and cover_form.is_valid():
            cover_form.save()
            return go("media")
        if action == "gallery" and gform.is_valid():
            img = gform.save(commit=False)
            img.product = product
            img.save()
            return go("media")
        if action == "file" and vform.is_valid():
            add_version(product, vform.cleaned_data["file"], vform.cleaned_data["version"], vform.cleaned_data["changelog"])
            return go("media", _("File uploaded. It is checked before it can be published."))
        if action == "repository" and rform.is_valid():
            rform.save()
            return go("media")
        names = ([product.cover.name] if product.cover else []) + [i.image.name for i in product.images.all()]
        extra.update(cover_form=cover_form, gform=gform, vform=vform, rform=rform,
                     missing_media=missing_media_names(names))      # fichiers perdus (ancien disque éphémère) : à renvoyer
    elif step == "pricing":
        if product.is_open_source:
            form = OpenSourceForm(request.POST or None, instance=product)
            if request.method == "POST" and form.is_valid():
                form.save()
                set_open_source_price(product)
                return go("review")
        else:
            form = PricingForm(request.POST or None, product=product)
            if request.method == "POST" and form.is_valid():
                form.save()
                return go("review", _("Pricing saved."))
    elif step == "review":
        extra["problems"] = submission_problems(product)
        extra["prices"] = ProductLicensePrice.objects.filter(product=product).select_related("license_type")
        if request.method == "POST":
            if product.status not in ("draft", "rejected", "pending", "archived"):
                raise PermissionDenied
            problems = publish_product(product)
            if problems:
                messages.error(request, _("Please fix the issues below before publishing."))
            else:
                audit(request.user, "product.published", product, request)
                messages.success(request, _("Your product is live. Buyers can purchase it now."))
                return redirect("dashboard:seller_products")
            extra["problems"] = problems
    return render(request, "dashboard/seller/product_edit.html",
                  context(request, "seller", product=product, step=step, form=form, editable=editable,
                          **_wizard_context(product, step), **extra))


@seller_required
@require_POST
def product_image_delete(request, pk, image_id):
    product = get_object_or_404(Product, pk=pk, shop=request.user.shop)
    ProductImage.objects.filter(pk=image_id, product=product).delete()
    return redirect("dashboard:product_edit", pk=pk, step="media")


@seller_required
@require_POST
def product_archive(request, pk):
    product = get_object_or_404(Product, pk=pk, shop=request.user.shop)
    if product.status == "suspended":
        raise PermissionDenied      # une suspension décidée par l'équipe ne se contourne pas
    product.status = "archived"
    product.save(update_fields=["status", "updated_at"])
    audit(request.user, "product.archived", product, request)
    messages.success(request, _("Product archived. Existing buyers keep their access."))
    return redirect("dashboard:seller_products")


@seller_required
@require_POST
def product_delete(request, pk):
    """Suppression par le propriétaire. Un produit déjà vendu est archivé (les acheteurs gardent leur accès)."""
    product = get_object_or_404(Product, pk=pk, shop=request.user.shop)
    title = product.title
    try:
        delete_product(product)
    except ProductHasSales:
        if product.status not in ("archived", "suspended"):
            product.status = "archived"
            product.save(update_fields=["status", "updated_at"])
        audit(request.user, "product.archived", product, request, reason="has sales")
        messages.warning(request, _("“%(t)s” has already been purchased, so it cannot be erased. It was removed from the store (archived) and existing buyers keep their access.") % {"t": title})
    else:
        audit(request.user, "product.deleted", None, request, title=title[:100])
        messages.success(request, _("“%(t)s” was deleted.") % {"t": title})
    return redirect("dashboard:seller_products")


@seller_required
@require_POST
def product_restore(request, pk):
    """Remet en vente un produit archivé (mêmes contrôles automatiques que pour une publication)."""
    product = get_object_or_404(Product, pk=pk, shop=request.user.shop)
    if product.status != "archived":
        raise PermissionDenied
    problems = publish_product(product)
    if problems:
        messages.error(request, " ".join(str(p) for p in problems))
        return redirect("dashboard:product_edit", pk=product.pk, step="review")
    audit(request.user, "product.published", product, request)
    messages.success(request, _("Your product is live again."))
    return redirect("dashboard:seller_products")


@seller_required
def seller_sales(request):
    page = paginate(request, OrderItem.objects.filter(shop=request.user.shop, order__status__in=("paid", "refunded")).select_related("order", "product").order_by("-order__created_at"))
    return render(request, "dashboard/seller/sales.html", context(request, "seller", page=page))


@seller_required
def seller_revenue(request):
    shop = request.user.shop
    page = paginate(request, LedgerEntry.objects.filter(shop=shop))
    return render(request, "dashboard/seller/revenue.html", context(request, "seller", page=page, balance=seller_balance(shop), available=seller_available(shop), shop=shop))


@seller_required
def seller_payouts(request):
    shop = request.user.shop
    if request.method == "POST":
        try:
            request_payout(shop, request.POST.get("amount", "0"))
            messages.success(request, _("Payout requested."))
        except (PayoutError, ArithmeticError, ValueError) as e:
            messages.error(request, str(e) if isinstance(e, PayoutError) else _("Invalid amount."))
        return redirect("dashboard:seller_payouts")
    method = shop.payout_methods.filter(status="connected", payouts_enabled=True).order_by("-is_default", "kind").first()
    return render(request, "dashboard/seller/payouts.html", context(request, "seller", shop=shop, page=paginate(request, Payout.objects.filter(shop=shop)),
                                                                     available=seller_available(shop), method=method))


@seller_required
def seller_reviews(request):
    page = paginate(request, Review.objects.filter(product__shop=request.user.shop).select_related("product", "user"))
    return render(request, "dashboard/seller/reviews.html", context(request, "seller", page=page))


@seller_required
def seller_verification(request):
    shop = request.user.shop
    if request.method == "POST" and shop.verification_status in ("none", "rejected"):
        shop.verification_status = "pending"
        shop.save(update_fields=["verification_status"])
        audit(request.user, "seller.verification_requested", shop, request)
        messages.success(request, _("Verification requested. Our team will review your shop."))
        return redirect("dashboard:seller_verification")
    return render(request, "dashboard/seller/verification.html", context(request, "seller", shop=shop))


# L'espace Administration (réservé au propriétaire) vit dans views_admin.py et views_kyc.py.
