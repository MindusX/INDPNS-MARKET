"""Préremplit le cache de traduction : python manage.py translate_ui [--langs de,it]. Nécessite DEEPL_API_KEY."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core import autotranslate


class Command(BaseCommand):
    help = "Traduit avec DeepL les phrases de l'interface absentes des fichiers .po."

    def add_arguments(self, parser):
        parser.add_argument("--langs", default="", help="Codes séparés par des virgules (défaut : toutes).")

    def handle(self, *args, **options):
        if not autotranslate.enabled():
            raise CommandError("DEEPL_API_KEY n'est pas définie.")
        langs = [x for x in options["langs"].split(",") if x] or [code for code, _ in settings.LANGUAGES if code != "en"]
        for lang in langs:
            try:
                self.stdout.write(f"{lang} : {autotranslate.translate_language(lang)} phrase(s) ajoutée(s)")
            except autotranslate.TranslationError as error:
                self.stderr.write(f"{lang} : {error}")
