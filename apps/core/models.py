from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """Journal d'audit des actions sensibles (append-only par convention)."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=80, db_index=True)
    target_type = models.CharField(max_length=60, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} {self.target_type}:{self.target_id}"


class ContactMessage(models.Model):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    subject = models.CharField(max_length=160)
    message = models.TextField(max_length=5000)
    created_at = models.DateTimeField(auto_now_add=True)
    handled = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]


class StoredFile(models.Model):
    """Fichier PUBLIC (images de profil, couvertures, logos…) stocké dans la base de données.
    Sert de stockage par défaut quand aucun S3 n'est configuré : le disque de Render est éphémère (effacé à chaque
    déploiement), la base Neon, elle, est persistante. Voir apps/core/storage.py (DatabaseStorage)."""
    name = models.CharField(max_length=300, unique=True)
    content = models.BinaryField()
    content_type = models.CharField(max_length=100, blank=True)
    size = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class TranslationCache(models.Model):
    """Cache des traductions DeepL (même principe que Mindus Forge) : une phrase n'est traduite qu'une fois."""
    lang = models.CharField(max_length=10, db_index=True)
    source_hash = models.CharField(max_length=64)
    source_text = models.TextField()
    translated_text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["lang", "source_hash"], name="uniq_translation_lang_hash")]
