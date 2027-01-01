"""Traduction automatique de l'interface (même principe que Mindus Forge : DeepL + cache en base).

* L'anglais est la langue source. Les traductions relues de locale/*/django.po restent prioritaires.
* Pour les autres phrases, la traduction est lue dans TranslationCache. S'il en manque, un fil d'arrière-plan
  traduit le catalogue de la langue demandée ; la page s'affiche entre-temps en anglais.
* Seules les phrases écrites dans le code (templates et apps) sont envoyées à DeepL : jamais de saisie utilisateur.
* Sans DEEPL_API_KEY, rien n'est envoyé et les phrases absentes des fichiers .po restent en anglais.
"""
import ast
import gettext as gettext_module
import hashlib
import html
import logging
import re
import threading
import time
from functools import lru_cache

import requests
from django.conf import settings
from django.utils.translation import to_locale

logger = logging.getLogger(__name__)

DEEPL_CODES = {"zh-cn": "ZH-HANS", "pt": "PT-PT"}
RELOAD_SECONDS = 30
MISSING_RELOAD_SECONDS = 3     # phrase absente : un autre processus vient peut-être de la traduire
BATCH_SIZE = 40
SWITCH_WAIT_SECONDS = 20       # attente maximale au changement de langue
RETRY_SECONDS = 600
PLACEHOLDER = re.compile(r"%\([A-Za-z0-9_]+\)[a-z]|%[sd]|\{[A-Za-z0-9_]*\}")

_cache = {}      # lang -> {hash: traduction}
_loaded = {}     # lang -> instant du dernier chargement
_jobs = {}       # lang -> instant du dernier lancement
_html_wanted = {}  # lang -> {hash: fragment HTML statique (pages légales)}
_lock = threading.Lock()
_one_at_a_time = threading.Lock()   # une seule langue à la fois : évite les refus « trop de requêtes » de DeepL
_db_strings = (0.0, frozenset())


class TranslationError(Exception):
    """Message sans secret, affichable à un administrateur."""


def api_key():
    # espaces ou guillemets collés avec la clé dans les variables d'environnement
    return (getattr(settings, "DEEPL_API_KEY", "") or "").strip().strip("\"'").strip()


def enabled():
    return bool(api_key())


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- extraction des phrases du code
TRANS = re.compile(r"""\{%\s*trans\s+("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""")
BLOCK = re.compile(r"\{%\s*blocktrans\b([^%]*)%\}(.*?)\{%\s*endblocktrans\s*%\}", re.S)
CALL = re.compile(r"""(?<![\w.])_\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')\s*\)""")


def _block_msgids(options, body):
    if "trimmed" in options:
        body = re.sub(r"\s*\n\s*", " ", body.strip())
    for part in re.split(r"\{%\s*plural\s*%\}", body):
        yield re.sub(r"\{\{\s*(\w+)\s*\}\}", r"%(\1)s", part.replace("%", "%%"))


@lru_cache(maxsize=1)
def source_strings():
    found = set()
    for path in list((settings.BASE_DIR / "templates").rglob("*.html")) + list((settings.BASE_DIR / "apps").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for match in list(TRANS.finditer(text)) + list(CALL.finditer(text)):
            try:
                found.add(ast.literal_eval(match[1]))
            except (ValueError, SyntaxError):
                continue
        for match in BLOCK.finditer(text):
            found.update(_block_msgids(match[1], match[2]))
    return frozenset(s for s in found if s and re.search(r"[^\W\d_]", s))


def db_strings():
    """Noms venant de la base et définis par la plateforme (catégories, licences, forfaits). Jamais les produits."""
    global _db_strings
    stamp, values = _db_strings
    if time.monotonic() - stamp < 60 and stamp:
        return values
    found = set()
    try:
        from django.db import transaction

        from apps.catalog.models import Category
        from apps.licenses.models import LicenseType
        from apps.sellers.models import SellerPlan

        with transaction.atomic():
            found.update(Category.objects.values_list("name", flat=True))
            for row in LicenseType.objects.values_list("name", "summary", "rights", "restrictions"):
                found.update(row[:2])
                for items in row[2:]:
                    found.update(items or [])
            for name, tagline, features in SellerPlan.objects.values_list("name", "tagline", "features"):
                found.update([name, tagline, *(features or [])])
    except Exception:  # noqa: BLE001 - base pas encore prête
        logger.warning("Catalog names unavailable for translation")
    values = frozenset(s for s in found if isinstance(s, str) and re.search(r"[^\W\d_]", s))
    _db_strings = (time.monotonic(), values)
    return values


def all_strings():
    return source_strings() | db_strings()


# ---------------------------------------------------------------- cache
def _load(lang, force=False, max_age=RELOAD_SECONDS):
    if not force and time.monotonic() - _loaded.get(lang, -RELOAD_SECONDS) < max_age:
        return _cache.get(lang, {})
    _loaded[lang] = time.monotonic()
    try:
        from django.db import transaction

        from .models import TranslationCache
        with transaction.atomic():   # un échec ne doit pas abîmer une transaction en cours
            _cache[lang] = dict(TranslationCache.objects.filter(lang=lang).values_list("source_hash", "translated_text"))
    except Exception:  # noqa: BLE001 - table absente au tout premier démarrage
        logger.warning("Translation cache unavailable for %s", lang)
    return _cache.get(lang, {})


# ---------------------------------------------------------------- DeepL
def _protect(text):
    return PLACEHOLDER.sub(lambda m: f"<x>{m[0]}</x>", html.escape(text, quote=False))


def _restore(text):
    return html.unescape(re.sub(r"</?x>", "", text))


def _host():
    return "api-free.deepl.com" if api_key().endswith(":fx") else "api.deepl.com"


def _error_for(status):
    return {403: "DeepL refused the API key (403). Check DEEPL_API_KEY.",
            456: "DeepL monthly character quota is used up (456).",
            429: "DeepL: too many requests (429). It will be retried."}.get(status, f"DeepL error (HTTP {status}).")


def _call_deepl(lang, texts, is_html=False):
    data = {"text": texts if is_html else [_protect(t) for t in texts], "source_lang": "EN",
            "target_lang": DEEPL_CODES.get(lang, lang.upper()), "tag_handling": "html" if is_html else "xml"}
    if not is_html:
        data["ignore_tags"] = ["x"]
    for attempt in range(4):
        try:
            response = requests.post(f"https://{_host()}/v2/translate", json=data,
                                     headers={"Authorization": f"DeepL-Auth-Key {api_key()}"}, timeout=30)
        except requests.RequestException as error:
            status = 0
            message = f"DeepL unreachable ({type(error).__name__})."
        else:
            status = response.status_code
            if status == 200:
                out = [t["text"] for t in response.json()["translations"]]
                return out if is_html else [_restore(t) for t in out]
            message = _error_for(status)
        if status not in (0, 429, 500, 502, 503, 504, 529) or attempt == 3:
            raise TranslationError(message)
        time.sleep(2 ** attempt)


def usage():
    """(caractères utilisés, limite) du compte DeepL."""
    response = requests.get(f"https://{_host()}/v2/usage", headers={"Authorization": f"DeepL-Auth-Key {api_key()}"}, timeout=15)
    if response.status_code != 200:
        raise TranslationError(_error_for(response.status_code))
    data = response.json()
    return data.get("character_count"), data.get("character_limit")


def _store(lang, source, translated):
    from .models import TranslationCache
    digest = _hash(source)
    TranslationCache.objects.get_or_create(lang=lang, source_hash=digest, defaults={"source_text": source, "translated_text": translated})
    _cache.setdefault(lang, {})[digest] = translated


def missing_strings(lang):
    done = _load(lang, force=True)
    catalog = _po_catalog(lang)
    # les phrases courtes d'abord (menus, boutons) : elles sont visibles en premier
    return sorted((s for s in all_strings() if _hash(s) not in done and s not in catalog), key=lambda s: (len(s), s))


def translate_language(lang):
    """Traduit tout ce qui manque pour une langue. Retourne le nombre de phrases ajoutées.
    Un lot refusé n'annule pas les autres ; l'erreur est levée à la fin (TranslationError)."""
    if not enabled() or lang == "en":
        return 0
    missing = missing_strings(lang)
    count, failure = 0, None
    for i in range(0, len(missing), BATCH_SIZE):
        batch = missing[i:i + BATCH_SIZE]
        try:
            results = _call_deepl(lang, batch)
        except TranslationError as error:
            failure = error
            if "403" in str(error) or "456" in str(error):   # clé ou quota : inutile de continuer
                break
            continue
        for source, translated in zip(batch, results):
            # une variable perdue casserait la page : on garde alors l'anglais
            if sorted(PLACEHOLDER.findall(source)) == sorted(PLACEHOLDER.findall(translated)):
                _store(lang, source, translated)
                count += 1
    for digest, fragment in list(_html_wanted.get(lang, {}).items()):
        if digest not in _cache.get(lang, {}):
            try:
                _store(lang, fragment, _call_deepl(lang, [fragment], is_html=True)[0])
                count += 1
            except TranslationError as error:
                failure = error
    if failure:
        raise failure
    return count


def _po_catalog(lang):
    """Phrases déjà traduites à la main dans locale/."""
    path = settings.BASE_DIR / "locale" / to_locale(lang) / "LC_MESSAGES" / "django.mo"
    if not path.exists():
        return {}
    with path.open("rb") as handle:
        return gettext_module.GNUTranslations(handle)._catalog


def _run(lang):
    from django.db import connection
    try:
        with _one_at_a_time:
            translate_language(lang)
    except TranslationError as error:
        logger.warning("Automatic translation incomplete for %s: %s", lang, error)
    except Exception as error:  # noqa: BLE001 - ne jamais journaliser la clé
        logger.warning("Automatic translation failed for %s (%s)", lang, type(error).__name__)
    finally:
        connection.close()


def _schedule(lang, now=False):
    with _lock:
        if not now and time.monotonic() - _jobs.get(lang, -RETRY_SECONDS) < RETRY_SECONDS:
            return None
        _jobs[lang] = time.monotonic()
    thread = threading.Thread(target=_run, args=(lang,), daemon=True)
    thread.start()
    return thread


def prepare(lang, wait=SWITCH_WAIT_SECONDS):
    """Au changement de langue : traduit tout de suite et attend, pour que la page suivante soit déjà traduite."""
    if not enabled() or lang == "en" or not missing_strings(lang):
        return
    thread = _schedule(lang, now=True)
    thread.join(wait)
    _load(lang, force=True)


# ---------------------------------------------------------------- lecture
def lookup(lang, message):
    if not enabled():
        return None
    digest = _hash(message)
    hit = _load(lang).get(digest)
    if hit is None and (message in source_strings() or message in _db_strings[1] or message in db_strings()):
        hit = _load(lang, max_age=MISSING_RELOAD_SECONDS).get(digest)
        if hit is None:
            _schedule(lang)
    return hit


def translate_html(lang, fragment):
    """Fragment HTML statique (pages légales). Retourne (html, traduit ?)."""
    if not enabled() or lang == "en":
        return fragment, False
    digest = _hash(fragment)
    hit = _load(lang).get(digest)
    if hit is not None:
        return hit, True
    wanted = _html_wanted.setdefault(lang, {})
    if digest not in wanted:
        wanted[digest] = fragment
        _jobs.pop(lang, None)        # nouveau fragment : ne pas attendre le prochain essai
    _schedule(lang)
    return fragment, False


class AutoFallback(gettext_module.NullTranslations):
    """Placé après les catalogues .po de la langue et avant l'anglais."""

    def __init__(self, lang, then):
        super().__init__()
        self.lang, self._fallback = lang, then

    def gettext(self, message):
        hit = lookup(self.lang, message.split("\x04")[-1])
        if hit is not None:
            return hit
        return self._fallback.gettext(message) if self._fallback else message

    def ngettext(self, msgid1, msgid2, n):
        hit = lookup(self.lang, msgid1 if n == 1 else msgid2)
        if hit is not None:
            return hit
        return self._fallback.ngettext(msgid1, msgid2, n) if self._fallback else (msgid1 if n == 1 else msgid2)


def install():
    """Ajoute AutoFallback aux catalogues Django (une fois par langue)."""
    from django.utils.translation import trans_real
    original = trans_real.translation
    if getattr(original, "_auto", False):
        return

    def translation(language):
        catalog = original(language)
        if language and not language.startswith("en") and not getattr(catalog, "_auto_done", False):
            catalog._fallback = AutoFallback(language, catalog._fallback)
            catalog._auto_done = True
        return catalog

    translation._auto = True
    trans_real.translation = translation
