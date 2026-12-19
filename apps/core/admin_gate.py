"""Barrière « mot de passe administrateur ».

Être connecté en propriétaire (ADMIN_EMAIL, e-mail confirmé) ne suffit plus : pour ouvrir l'administration (tableau de bord admin ET
admin Django), le propriétaire doit ressaisir un mot de passe distinct, défini côté serveur :

  ADMIN_PANEL_PASSWORD_HASH   empreinte Django (recommandé)  -> python manage.py admin_password_hash
  ADMIN_PANEL_PASSWORD        mot de passe en clair (accepté)

Aucun des deux défini = administration fermée (aucune ouverture « par défaut »).
Le déverrouillage vit dans la session, lié à l'utilisateur ; il expire après ADMIN_GATE_TTL s d'inactivité (30 min) ou
ADMIN_GATE_MAX_AGE s au total (8 h). Les essais ratés sont limités (5, puis blocage de 15 min par compte et par adresse IP).
"""
import hmac
import time
from urllib.parse import urlencode

from django.conf import settings

SESSION_LAST = "admin_gate_last"      # dernier accès admin (glissant)
SESSION_START = "admin_gate_start"    # instant du déverrouillage (durée absolue)
SESSION_UID = "admin_gate_uid"        # utilisateur pour lequel la session a été déverrouillée
MAX_FAILS = 5
LOCK_SECONDS = 15 * 60


def enabled():
    return bool(getattr(settings, "ADMIN_GATE_ENABLED", True))


def _hash():
    return (getattr(settings, "ADMIN_PANEL_PASSWORD_HASH", "") or "").strip()


def _plain():
    return getattr(settings, "ADMIN_PANEL_PASSWORD", "") or ""


def configured():
    return bool(_hash() or _plain())


def verify_password(raw):
    """Vrai si `raw` correspond au mot de passe administrateur. Comparaison à temps constant ; l'empreinte prime sur le clair."""
    if not raw or not configured():
        return False
    h = _hash()
    if h:
        from django.contrib.auth.hashers import check_password
        try:
            return bool(check_password(raw, h))
        except Exception:      # empreinte mal formée : on refuse plutôt que de planter
            return False
    return hmac.compare_digest(raw.encode("utf-8"), _plain().encode("utf-8"))


# ---------------------------------------------------------------- session
def unlock(request, now=None):
    now = time.time() if now is None else now
    request.session[SESSION_UID] = request.user.pk
    request.session[SESSION_START] = now
    request.session[SESSION_LAST] = now


def lock(request):
    for k in (SESSION_UID, SESSION_START, SESSION_LAST):
        request.session.pop(k, None)


def is_unlocked(request, now=None):
    """Vrai si l'administration est déverrouillée pour CET utilisateur. Rafraîchit l'horloge d'inactivité."""
    if not enabled():
        return True
    now = time.time() if now is None else now
    s = request.session
    uid, start, last = s.get(SESSION_UID), s.get(SESSION_START), s.get(SESSION_LAST)
    if uid is None or start is None or last is None or uid != getattr(request.user, "pk", None):
        return False
    if now - last > getattr(settings, "ADMIN_GATE_TTL", 1800) or now - start > getattr(settings, "ADMIN_GATE_MAX_AGE", 8 * 3600):
        lock(request)
        return False
    s[SESSION_LAST] = now
    return True


def redirect_to_gate(request):
    from django.shortcuts import redirect
    from django.urls import reverse
    url = reverse("dashboard:admin_gate")
    if request.method in ("GET", "HEAD"):
        url += "?" + urlencode({"next": request.get_full_path()})
    return redirect(url)


# ---------------------------------------------------------------- essais limités
def _keys(request):
    from .utils import client_ip
    return (f"admgate:u:{getattr(request.user, 'pk', 0)}", f"admgate:ip:{client_ip(request)}")


def locked_out(request):
    from django.core.cache import cache
    return any((cache.get(k) or 0) >= MAX_FAILS for k in _keys(request))


def register_failure(request):
    from django.core.cache import cache
    for k in _keys(request):
        cache.add(k, 0, LOCK_SECONDS)
        try:
            cache.incr(k)
        except ValueError:
            cache.set(k, 1, LOCK_SECONDS)


def remaining_attempts(request):
    from django.core.cache import cache
    return max(0, MAX_FAILS - max((cache.get(k) or 0) for k in _keys(request)))


def clear_failures(request):
    from django.core.cache import cache
    for k in _keys(request):
        cache.delete(k)


# ---------------------------------------------------------------- admin Django
class AdminGateMiddleware:
    """Ferme aussi l'admin Django (ADMIN_URL) tant que le propriétaire n'a pas saisi le mot de passe administrateur.
    Les autres comptes ne sont pas concernés ici : l'admin Django les refuse déjà (voir apps/core/admin.py)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if enabled() and request.path.startswith("/" + settings.ADMIN_URL):
            from .permissions import is_site_owner
            if is_site_owner(request.user) and not is_unlocked(request):
                return redirect_to_gate(request)
        return self.get_response(request)
