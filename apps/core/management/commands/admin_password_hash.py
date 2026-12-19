"""Génère l'empreinte à mettre dans ADMIN_PANEL_PASSWORD_HASH (le mot de passe n'est jamais affiché ni stocké).

    python manage.py admin_password_hash
"""
from getpass import getpass

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError

MIN_LENGTH = 12


class Command(BaseCommand):
    help = "Calcule l'empreinte du mot de passe administrateur (variable ADMIN_PANEL_PASSWORD_HASH)."

    def handle(self, *args, **options):
        pw = getpass("Mot de passe administrateur : ")
        if len(pw) < MIN_LENGTH:
            raise CommandError(f"Au moins {MIN_LENGTH} caractères.")
        if pw != getpass("Confirmez le mot de passe : "):
            raise CommandError("Les deux saisies sont différentes.")
        self.stdout.write("\nValeur à placer dans la variable d'environnement ADMIN_PANEL_PASSWORD_HASH :\n")
        self.stdout.write(make_password(pw))
