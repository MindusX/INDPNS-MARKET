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
RETRY_SECONDS = 600
PLACEHOLDER = re.compile(r"%\([A-Za-z0-9_]+\)[a-z]|%[sd]|\{[A-Za-z0-9_]*\}")

_cache = {}      # lang -> {hash: traduction}
_loaded = {}     # lang -> instant du dernier chargement
_jobs = {}       # lang -> instant du dernier lancement
_html_wanted = {}  # lang -> {hash: fragment HTML statique (pages légales)}
_lock = threading.Lock()


def enabled():
    return bool(getattr(settings, "DEEPL_API_KEY", ""))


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


# ---------------------------------------------------------------- cache
def _load(lang, force=False):
    if not force and time.monotonic() - _loaded.get(lang, -RELOAD_SECONDS) < RELOAD_SECONDS:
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


def _call_deepl(lang, texts, is_html=False):
    key = settings.DEEPL_API_KEY
    host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
    data = {"text": texts if is_html else [_protect(t) for t in texts], "source_lang": "EN",
            "target_lang": DEEPL_CODES.get(lang, lang.upper()), "tag_handling": "html" if is_html else "xml"}
    if not is_html:
        data["ignore_tags"] = ["x"]
    response = requests.post(f"https://{host}/v2/translate", json=data, headers={"Authorization": f"DeepL-Auth-Key {key}"}, timeout=30)
    response.raise_for_status()
    out = [t["text"] for t in response.json()["translations"]]
    return out if is_html else [_restore(t) for t in out]


def _store(lang, source, translated):
    from .models import TranslationCache
    digest = _hash(source)
    TranslationCache.objects.get_or_create(lang=lang, source_hash=digest, defaults={"source_text": source, "translated_text": translated})
    _cache.setdefault(lang, {})[digest] = translated


def translate_language(lang):
    """Traduit tout ce qui manque pour une langue. Retourne le nombre de phrases ajoutées."""
    if not enabled() or lang == "en":
        return 0
    done = _load(lang, force=True)
    catalog = _po_catalog(lang)
    missing = sorted(s for s in source_strings() if _hash(s) not in done and s not in catalog)
    count = 0
    for i in range(0, len(missing), 40):
        batch = missing[i:i + 40]
        for source, translated in zip(batch, _call_deepl(lang, batch)):
            # une variable perdue casserait la page : on garde alors l'anglais
            if sorted(PLACEHOLDER.findall(source)) == sorted(PLACEHOLDER.findall(translated)):
                _store(lang, source, translated)
                count += 1
    for digest, fragment in list(_html_wanted.get(lang, {}).items()):
        if digest not in _cache.get(lang, {}):
            _store(lang, fragment, _call_deepl(lang, [fragment], is_html=True)[0])
            count += 1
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
        translate_language(lang)
    except Exception:  # noqa: BLE001 - quota, réseau : nouvel essai plus tard ; ne jamais journaliser la clé
        logger.warning("Automatic translation failed for %s", lang)
    finally:
        connection.close()


def _schedule(lang):
    with _lock:
        if time.monotonic() - _jobs.get(lang, -RETRY_SECONDS) < RETRY_SECONDS:
            return
        _jobs[lang] = time.monotonic()
    threading.Thread(target=_run, args=(lang,), daemon=True).start()


# ---------------------------------------------------------------- lecture
def lookup(lang, message):
    if not enabled():
        return None
    hit = _load(lang).get(_hash(message))
    if hit is None and message in source_strings():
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
