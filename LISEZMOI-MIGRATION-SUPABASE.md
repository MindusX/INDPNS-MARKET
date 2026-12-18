# INDPNS Market — migration Neon → Supabase (automatique, une seule fois)

## Fichiers de ce zip (à copier à la racine du projet, mêmes dossiers)
| Fichier | Action |
|---|---|
| `neon_to_supabase.py` | **ajouter** (toute la migration) |
| `config/settings/base.py` | **remplacer** (une seule zone modifiée : le choix de la base) |
| `docker-entrypoint.sh` | **remplacer** (lance la migration avant `migrate`) |
| `scripts/predeploy.sh` | **remplacer** (idem, pour un service Render « Python ») |
| `Procfile`, `render.yaml` | **remplacer** (commandes de démarrage + nouvelle variable) |
| `docs/ENVIRONMENT_VARIABLES.md` | **remplacer** (documente les nouvelles variables) |
| `tests/test_neon_to_supabase.py` | **ajouter** (facultatif, 52 tests de logique) |

Aucune nouvelle dépendance : `psycopg[binary]` (v3) est déjà dans `requirements.txt`.

## La variable d'environnement à ajouter
**`SUPABASE_DATABASE_URL`** — sur le service **web** de Market **et** sur le service **worker** (Celery), avec la même valeur.

```
postgresql://postgres.sjfoyctsecbwqygxencr:MOT_DE_PASSE@aws-2-us-east-1.pooler.supabase.com:5432/postgres
```
- C'est la ligne `DIRECT_URL` de Supabase : **port 5432** (session pooler). Ne prenez pas la ligne `DATABASE_URL` (port 6543, `?pgbouncer=true`).
- Remplacez `MOT_DE_PASSE` (sans crochets) par le mot de passe de la base, **encodé** : `/` devient `%2F`, `@` devient `%40`, `#` devient `%23`. Si ce mot de passe est le même que pour Mindus Forge, reprenez exactement la même écriture encodée que dans sa variable.
- **Ne modifiez pas `DATABASE_URL`** (Neon) : c'est la source de la copie.

## Comment ça marche
- Au démarrage, `python neon_to_supabase.py` (lancé par `docker-entrypoint.sh`, ou `scripts/predeploy.sh`) cherche dans Supabase le marqueur « migration terminée » (table `_market_migration`).
  - **Pas de marqueur** → copie complète de toutes les tables et données, vérification, puis Market utilise Supabase.
  - **Marqueur présent** (tous les redémarrages suivants) → rien n'est copié.
  - **Échec** → rien n'est enregistré dans Supabase, Market continue sur Neon, nouvel essai au démarrage suivant. Le démarrage n'est jamais bloqué.
- Copie **atomique** (une transaction, marqueur inclus) à partir d'un instantané cohérent de Neon (lecture seule).
- Après la copie : lignes comptées table par table (une différence annule tout), compteurs d'identifiants recalés, sécurité RLS activée.
- Les réglages Django (`base.py`) ne font que **lire** le marqueur pour choisir la base : `collectstatic`, `migrate` ou Celery ne copient jamais rien.
- Le worker Celery exécute `python neon_to_supabase.py --wait 180` : il attend que le service web ait terminé, puis démarre sur la bonne base.
- Les migrations Django (`django_migrations`) sont copiées avec le reste : `manage.py migrate` et `sync_schema` ne trouvent rien à faire après la copie.

## Marche à suivre conseillée
1. Remplacez/ajoutez les fichiers, définissez `SUPABASE_DATABASE_URL` (web **et** worker).
2. **Essai à blanc (recommandé)** : ajoutez `NEON_TO_SUPABASE_DRY_RUN=1` sur le service web, déployez. Logs attendus :
   `Neon : N tables à copier.` … `Vérification OK : N tables, X lignes identiques des deux côtés.` … `SIMULATION terminée`.
   Market reste sur Neon, Supabase reste vide.
3. **Migration réelle** : supprimez `NEON_TO_SUPABASE_DRY_RUN`, redéployez (web d'abord ; le worker attend). Logs : `MIGRATION TERMINÉE … Market utilise maintenant Supabase.`
4. Vérifiez dans Supabase (*Table Editor*) : tables présentes, `_market_migration` avec `status: done`. Testez inscription, connexion, boutique, commande.

**Commande de démarrage personnalisée dans Render ?** Si vous avez saisi vous-même la commande dans le tableau de bord (au lieu du Dockerfile ou de `render.yaml`), faites-la précéder de `python neon_to_supabase.py;` (web) ou `python neon_to_supabase.py --wait 180;` (worker). Sinon rien ne migre et Market reste sur Neon (c'est sans danger).

## Ce qu'il faut savoir
- **Fenêtre d'écriture** : la copie est un instantané. Ce qui est écrit sur Neon après cet instant et avant l'arrêt de l'ancienne instance (commandes, inscriptions) n'est pas repris. Déployez quand il y a peu d'activité, et contrôlez les dernières commandes ensuite.
- **Images stockées en base** : sans S3, Market garde ses images dans la base (`DatabaseStorage`), donc la copie peut être plus longue et plus lourde que pour un site sans fichiers. Supabase gratuit : 500 Mo. Comparez avec la taille de Neon (*Storage*) avant.
- **Neon n'est pas supprimée** : gardez-la 1 à 2 semaines. Elle porte le marqueur `_market_migrated` : si Supabase est un jour injoignable au démarrage, Market n'ira pas retomber sur les données périmées de Neon.
- **Retour d'urgence** : `NEON_TO_SUPABASE_DISABLED=1` remet Market sur Neon, avec les données *d'avant* la migration.
- **RLS** : Supabase expose les tables publiques via une API REST ; elles ont RLS activée (aucune règle publique). Market n'est pas affecté (rôle `postgres`). Les tables créées plus tard sont sécurisées à chaque démarrage (`--harden`).
- **Quand supprimer Neon** : dans Render, mettez la même chaîne dans `DATABASE_URL` et dans `SUPABASE_DATABASE_URL` (web et worker), puis supprimez le projet Neon.
- **Mot de passe** : si la base Market partage le mot de passe de Mindus Forge et qu'il a été collé dans un chat, réinitialisez-le (*Project Settings → Database*) et mettez la nouvelle valeur encodée dans les variables.

## Modifications de fichiers existants
- `config/settings/base.py` : si `SUPABASE_DATABASE_URL` est définie, la base est choisie par `neon_to_supabase.resolve_database_url(migrate=False)` ; sinon rien ne change.
- `docker-entrypoint.sh` / `scripts/predeploy.sh` : `python neon_to_supabase.py || true` avant `migrate`, et `--harden` à la fin.
- `Procfile` / `render.yaml` : commandes de démarrage (web, worker) et variable `SUPABASE_DATABASE_URL`.

## Tests
`python tests/test_neon_to_supabase.py` : 52 tests avec de fausses bases (URL, décisions, migration unique, repli, ordre du SQL, refus d'écraser, attente du worker, choix de la base par les réglages Django). Ils ne remplacent pas l'essai à blanc sur Render, qui est le vrai test contre PostgreSQL.
