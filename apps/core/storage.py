"""Stockage privé des fichiers vendus (jamais sous MEDIA_ROOT, jamais public) et médias publics (images)."""
import mimetypes
from urllib.parse import urljoin

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, Storage
from django.utils.encoding import filepath_to_uri


MEDIA_CACHE_VERSION = "2"        # à incrémenter pour forcer les navigateurs à recharger toutes les images publiques

mimetypes.add_type("image/webp", ".webp")        # absent des anciennes tables de types MIME : sans lui, un .webp serait servi en « téléchargement »


def sniff_image_type(data):
    """Type MIME d'une image reconnu à ses premiers octets (JPEG, PNG, GIF, WebP), sinon None.
    Fiable même si l'extension du nom est absente, en majuscules ou inhabituelle."""
    head = bytes(data[:16])
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def guess_content_type(name, data):
    """Le contenu prime sur l'extension : une vraie image est toujours servie comme image."""
    return sniff_image_type(data) or mimetypes.guess_type(name)[0] or "application/octet-stream"


def missing_media_names(names):
    """Parmi `names` (noms de fichiers d'images), ceux dont le fichier n'existe plus dans le stockage public.
    Base de données : une seule requête. Autres stockages : un test d'existence par fichier (limité à 500)."""
    from django.core.files.storage import default_storage

    names = [n for n in dict.fromkeys(names) if n]
    if not names:
        return set()
    if settings.STORAGES["default"]["BACKEND"].endswith("DatabaseStorage"):
        from .models import StoredFile
        present = set(StoredFile.objects.filter(name__in=names).values_list("name", flat=True))
        return {n for n in names if n not in present}
    missing = set()
    for n in names[:500]:
        try:
            if not default_storage.exists(n):
                missing.add(n)
        except Exception:      # stockage injoignable : on ne prétend pas que le fichier est absent
            continue
    return missing


def private_storage():
    if settings.S3_ENABLED:
        from storages.backends.s3boto3 import S3Boto3Storage

        class PrivateS3Storage(S3Boto3Storage):
            default_acl = "private"
            querystring_auth = True
            file_overwrite = False
            location = "private"

        return PrivateS3Storage()
    settings.PRIVATE_FILES_ROOT.mkdir(parents=True, exist_ok=True)
    return FileSystemStorage(location=str(settings.PRIVATE_FILES_ROOT), base_url=None)


def public_media_storage():
    if settings.S3_ENABLED:
        from storages.backends.s3boto3 import S3Boto3Storage

        class PublicS3Storage(S3Boto3Storage):
            default_acl = "public-read"
            querystring_auth = False
            file_overwrite = False
            location = "public"

        return PublicS3Storage()
    return FileSystemStorage()


class DatabaseStorage(Storage):
    """Stockage des médias PUBLICS dans la base de données (table core_storedfile), servis par apps.core.views.stored_media.
    Persistant sans S3 : les images de profil, couvertures et logos survivent aux déploiements Render.
    Utilisé automatiquement en production quand S3 n'est pas configuré (config/settings/production.py)."""

    @staticmethod
    def _norm(name):
        return str(name).replace("\\", "/").lstrip("/")

    def _model(self):
        from .models import StoredFile      # import tardif : le stockage est instancié avant le chargement des modèles
        return StoredFile

    def _open(self, name, mode="rb"):
        row = self._model().objects.filter(name=self._norm(name)).first()
        if row is None:
            raise FileNotFoundError(name)
        return ContentFile(bytes(row.content), name=name)

    def _save(self, name, content):
        name = self._norm(name)
        data = b"".join(content.chunks())
        ctype = guess_content_type(name, data)
        self._model().objects.update_or_create(name=name, defaults={"content": data, "size": len(data), "content_type": ctype})
        return name

    def delete(self, name):
        if name:
            self._model().objects.filter(name=self._norm(name)).delete()

    def exists(self, name):
        return self._model().objects.filter(name=self._norm(name)).exists()

    def size(self, name):
        row = self._model().objects.filter(name=self._norm(name)).only("size").first()
        if row is None:
            raise FileNotFoundError(name)
        return row.size

    def url(self, name):
        # ?v= : change l'adresse des images pour que les navigateurs oublient une ancienne réponse défectueuse (cache d'un an)
        return urljoin(settings.MEDIA_URL, filepath_to_uri(self._norm(name))) + f"?v={MEDIA_CACHE_VERSION}"
