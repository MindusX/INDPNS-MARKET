import logging
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core.files import sha256_of
from apps.licenses.models import LicenseType, ProductLicensePrice

from .models import Product, ProductVersion

logger = logging.getLogger(__name__)


def refresh_base_price(product):
    prices = list(ProductLicensePrice.objects.filter(product=product).values_list("price", flat=True))
    product.base_price = min(prices) if prices else Decimal("0.00")
    product.save(update_fields=["base_price", "updated_at"])


def scan_version(version):
    """Analyse antivirus (ClamAV via clamd). Sans antivirus configuré : « skipped » (ou « pending » si ANTIVIRUS_REQUIRED)."""
    if not settings.ANTIVIRUS_ENABLED:
        version.scan_status = "pending" if settings.ANTIVIRUS_REQUIRED else "skipped"
        version.scan_detail = "Antivirus not configured"
    else:
        try:
            import clamd
            cd = clamd.ClamdNetworkSocket(settings.ANTIVIRUS_CLAMD_HOST, settings.ANTIVIRUS_CLAMD_PORT, timeout=60)
            version.file.open("rb")
            try:
                result = cd.instream(version.file)
            finally:
                version.file.close()
            status, sig = result.get("stream", ("ERROR", "no result"))
            version.scan_status = {"OK": "clean", "FOUND": "infected"}.get(status, "error")
            version.scan_detail = (sig or "")[:200] if status != "OK" else ""
        except Exception as exc:  # fichier quarantaine tant que l'analyse échoue
            logger.exception("antivirus scan failed")
            version.scan_status = "error"
            version.scan_detail = str(exc)[:200]
    version.save(update_fields=["scan_status", "scan_detail"])
    return version


@transaction.atomic
def add_version(product, uploaded, version, changelog=""):
    v = ProductVersion(product=product, version=version, changelog=changelog, file=uploaded)
    v.file_size = uploaded.size
    v.save()
    v.sha256 = sha256_of(v.file)
    v.save(update_fields=["sha256"])
    transaction.on_commit(lambda: _scan(v.pk))
    return v


def _scan(pk):
    v = ProductVersion.objects.get(pk=pk)
    scan_version(v)


def set_open_source_price(product):
    """Un projet open source est gratuit : une seule entrée « personal » à 0 (le parcours « obtenir gratuitement » reste le même)."""
    lt = LicenseType.objects.get(code="personal")
    ProductLicensePrice.objects.filter(product=product).exclude(license_type=lt).delete()
    ProductLicensePrice.objects.update_or_create(product=product, license_type=lt, defaults={"price": Decimal("0.00")})
    refresh_base_price(product)


# Parcours de création : une étape n'est ouverte que si toutes les précédentes sont complètes.
WIZARD = ["project", "description", "media", "pricing", "review"]


def step_complete(product, step):
    if step == "project":
        return bool(product.title and product.summary and product.category_id and product.logo)
    if step == "description":
        return len((product.description or "").strip()) >= 50
    if step == "media":
        has_file = product.versions.exclude(scan_status="infected").exists()
        return bool(product.cover) and (has_file or bool(product.is_open_source and product.repository_url))
    if step == "pricing":
        if product.is_open_source:
            return bool(product.oss_license)
        return ProductLicensePrice.objects.filter(product=product, license_type__code="personal").exists()
    return False


def first_incomplete_step(product):
    return next((s for s in WIZARD[:-1] if not step_complete(product, s)), "review")


def submission_problems(product):
    p = []
    if not product.title:
        p.append(_("Add a title."))
    if not product.category_id:
        p.append(_("Choose a category."))
    if len((product.description or "").strip()) < 50:
        p.append(_("Write a description of at least 50 characters."))
    if not product.cover:
        p.append(_("Upload a cover image."))
    if not any(v.is_safe for v in product.versions.all()) and not (product.is_open_source and product.repository_url):
        p.append(_("Upload a file that passed the security checks."))
    if product.is_open_source:
        if not product.oss_license:
            p.append(_("Choose an open source license."))
    elif not ProductLicensePrice.objects.filter(product=product, license_type__code="personal").exists():
        p.append(_("Set a price for the personal license."))
    if not product.shop.is_active:
        p.append(_("Your shop is not active."))
    return p


class ProductHasSales(Exception):
    """Le produit a déjà été vendu : il ne peut qu'être archivé (les acheteurs gardent leur accès)."""


PUBLISHABLE = ("draft", "rejected", "pending", "archived")


@transaction.atomic
def publish_product(product):
    """Mise en vente immédiate : aucune validation par un modérateur, aucune vérification d'identité.
    Les contrôles automatiques (fiche complète, fichier analysé) restent obligatoires.
    Retourne la liste des problèmes (vide = publié)."""
    if product.status not in PUBLISHABLE:
        raise ValueError("This product cannot be published from its current status.")
    if product.is_open_source:
        set_open_source_price(product)
    problems = submission_problems(product)
    if problems:
        return problems
    product.rejection_reason = ""
    product.status = "approved"
    if not product.published_at:
        product.published_at = timezone.now()
    product.save(update_fields=["status", "rejection_reason", "published_at", "updated_at"])
    return []


submit_for_moderation = publish_product      # ancien nom conservé pour compatibilité


def has_sales(product):
    from apps.licenses.models import License
    from apps.orders.models import OrderItem
    return (License.objects.filter(product=product).exists()
            or OrderItem.objects.filter(product=product, order__status__in=("paid", "refunded")).exists())


def delete_product(product):
    """Suppression définitive d'un produit jamais vendu (fichiers compris). Sinon ProductHasSales."""
    from apps.orders.models import Order, OrderItem
    if has_sales(product):
        raise ProductHasSales()
    files = [v.file for v in product.versions.all()] + [i.image for i in product.images.all()]
    if product.cover:
        files.append(product.cover)
    if product.logo:
        files.append(product.logo)
    names = [(f.storage, f.name) for f in files if f and f.name]
    try:
        with transaction.atomic():
            # commandes jamais payées (panier abandonné, échec, annulation) : elles bloquent la suppression, on les retire
            order_ids = list(OrderItem.objects.filter(product=product).values_list("order_id", flat=True))
            OrderItem.objects.filter(product=product).delete()
            Order.objects.filter(pk__in=order_ids, items__isnull=True, status__in=("pending", "failed", "cancelled")).delete()
            product.delete()
    except ProtectedError:      # une trace comptable (transaction de paiement…) existe : on archive au lieu de supprimer
        raise ProductHasSales()
    for storage, name in names:
        try:
            storage.delete(name)
        except Exception:
            logger.warning("could not delete stored file %s", name)


def mark_published(product):
    product.status = "approved"
    if not product.published_at:
        product.published_at = timezone.now()
    product.save(update_fields=["status", "published_at", "updated_at"])
