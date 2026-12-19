"""Connexion et inscription par Google / GitHub (voir oauth.py).

- état (`state`) aléatoire + PKCE, stockés en session et consommés une seule fois ;
- l'e-mail doit être VÉRIFIÉ par le fournisseur ; un compte existant avec cet e-mail est rattaché, sinon créé ;
- anti « pré-piratage » : un compte créé avec cet e-mail mais jamais confirmé perd son mot de passe et ses sessions ;
- aucune donnée du fournisseur n'est conservée (pas de jeton) ; le mot de passe d'un compte créé ainsi est inutilisable.
"""
import hmac
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.sessions.models import Session
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.core.ratelimit import ratelimit
from apps.core.services import audit

from . import oauth
from .models import User, UserSession

logger = logging.getLogger(__name__)
BACKEND = "django.contrib.auth.backends.ModelBackend"
SESSION_KEY = "oauth_flow"


def _redirect_uri(provider):
    return settings.SITE_URL.rstrip("/") + reverse("accounts:oauth_callback", args=[provider])


def _safe_next(request, raw):
    if raw and url_has_allowed_host_and_scheme(raw, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return raw
    return ""


def _check_provider(provider):
    if provider not in oauth.PROVIDERS or not oauth.enabled(provider, settings):
        raise Http404


@never_cache
@require_GET
@ratelimit("oauth", limit=30, window=300, methods=("GET",))
def oauth_start(request, provider):
    _check_provider(provider)
    if request.user.is_authenticated:
        return redirect("dashboard:home")
    state = oauth.new_state()
    verifier, challenge = oauth.new_pkce()
    request.session[SESSION_KEY] = {"provider": provider, "state": state, "verifier": verifier,
                                    "next": _safe_next(request, request.GET.get("next", ""))}
    client_id, _secret = oauth.credentials(provider, settings)
    return redirect(oauth.authorize_url(provider, client_id, _redirect_uri(provider), state, challenge))


def _link_or_create(request, provider, profile):
    email = profile["email"]
    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        name = (profile["name"] or email.split("@")[0])[:80]
        user = User.objects.create_user(email, None, display_name=name, email_verified=True)   # mot de passe inutilisable
        audit(user, "user.registered", user, request, provider=provider)
        return user
    if not user.is_active:
        raise oauth.OAuthError("This account is disabled.")
    if not user.email_verified:
        # Quelqu'un a pu créer ce compte avec l'e-mail d'autrui : on neutralise ses identifiants avant de rattacher.
        keys = list(UserSession.objects.filter(user=user).values_list("session_key", flat=True))
        user.set_unusable_password()
        user.email_verified = True
        user.save(update_fields=["password", "email_verified"])
        Session.objects.filter(session_key__in=keys).delete()
        UserSession.objects.filter(user=user).delete()
        audit(user, "user.oauth_claimed_unverified", user, request, provider=provider)
    return user


@never_cache
@require_GET
@ratelimit("oauth", limit=30, window=300, methods=("GET",))
def oauth_callback(request, provider):
    _check_provider(provider)
    flow = request.session.pop(SESSION_KEY, None)          # usage unique
    fail = lambda msg: (messages.error(request, _(msg)), redirect("accounts:login"))[1]   # noqa: E731
    if not flow or flow.get("provider") != provider:
        return fail("Your sign-in session expired. Please try again.")
    got = request.GET.get("state", "")
    if not got or not hmac.compare_digest(got.encode(), flow["state"].encode()):
        return fail("Your sign-in session expired. Please try again.")
    if request.GET.get("error") or not request.GET.get("code"):
        return fail("Sign-in was cancelled.")
    client_id, client_secret = oauth.credentials(provider, settings)
    try:
        token = oauth.exchange_code(provider, request.GET["code"], flow["verifier"], _redirect_uri(provider), client_id, client_secret)
        profile = oauth.fetch_profile(provider, token)
        user = _link_or_create(request, provider, profile)
    except oauth.OAuthError as exc:
        return fail(str(exc))
    except Exception:  # noqa: BLE001 - jamais de page d'erreur ni de fuite de détails
        logger.exception("oauth %s failed", provider)
        return fail("Sign-in failed. Please try again.")
    login(request, user, backend=BACKEND)
    if user.preferred_language:
        request.session["_language"] = user.preferred_language
    audit(user, "user.oauth_login", user, request, provider=provider)
    return redirect(flow.get("next") or "dashboard:home")
