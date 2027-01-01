import io
import json
import random
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.db import connection
from django.http import Http404, HttpResponse, HttpResponseNotModified, JsonResponse
from django.shortcuts import redirect, render
from django.template import TemplateDoesNotExist
from django.templatetags.static import static
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from django.views.i18n import set_language

from apps.affiliates.services import share as affiliate_share
from apps.catalog.models import Category
from apps.products.models import Favorite, Product
from apps.sellers.models import Shop

from .forms import ContactForm
from .ratelimit import ratelimit

STATIC_PAGES = {"about", "mission", "help", "faq", "docs", "how-to-buy", "how-to-sell", "license-guide", "affiliate"}
LEGAL_PAGES = {
    "privacy": "Privacy Policy", "terms": "Terms of Service", "seller-terms": "Seller Terms", "cookies": "Cookie Policy",
    "refund": "Refund Policy", "ip": "Intellectual Property", "report": "Report Content", "retention": "Data Retention",
}


def home(request):
    base = Product.objects.public().with_stats().select_related("shop", "category")
    # « Mis en avant » : sélection mélangée à chaque visite (produits avec visuel d'abord)
    featured_ids = list(base.exclude(cover="").values_list("pk", flat=True)[:60])
    random.shuffle(featured_ids)
    featured_map = {p.pk: p for p in base.filter(pk__in=featured_ids[:6])}
    newest_12 = list(base.order_by("-published_at")[:12])
    ctx = {
        "today": timezone.localdate(),
        "featured": [featured_map[i] for i in featured_ids[:6] if i in featured_map],
        "new_today": newest_12,
        "chips": Category.objects.filter(parent__isnull=True, is_active=True).order_by("order", "name")[:12],
        "fav_ids": set(),
        "popular": base.filter(sales_count__gt=0).order_by("-sales_count")[:8],
        "newest": base.order_by("-published_at")[:8],
        "top_rated": base.filter(review_count__gt=0).order_by("-avg_rating", "-review_count")[:8],
        "categories": Category.objects.filter(parent__isnull=True, is_active=True)[:8],
        "recommended": [],
        "plans_url": "sellers:pricing",
        "free_products": base.filter(base_price=0).order_by("-published_at")[:4],
        "stats": {
            "products": Product.objects.public().count(),
            "free": Product.objects.public().filter(base_price=0).count(),
            "shops": Shop.objects.filter(is_active=True, products__status="approved").distinct().count(),
            "categories": Category.objects.filter(is_active=True).count(),
        },
    }
    if request.user.is_authenticated:
        cat_ids = list(Favorite.objects.filter(user=request.user).values_list("product__category_id", flat=True)[:20])
        if cat_ids:
            owned = request.user.licenses.values_list("product_id", flat=True)
            ctx["recommended"] = base.filter(category_id__in=cat_ids).exclude(pk__in=owned).order_by("-published_at")[:4]
    if request.user.is_authenticated:
        shown = {p.pk for p in newest_12} | {p.pk for p in ctx["featured"]} | {p.pk for p in ctx["popular"]} | {p.pk for p in ctx["top_rated"]}
        ctx["fav_ids"] = set(Favorite.objects.filter(user=request.user, product_id__in=shown).values_list("product_id", flat=True))
    ctx["top_shops"] = [s for s in Shop.objects.filter(is_active=True).order_by("-created_at")[:50] if s.products.filter(status="approved").exists()][:6]
    return render(request, "public/home.html", ctx)


def static_page(request, page):
    if page not in STATIC_PAGES:
        raise Http404
    try:
        ctx = {"page_slug": page}
        if page == "affiliate":
            ctx.update(share=int(affiliate_share() * 100), cookie_days=settings.AFFILIATE_COOKIE_DAYS,
                       hold_days=settings.PAYOUT_HOLD_DAYS, minimum=settings.MIN_PAYOUT_AMOUNT)
        return render(request, f"public/pages/{page}.html", ctx)
    except TemplateDoesNotExist:
        raise Http404


def legal_page(request, slug):
    if slug not in LEGAL_PAGES:
        raise Http404
    return render(request, "public/legal/page.html", {"slug": slug, "title": LEGAL_PAGES[slug], "legal_pages": LEGAL_PAGES,
                                                       "body_template": f"public/legal/{slug}.html"})


@ratelimit("contact", limit=5, window=3600)
def contact(request):
    form = ContactForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Message sent. We will get back to you by email."))
        return redirect("core:contact")
    return render(request, "public/pages/contact.html", {"form": form})


def download_page(request):
    qr = cache.get("qr_download_svg")
    if qr is None:
        try:
            import qrcode
            import qrcode.image.svg
            img = qrcode.make(settings.SITE_URL + "/download/", image_factory=qrcode.image.svg.SvgPathImage, box_size=8)
            buf = io.BytesIO()
            img.save(buf)
            qr = buf.getvalue().decode()
        except Exception:
            qr = ""
        cache.set("qr_download_svg", qr, 3600)
    return render(request, "public/download.html", {"qr_svg": qr})


@never_cache
def healthz(request):
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
        return JsonResponse({"status": "ok"})
    except Exception:
        return JsonResponse({"status": "error"}, status=503)


def manifest(request):
    data = {
        "name": "INDPNS Market", "short_name": "INDPNS", "start_url": "/?source=pwa", "scope": "/",
        "display": "standalone", "background_color": "#F8F9FA", "theme_color": "#2563EB",
        "description": "Professional marketplace for digital products.",
        "icons": [
            {"src": static("icons/icon-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("icons/icon-512.png"), "sizes": "512x512", "type": "image/png"},
            {"src": static("icons/icon-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    return HttpResponse(json.dumps(data), content_type="application/manifest+json")


def service_worker(request):
    p = Path(settings.BASE_DIR) / "static" / "js" / "service-worker.js"
    resp = HttpResponse(p.read_text(encoding="utf-8"), content_type="application/javascript")
    resp["Service-Worker-Allowed"] = "/"
    resp["Cache-Control"] = "no-cache"
    return resp


def offline(request):
    return render(request, "public/offline.html")


def error_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def error_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def error_500(request):
    return render(request, "errors/500.html", status=500)


@require_safe
def stored_media(request, name):
    """Sert les médias publics stockés en base (/media/<nom>). Les noms sont aléatoires (uuid) : cache immuable d'un an.
    Défense en profondeur : seuls les vrais types image sont affichés ; tout le reste est forcé en téléchargement ;
    la CSP « sandbox » neutralise tout script, même dans un SVG."""
    from .models import StoredFile
    from .storage import sniff_image_type

    row = StoredFile.objects.filter(name=name).first()
    if row is None:
        if settings.DEBUG:      # développement : repli sur le disque (MEDIA_ROOT)
            from django.views.static import serve
            return serve(request, name, document_root=settings.MEDIA_ROOT)
        raise Http404
    etag = f'"{row.pk}-{row.size}"'
    if request.headers.get("If-None-Match") == etag:
        resp = HttpResponseNotModified()
    else:
        data = bytes(row.content)
        declared = row.content_type if (row.content_type or "").startswith("image/") and row.content_type != "image/svg+xml" else ""
        ctype = sniff_image_type(data) or declared          # le contenu prime : un type enregistré absent ou inexact ne casse plus l'image
        is_image = bool(ctype)
        resp = HttpResponse(data, content_type=ctype if is_image else "application/octet-stream")
        if not is_image:
            resp["Content-Disposition"] = "attachment"
    resp["ETag"] = etag
    resp["Cache-Control"] = "public, max-age=31536000, immutable"
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Security-Policy"] = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox"
    return resp


def set_language_sync(request):
    """set_language de Django + mémorisation du choix sur le compte connecté."""
    response = set_language(request)
    code = request.POST.get("language", "")
    if request.method == "POST" and code in dict(settings.LANGUAGES):
        from .autotranslate import prepare
        prepare(code)
    if request.method == "POST" and request.user.is_authenticated and code in dict(settings.LANGUAGES):
        request.user.preferred_language = code
        request.user.save(update_fields=["preferred_language"])
    return response


def translation_status(request):
    """/i18n/status/?lang=de — réservé à l'équipe : dit pourquoi une langue n'est pas traduite (sans montrer la clé)."""
    from . import autotranslate

    if not (request.user.is_authenticated and request.user.is_staff):
        raise Http404
    lines = [f"DEEPL_API_KEY: {'set' if autotranslate.enabled() else 'MISSING'}"]
    lang = request.GET.get("lang", "de")
    if lang not in dict(settings.LANGUAGES) or lang == "en":
        lang = "de"
    if autotranslate.enabled():
        try:
            used, limit = autotranslate.usage()
            lines.append(f"DeepL usage: {used} / {limit} characters")
            autotranslate._call_deepl(lang, ["Settings"])
            lines.append(f"Test translation to {lang}: OK")
        except autotranslate.TranslationError as error:
            lines.append(str(error))
        except Exception as error:  # noqa: BLE001
            lines.append(f"DeepL unreachable ({type(error).__name__}).")
    total = len(autotranslate.all_strings())
    lines.append(f"Still missing in {lang}: {len(autotranslate.missing_strings(lang))} of {total} phrases")
    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")
