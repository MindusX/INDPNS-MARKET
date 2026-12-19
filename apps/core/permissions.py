from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

DEFAULT_OWNER_EMAIL = "parisienthis@gmail.com"


def owner_email():
    """Seule adresse autorisée dans le tableau de bord administrateur (réglage ADMIN_EMAIL, comparée en minuscules)."""
    return (getattr(settings, "ADMIN_EMAIL", "") or DEFAULT_OWNER_EMAIL).strip().lower()


def is_site_owner(user):
    """Vrai uniquement pour le compte ADMIN_EMAIL, actif ET avec l'e-mail CONFIRMÉ.

    L'e-mail confirmé est indispensable : sans lui, n'importe qui pourrait s'inscrire avec l'adresse du propriétaire
    avant lui et devenir administrateur. Aucun rôle (moderator, support, admin…) ne donne accès à l'administration."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return bool(user.is_active and user.email_verified and (user.email or "").strip().lower() == owner_email())


def ensure_owner_privileges(user):
    """Le propriétaire est superadmin (nécessaire à l'admin Django). Idempotent ; sans effet pour tout autre compte."""
    if is_site_owner(user) and not (user.is_staff and user.is_superuser and user.role == "superadmin"):
        user.is_staff = True
        user.is_superuser = True
        user.role = "superadmin"
        user.save(update_fields=["is_staff", "is_superuser", "role"])
        return True
    return False


def owner_required(view):
    """Administration : réservée au propriétaire (ADMIN_EMAIL) ayant ressaisi le mot de passe administrateur. Tout autre compte, même « admin », reçoit un 403."""
    @wraps(view)
    @login_required
    def wrapper(request, *a, **kw):
        if not is_site_owner(request.user):
            raise PermissionDenied
        from . import admin_gate
        if not admin_gate.is_unlocked(request):          # mot de passe administrateur non saisi (ou expiré)
            return admin_gate.redirect_to_gate(request)
        return view(request, *a, **kw)
    return wrapper


def staff_role_required(min_role="moderator"):
    """Accès réservé aux rôles internes (moderator < support < admin < superadmin).
    NON utilisé par le tableau de bord administrateur (voir owner_required) ; conservé pour d'éventuels usages futurs."""
    def deco(view):
        @wraps(view)
        @login_required
        def wrapper(request, *a, **kw):
            if not request.user.has_role_at_least(min_role):
                raise PermissionDenied
            return view(request, *a, **kw)
        return wrapper
    return deco


def seller_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *a, **kw):
        if not hasattr(request.user, "shop"):
            return redirect("accounts:become_seller")
        return view(request, *a, **kw)
    return wrapper
