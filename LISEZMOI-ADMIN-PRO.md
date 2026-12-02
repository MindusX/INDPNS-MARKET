# INDPNS Market : style « pro » (comme Mindus Forge) + console admin réservée au propriétaire

## Mise en place (3 étapes)
1. Copiez les fichiers de ce zip **aux mêmes chemins** dans le projet (ils remplacent ou complètent les existants).
2. `git add . && git commit -m "Style pro + console admin" && git push` : Render redéploie.
3. Inscrivez-vous sur le site avec **parisienthis@gmail.com**, confirmez l'e-mail, connectez-vous : le lien **Admin** apparaît dans le menu (`/dashboard/admin/`).

Aucune migration (aucun modèle modifié), aucune nouvelle dépendance. `collectstatic` (déjà dans votre build) publie `pro.css`.

## Accès : un seul compte
- Seul le compte dont l'e-mail est **`ADMIN_EMAIL`** (par défaut `parisienthis@gmail.com`, variable Render facultative) **et dont l'e-mail est confirmé** peut ouvrir la console. La confirmation est obligatoire : sinon quelqu'un pourrait s'inscrire avant vous avec votre adresse.
- Tous les autres comptes reçoivent une erreur 403, **même ceux qui avaient un rôle admin, support ou moderator** (ces rôles n'ouvrent plus l'administration). Le lien Admin n'apparaît que pour vous.
- L'admin Django (`/admin/` ou `ADMIN_URL`) est réservé au même compte. À votre première connexion normale, le compte reçoit automatiquement les droits staff/superadmin nécessaires.
- E-mail de confirmation qui n'arrive pas (Brevo pas encore configuré) : Shell Render, puis `python manage.py make_owner` (confirme l'e-mail du compte `ADMIN_EMAIL` et active les droits ; ne touche à aucun mot de passe).

## La console (`/dashboard/admin/`)
| Rubrique | Ce qu'elle permet |
|---|---|
| Overview | À traiter (modération, vérifications d'identité, reversements, signalements, messages), chiffres clés, ventes des 14 derniers jours, activité récente |
| Users | Recherche, filtres (actifs, suspendus, e-mail non confirmé, vendeurs) ; fiche : suspendre avec motif (sessions fermées), réactiver, confirmer l'e-mail, fermer toutes les sessions, historique |
| Products | Tous les produits par statut, recherche, suspendre (motif obligatoire) / réactiver |
| Moderation queue, Orders & refunds, Payouts, Identity checks, Reports | Repris de l'existant, désormais réservés au propriétaire ; commandes filtrables |
| Seller plans | Créer/modifier les offres de la page Tarifs (prix, commission en %, fonctions, populaire, visible) |
| Messages | Boîte du formulaire de contact : répondre par e-mail, marquer traité, supprimer |
| Announcements | Notification dans l'application à tous, aux vendeurs, aux acheteurs ou à un utilisateur (aucun e-mail envoyé) |
| Security | Connexions échouées/réussies sur 24 h, adresses IP les plus actives, recherche |
| Audit log | Journal de toutes les actions sensibles, avec recherche |
| System | État de la configuration (e-mail, paiements, stockage, chiffrement…), sans jamais afficher de valeur secrète |

Chaque action sensible est écrite dans le journal d'audit.

## Style « pro »
Nouvelle feuille `static/css/pro.css`, chargée en dernier par les trois gabarits de base. **Aucune couleur ajoutée ni modifiée** : tout vient de `tokens.css` (mode clair et sombre inclus).
- Tableau de bord : pages « à plat », contenu posé directement dans l'interface (plus de cartes), filets fins, bandeau de chiffres sans boîtes, titres de page sans bannière, actions rapides en lignes, onglets soulignés.
- Page **Tarifs** : cartes de plans pro (prix, ligne clé « commission par vente », liste de fonctions, un bouton), tableau de comparaison à plat. Le sélecteur mensuel/annuel est inchangé.
- Partout : aucune ombre ni survol qui « flotte », rayons de 8 px, badges et tableaux sobres.

## Tests
`python manage.py test tests` : `tests/test_admin_console.py` (nouveau) couvre l'accès (e-mail confirmé, casse, adresses voisines, rôles refusés, admin Django) et chaque fonction de la console. Les tests existants qui utilisaient un rôle « admin » utilisent maintenant le propriétaire.

## À savoir
- Je n'ai pas pu lancer Django ici : le code a été vérifié par analyse statique (routes, imports, noms, balises) et les pages prévisualisées dans un navigateur. **Lancez les tests avant la mise en production.**
- Les nouveaux textes sont en anglais (comme le reste du code source) ; les traductions françaises passent par `makemessages`.
- Retour arrière : remettre les anciens fichiers ; pour masquer seulement le nouveau style, retirer le `<link>` vers `pro.css` dans les trois gabarits de base.
