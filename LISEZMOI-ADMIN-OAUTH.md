# Indpns Market : barrière admin + connexion Google / GitHub

Ce zip part de la version **déjà migrée vers Supabase** (le `config/settings/base.py` inclus contient le bloc Supabase) : copiez-le par-dessus le projet sans crainte.

## 1. Barrière mot de passe administrateur
- Après connexion ou inscription, le propriétaire (ADMIN_EMAIL, e-mail confirmé) arrive sur le tableau de bord normal. Le menu affiche un seul bouton **« Admin panel »** (invisible pour tous les autres).
- Ce bouton mène à la page « Security check » : saisie du mot de passe administrateur, puis ouverture de l'admin. L'admin Django (`ADMIN_URL`) est derrière la même barrière, même par URL directe.
- Le mot de passe est comparé côté serveur à une variable d'environnement. **Si aucune n'est définie, l'administration reste fermée.**
- Protections : 5 essais ratés = blocage 15 min (par compte et par IP), journal d'audit (`admin.unlocked`, `admin.unlock_failed`…), reverrouillage après 30 min d'inactivité ou 8 h, bouton « Lock admin panel » dans l'espace admin, nouvel identifiant de session à l'ouverture.

### À faire sur Render (avant de déployer)
1. Générer l'empreinte (le mot de passe n'apparaît nulle part) : ouvrez un Shell Render ou votre poste avec le projet et lancez  
   `python manage.py admin_password_hash`  
   (12 caractères minimum, différent de votre mot de passe de compte et de ceux de Supabase.)
2. Coller la valeur affichée dans la variable **`ADMIN_PANEL_PASSWORD_HASH`** (service web).  
   Plus simple mais moins sûr : `ADMIN_PANEL_PASSWORD` avec le mot de passe en clair.

## 2. Connexion et inscription Google / GitHub
Boutons « Continue with Google / GitHub » sur les pages de connexion et d'inscription, visibles seulement si les variables du fournisseur sont définies.
- Un compte est créé au premier passage ; si l'e-mail existe déjà, le compte est rattaché, **uniquement si le fournisseur certifie l'e-mail**.
- Un compte créé avec cet e-mail mais jamais confirmé perd son mot de passe et ses sessions (anti pré-piratage).
- Protection par `state` à usage unique + PKCE ; aucun jeton conservé ; aucune migration de base.

### À créer chez les fournisseurs
Définissez d'abord `SITE_URL` sur Render (ex. `https://market.indpns.com`), puis :
- **Google** (console.cloud.google.com > APIs & Services > Credentials > OAuth client ID, type « Web application ») — URI de redirection autorisée : `https://market.indpns.com/accounts/oauth/google/callback/`  
  → variables `GOOGLE_CLIENT_ID` et `GOOGLE_CLIENT_SECRET`.
- **GitHub** (github.com/settings/developers > OAuth Apps > New) — Authorization callback URL : `https://market.indpns.com/accounts/oauth/github/callback/`  
  → variables `GITHUB_CLIENT_ID` et `GITHUB_CLIENT_SECRET`.
Ne partagez jamais les secrets dans une conversation.

## Fichiers
Nouveaux : `apps/core/admin_gate.py`, `apps/dashboard/views_gate.py`, `apps/core/management/commands/admin_password_hash.py`, `apps/accounts/oauth.py`, `apps/accounts/views_oauth.py`, `templates/dashboard/admin/gate.html`, `templates/auth/components/oauth_buttons.html`, `tests/test_admin_gate.py`, `tests/test_oauth.py`.
Modifiés : `config/settings/base.py`, `apps/core/permissions.py`, `apps/core/context_processors.py`, `apps/accounts/urls.py`, `apps/dashboard/urls.py`, `apps/dashboard/views.py`, `templates/auth/login.html`, `templates/auth/register.html`, `templates/components/sidebar.html`, `templates/components/full_menu.html`, `templates/dashboard/components/sidebar.html`, `static/css/auth.css`, `tests/test_admin_console.py` (le propriétaire n'est plus redirigé vers l'admin), `docs/ENVIRONMENT_VARIABLES.md`.

## Tests
`python manage.py test tests apps` (la barrière est coupée pendant les tests existants, et réactivée dans `test_admin_gate.py`).
