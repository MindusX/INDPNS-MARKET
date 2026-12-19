"""Connexion Google / GitHub (OAuth 2.0, flux « code d'autorisation » + PKCE).

Fonctions sans effet de bord ni dépendance Django, sauf `enabled()` : faciles à tester. Aucun paquet externe (urllib).
Les rappels à déclarer chez les fournisseurs sont :  <SITE_URL>/accounts/oauth/google/callback/  et  .../github/callback/
"""
import base64
import hashlib
import json
import secrets
import urllib.error
import urllib.request
from urllib.parse import urlencode

PROVIDERS = {
    "google": {
        "label": "Google",
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "userinfo": "https://openidconnect.googleapis.com/v1/userinfo",
        "scope": "openid email profile",
        "id_setting": "GOOGLE_CLIENT_ID", "secret_setting": "GOOGLE_CLIENT_SECRET",
    },
    "github": {
        "label": "GitHub",
        "authorize": "https://github.com/login/oauth/authorize",
        "token": "https://github.com/login/oauth/access_token",
        "userinfo": "https://api.github.com/user",
        "emails": "https://api.github.com/user/emails",
        "scope": "read:user user:email",
        "id_setting": "GITHUB_CLIENT_ID", "secret_setting": "GITHUB_CLIENT_SECRET",
    },
}
USER_AGENT = "INDPNS-Market-OAuth"


class OAuthError(Exception):
    """Échec de connexion : le message est destiné à l'utilisateur (jamais de détail technique ni de secret)."""


def credentials(provider, settings):
    cfg = PROVIDERS[provider]
    return getattr(settings, cfg["id_setting"], "") or "", getattr(settings, cfg["secret_setting"], "") or ""


def enabled(provider, settings):
    if provider not in PROVIDERS:
        return False
    cid, secret = credentials(provider, settings)
    return bool(cid and secret)


def new_state():
    return secrets.token_urlsafe(32)


def new_pkce():
    """(verifier, challenge S256)."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return verifier, challenge


def authorize_url(provider, client_id, redirect_uri, state, challenge):
    cfg = PROVIDERS[provider]
    params = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": cfg["scope"],
              "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
    if provider == "google":
        params["prompt"] = "select_account"
    return cfg["authorize"] + "?" + urlencode(params)


def http_json(url, data=None, headers=None, timeout=10):
    """GET (data=None) ou POST formulaire, réponse JSON. Remplaçable dans les tests."""
    body = urlencode(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read(1_000_000).decode("utf-8"))
    except (urllib.error.URLError, ValueError, OSError) as exc:
        raise OAuthError("The provider could not be reached. Please try again.") from exc


def exchange_code(provider, code, verifier, redirect_uri, client_id, client_secret, http=http_json):
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri, "client_id": client_id,
            "client_secret": client_secret, "code_verifier": verifier}
    tok = http(PROVIDERS[provider]["token"], data=data)
    access = tok.get("access_token") if isinstance(tok, dict) else None
    if not access:
        raise OAuthError("The provider refused the sign-in. Please try again.")
    return access


def pick_github_email(emails):
    """E-mail principal VÉRIFIÉ ; à défaut un autre e-mail vérifié. Jamais un e-mail non vérifié."""
    verified = [e for e in (emails or []) if isinstance(e, dict) and e.get("verified") and e.get("email")]
    for e in verified:
        if e.get("primary"):
            return e["email"].strip().lower()
    return verified[0]["email"].strip().lower() if verified else ""


def fetch_profile(provider, access_token, http=http_json):
    """-> {"email", "name"} ; l'e-mail est toujours vérifié par le fournisseur, sinon OAuthError."""
    cfg = PROVIDERS[provider]
    auth = {"Authorization": f"Bearer {access_token}"}
    if provider == "google":
        info = http(cfg["userinfo"], headers=auth)
        email = (info.get("email") or "").strip().lower()
        if not email or info.get("email_verified") is not True:
            raise OAuthError("Your Google email address is not verified.")
        return {"email": email, "name": (info.get("name") or "").strip()}
    info = http(cfg["userinfo"], headers=auth)
    email = pick_github_email(http(cfg["emails"], headers=auth))
    if not email:
        raise OAuthError("Your GitHub account has no verified email address.")
    return {"email": email, "name": (info.get("name") or info.get("login") or "").strip()}
