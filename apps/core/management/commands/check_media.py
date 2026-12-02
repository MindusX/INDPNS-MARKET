"""Contrôle des images de produits : quelles images sont référencées mais n'existent plus dans le stockage ?

    python manage.py check_media            liste les fichiers manquants (ne modifie rien)
    python manage.py check_media --http     teste aussi l'adresse publique de chaque image (détecte un bucket S3 non public)
    python manage.py check_media --clear    retire les références cassées (couverture vidée, ligne de galerie supprimée)

Cause la plus fréquente : images envoyées quand le stockage était le disque de Render (effacé à chaque déploiement).
Elles ne peuvent pas être récupérées : le vendeur doit les envoyer à nouveau.
"""
import urllib.request

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.core.storage import missing_media_names
from apps.products.models import Product, ProductImage


class Command(BaseCommand):
    help = "Liste (et nettoie sur demande) les images de produits dont le fichier a disparu."

    def add_arguments(self, parser):
        parser.add_argument("--http", action="store_true", help="Teste aussi l'adresse publique de chaque image.")
        parser.add_argument("--clear", action="store_true", help="Retire les références vers des fichiers manquants.")

    def handle(self, *args, **opts):
        covers = list(Product.objects.exclude(cover="").values_list("pk", "title", "cover"))
        gallery = list(ProductImage.objects.select_related("product").values_list("pk", "product_id", "product__title", "image"))
        missing = missing_media_names([c[2] for c in covers] + [g[3] for g in gallery])
        bad_covers = [c for c in covers if c[2] in missing]
        bad_gallery = [g for g in gallery if g[3] in missing]
        self.stdout.write(f"Stockage : {settings.STORAGES['default']['BACKEND']}")
        self.stdout.write(f"Couvertures : {len(covers) - len(bad_covers)} OK, {len(bad_covers)} manquante(s)")
        self.stdout.write(f"Galerie     : {len(gallery) - len(bad_gallery)} OK, {len(bad_gallery)} manquante(s)")
        for pk, title, name in bad_covers:
            self.stdout.write(self.style.WARNING(f"  couverture manquante : produit #{pk} « {title} » ({name})"))
        for pk, product_id, title, name in bad_gallery:
            self.stdout.write(self.style.WARNING(f"  image de galerie manquante : produit #{product_id} « {title} » ({name})"))

        if opts["http"]:
            self.check_http(covers, gallery, missing)

        if opts["clear"] and (bad_covers or bad_gallery):
            Product.objects.filter(pk__in=[c[0] for c in bad_covers]).update(cover="")
            ProductImage.objects.filter(pk__in=[g[0] for g in bad_gallery]).delete()
            self.stdout.write(self.style.SUCCESS("Références cassées retirées : les vendeurs peuvent renvoyer leurs images."))
        elif bad_covers or bad_gallery:
            self.stdout.write("Les vendeurs doivent renvoyer ces images (Tableau de bord vendeur > produit > Médias). --clear nettoie les références.")
        else:
            self.stdout.write(self.style.SUCCESS("Aucune image manquante."))

    def check_http(self, covers, gallery, missing):
        from django.core.files.storage import default_storage
        base = settings.SITE_URL.rstrip("/")
        names = [c[2] for c in covers if c[2] not in missing][:50] + [g[3] for g in gallery if g[3] not in missing][:50]
        bad = 0
        for name in names:
            url = default_storage.url(name)
            full = url if url.startswith("http") else base + url
            try:
                req = urllib.request.Request(full, method="HEAD")
                with urllib.request.urlopen(req, timeout=8) as r:
                    ctype = r.headers.get("Content-Type", "")
                    ok = r.status == 200 and ctype.startswith("image/")
                    detail = f"{r.status} {ctype}"
            except Exception as e:
                ok, detail = False, f"{type(e).__name__}: {e}"
            if not ok:
                bad += 1
                self.stdout.write(self.style.ERROR(f"  adresse publique inutilisable : {full} → {detail}"))
        self.stdout.write(f"Adresses testées : {len(names)}, en défaut : {bad}")
