# Variables d'environnement

Sur Render : *Dashboard → service → Environment*. En local : fichier `.env` (copie de `.env.example`).
Les valeurs d'exemple ci-dessous sont **fictives**.

| Variable | Utilité | Obligatoire | Où l'obtenir | Exemple |
|---|---|---|---|---|
| `ENVIRONMENT` | Étiquette d'environnement | Non | — | `production` |
| `DEBUG` | Mode debug (jamais `true` en prod : le démarrage échoue) | Non | — | `false` |
| `SECRET_KEY` | Clé secrète Django | **Oui (prod)** | `python -c "import secrets;print(secrets.token_urlsafe(64))"` ; Render peut la générer (`render.yaml`) | `xxxxxxxx` |
| `ALLOWED_HOSTS` | Hôtes autorisés (virgules) | Oui (prod) | — | `market.indpns.com` |
| `CSRF_TRUSTED_ORIGINS` | Origines HTTPS de confiance | Oui (prod) | — | `https://market.indpns.com` |
| `SITE_URL` | URL publique (liens e-mails, QR code) | Oui | — | `https://market.indpns.com` |
| `FRONTEND_URL` | Réservée (non utilisée : SSR) | Non | — | |
| `DATABASE_URL` | Connexion PostgreSQL Neon | **Oui (prod)** | Neon → Connection Details | `postgresql://u:p@ep-x-pooler.eu-central-1.aws.neon.tech/db?sslmode=require` |
| `NEON_DATABASE_URL` | Alias si `DATABASE_URL` est vide | Non | idem | |
| `DATABASE_SSL_REQUIRE` | Force SSL (défaut `true` en prod) | Non | — | `true` |
| `DATABASE_POOLED` | Force le mode PgBouncer (auto-détecté si l'hôte contient `-pooler`) | Non | — | `false` |
| `DB_CONN_MAX_AGE` | Durée de vie des connexions (s) | Non | — | `60` |
| `REDIS_URL` | Cache + Celery (sans Redis : cache mémoire, tâches synchrones) | Recommandée | Render Redis (liée dans `render.yaml`) | `redis://…` |
| `WEB_CONCURRENCY` | Workers Gunicorn | Non | — | `2` |
| `GUNICORN_TIMEOUT` | Timeout Gunicorn (s) | Non | — | `60` |
| `BREVO_API_KEY` | Clé API Brevo (envoi des e-mails en HTTPS ; sans elle, les e-mails ne sont qu'affichés en console → **les utilisateurs ne recevront rien**) | **Oui (prod)** | Brevo → SMTP & API → Clés API | `xkeysib-…` |
| `MAIL_FROM` | Expéditeur des e-mails (doit être validé dans Brevo) | **Oui (prod)** | Brevo → Expéditeurs | `INDPNS Market <no-reply@indpns.com>` |
| `DEFAULT_FROM_EMAIL` | Ancien nom de l'expéditeur, utilisé seulement si `MAIL_FROM` est vide | Non | — | `INDPNS Market <no-reply@indpns.com>` |
| `BREVO_TIMEOUT` | Délai d'attente de l'API Brevo (secondes, défaut 15) | Non | — | `15` |
| `EMAIL_HOST` `EMAIL_PORT` `EMAIL_HOST_USER` `EMAIL_HOST_PASSWORD` `EMAIL_USE_TLS` | SMTP historique, repli facultatif (ignoré dès que `BREVO_API_KEY` est définie) | Non | — | — |
| `EMAIL_VERIFICATION_REQUIRED` | Confirmation e-mail obligatoire (défaut `true`) | Non | — | `true` |
| `AWS_STORAGE_BUCKET_NAME` `AWS_ACCESS_KEY_ID` `AWS_SECRET_ACCESS_KEY` `AWS_S3_ENDPOINT_URL` `AWS_S3_REGION_NAME` | Stockage S3-compatible (fichiers vendus privés + visuels publics). Sans eux : disque local **éphémère sur Render** | **Oui (prod)** | AWS S3 / Cloudflare R2 / Backblaze B2 | |
| `DOWNLOAD_LINK_TTL` | Durée de vie des liens de téléchargement (s) | Non | — | `300` |
| `PAYMENT_PROVIDER` | `stripe` ou vide (= mode catalogue) | Non | — | `stripe` |
| `STRIPE_SECRET_KEY` `STRIPE_PUBLISHABLE_KEY` `STRIPE_WEBHOOK_SECRET` | Stripe | Si Stripe | dashboard.stripe.com | `sk_test_…` |
| `PAYPAL_*` | Réservées : l'adaptateur PayPal n'est **pas implémenté** | Non | | |
| `PAYOUT_HOLD_DAYS` / `MIN_PAYOUT_AMOUNT` | Délai de rétention avant retrait / minimum | Non | — | `14` / `20.00` |
| `SUBSCRIPTIONS_ENABLED` | Réservée : facturation d'abonnements non implémentée | Non | | `false` |
| `GOOGLE_CLIENT_ID` `GOOGLE_CLIENT_SECRET` | Connexion Google (actif seulement si les DEUX sont définis). Rappel à déclarer : `<SITE_URL>/accounts/oauth/google/callback/` | Non | console.cloud.google.com | |
| `GITHUB_CLIENT_ID` `GITHUB_CLIENT_SECRET` | Connexion GitHub (idem). Rappel : `<SITE_URL>/accounts/oauth/github/callback/` | Non | github.com/settings/developers | |
| `ADMIN_PANEL_PASSWORD_HASH` | Empreinte du mot de passe à ressaisir pour ouvrir l'administration (`python manage.py admin_password_hash`). Sans elle ni `ADMIN_PANEL_PASSWORD` : administration fermée | **Oui** | commande ci-contre | `pbkdf2_sha256$…` |
| `ADMIN_PANEL_PASSWORD` | Variante en clair (moins sûre ; l'empreinte prime si les deux existent) | Non | — | |
| `ADMIN_GATE_TTL_MINUTES` `ADMIN_GATE_MAX_HOURS` | Reverrouillage après inactivité (30) / durée maximale (8) | Non | — | `30` `8` |
| `ANTIVIRUS_ENABLED` `ANTIVIRUS_REQUIRED` `ANTIVIRUS_CLAMD_HOST` `ANTIVIRUS_CLAMD_PORT` | ClamAV (clamd) | Non | serveur clamd à héberger | |
| `MAX_PRODUCT_FILE_MB` `MAX_IMAGE_MB` `BLOCKED_ARCHIVE_EXTENSIONS` … | Limites d'upload | Non | — | `200` |
| `ADMIN_URL` | Chemin de l'admin Django (changez-le) | Non | — | `gestion-7f3k/` |
| `ADMIN_EMAIL` | Seul compte (e-mail confirmé) autorisé dans le tableau de bord administrateur `/dashboard/admin/` et dans l'admin Django | Non | — | `parisienthis@gmail.com` (défaut) |
| `SENTRY_DSN` | Suivi d'erreurs | Non | sentry.io | |
| `BOOTSTRAP_MIGRATIONS` | `1` = génère les migrations initiales au build si le dépôt n'en a pas | Non | — | `0` |
| `SUPABASE_DATABASE_URL` | Base Supabase (session pooler, port 5432, mot de passe encodé). Active la migration automatique Neon → Supabase (voir `LISEZMOI-MIGRATION-SUPABASE.md`). À définir sur le service web **et** le worker | Non | Supabase → Connect → Session pooler | `postgresql://postgres.<ref>:<mdp>@aws-…pooler.supabase.com:5432/postgres` |
| `NEON_TO_SUPABASE_DRY_RUN` | `1` = simulation : copie puis annule tout, Market reste sur Neon | Non | — | `1` |
| `NEON_TO_SUPABASE_OVERWRITE` | `1` = autorise à écraser des tables Supabase déjà remplies (refusé par défaut) | Non | — | `0` |
| `NEON_TO_SUPABASE_DISABLED` | `1` = ignore la migration et utilise `DATABASE_URL` (retour d'urgence) | Non | — | `0` |
