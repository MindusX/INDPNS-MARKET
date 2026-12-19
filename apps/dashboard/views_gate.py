"""Page « Vérification de sécurité » : le propriétaire saisit le mot de passe administrateur avant d'ouvrir l'administration."""
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import admin_gate as gate
from apps.core.permissions import is_site_owner
from apps.core.services import audit


def _safe_next(request, raw):
    """Adresse de retour : uniquement une page d'administration de ce site (jamais la page de vérification elle-même)."""
    default = reverse("dashboard:admin_home")
    if not raw or not url_has_allowed_host_and_scheme(raw, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return default
    path = raw.split("?", 1)[0]
    allowed = (reverse("dashboard:admin_home"), "/" + settings.ADMIN_URL)
    if path == reverse("dashboard:admin_gate") or not path.startswith(allowed):
        return default
    return raw


@never_cache
@login_required
def admin_gate(request):
    if not is_site_owner(request.user):
        raise PermissionDenied
    nxt = _safe_next(request, request.POST.get("next") or request.GET.get("next"))
    if gate.is_unlocked(request):
        return redirect(nxt)
    ctx = {"next": nxt, "configured": gate.configured(), "error": "", "locked": False}
    status = 200
    if request.method == "POST" and ctx["configured"]:
        if gate.locked_out(request):
            ctx["locked"], status = True, 429
            audit(request.user, "admin.unlock_blocked", request.user, request)
        elif gate.verify_password(request.POST.get("password", "")):
            gate.clear_failures(request)
            request.session.cycle_key()                     # nouvel identifiant de session après élévation de privilège
            gate.unlock(request)
            audit(request.user, "admin.unlocked", request.user, request)
            return redirect(nxt)
        else:
            gate.register_failure(request)
            audit(request.user, "admin.unlock_failed", request.user, request)
            if gate.locked_out(request):
                ctx["locked"], status = True, 429
            else:
                ctx["error"] = _("Incorrect password. %(n)s attempt(s) left.") % {"n": gate.remaining_attempts(request)}
                status = 403
    if not ctx["configured"]:
        status = 503
    return render(request, "dashboard/admin/gate.html", ctx, status=status)


@login_required
@require_POST
def admin_gate_lock(request):
    if is_site_owner(request.user):
        gate.lock(request)
        audit(request.user, "admin.locked", request.user, request)
        messages.success(request, _("Administration locked."))
    return redirect("dashboard:home")
