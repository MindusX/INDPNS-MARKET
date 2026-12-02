"""Active le compte propriétaire (ADMIN_EMAIL) : e-mail confirmé + superadmin.

À utiliser une seule fois, depuis le Shell Render, si l'e-mail de confirmation n'arrive pas (Brevo pas encore configuré) :
    python manage.py make_owner
Le compte doit déjà exister : inscrivez-vous sur /accounts/register/ avec l'adresse ADMIN_EMAIL, puis lancez la commande.
Aucun mot de passe n'est créé, affiché ou modifié.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.core.permissions import owner_email


class Command(BaseCommand):
    help = "Confirme l'e-mail du compte ADMIN_EMAIL et lui donne les droits d'administration."

    def handle(self, *args, **options):
        email = owner_email()
        user = get_user_model().objects.filter(email__iexact=email).first()
        if user is None:
            raise CommandError(f"Aucun compte pour {email}. Inscrivez-vous d'abord sur /accounts/register/ avec cette adresse, "
                               "puis relancez : python manage.py make_owner")
        user.email_verified = True
        user.is_active = True
        user.is_staff = True
        user.is_superuser = True
        user.role = "superadmin"
        user.save(update_fields=["email_verified", "is_active", "is_staff", "is_superuser", "role"])
        self.stdout.write(self.style.SUCCESS(f"{email} : e-mail confirmé, accès administrateur activé."))
