#!/bin/sh
# Démarrage Render (Docker) : migrations -> seed -> gunicorn.
set -e
export DJANGO_SETTINGS_MODULE=config.settings.production

# Premier déploiement : si le dépôt n'a pas de migrations commitées, on génère les migrations INITIALES
# (création de tables uniquement). Recommandé ensuite : les générer en local et les commiter.
if [ -z "$(find apps -path '*/migrations/0001_*.py' | head -1)" ]; then
  echo ">> Aucune migration trouvée : génération des migrations initiales"
  python manage.py makemigrations accounts core catalog sellers licenses products orders payments commissions payouts reviews moderation notifications affiliates || echo "!! makemigrations a échoué"
fi

# Migration Neon -> Supabase (une seule fois, si SUPABASE_DATABASE_URL est définie ; sinon ne fait rien).
# Ne bloque jamais le démarrage : en cas d'échec, Market reste sur Neon.
python neon_to_supabase.py || true

python manage.py migrate --noinput
# Synchronisation automatique du schéma : crée les tables/colonnes ajoutées depuis la première installation (additif, idempotent).
python manage.py sync_schema || echo "!! sync_schema a échoué (voir les erreurs ci-dessus)"
python manage.py seed_initial || echo "!! seed_initial a échoué"
# Supabase : active la sécurité RLS sur les tables créées par les commandes ci-dessus (sans effet sur Neon).
python neon_to_supabase.py --harden || true

exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-10000} --workers ${WEB_CONCURRENCY:-1} --timeout ${GUNICORN_TIMEOUT:-60} --access-logfile -
