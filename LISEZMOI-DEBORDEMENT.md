# Correctif : pages qui débordent de l'écran sur téléphone

(À appliquer après les zips précédents : `pro.css` est prolongé.)

## Mise en place
Copiez les fichiers de ce zip aux mêmes chemins, puis `git add . && git commit -m "Pages sans débordement" && git push`. Aucune migration, aucune dépendance. Videz le cache du navigateur (ou rechargez deux fois) pour voir le nouveau `pro.css`.

## Cause (reproduite sur vos captures)
Sur téléphone, une colonne de grille écrite `1fr` prend la **largeur minimale de son contenu**. Sur la page produit, la barre d'onglets (Description, Détails, Documentation…, sur une seule ligne) imposait environ 540 px : toute la colonne (image, panneau de licences, barre d'achat) devenait plus large que l'écran de 360 px. Même mécanisme sur les pages de connexion, les pages À propos / Aide / FAQ… Autres causes trouvées :
- page de modération : image à largeur fixe (360 px) et tableau des fichiers sans cadre défilant ;
- barre du haut du tableau de bord : logo + Acheteur/Vendeur + cloche + profil trop larges pour 320–360 px ;
- sélecteurs d'onglets de statut (modération) plus larges que l'écran ;
- long e-mail, longue adresse ou libellé de bouton sans retour à la ligne.

## Ce qui a été corrigé (`static/css/pro.css`, section « Jamais plus large que l'écran »)
- colonnes `minmax(0, 1fr)` et éléments de grille qui peuvent rétrécir (page produit, explorer, contact, héros des pages, connexion, menus, formulaires…) ;
- grilles automatiques dont les colonnes ne dépassent jamais la largeur disponible ;
- images et vidéos bornées à leur cadre ; galerie du produit dans son cadre ;
- texte long (mot, e-mail, URL) coupé au lieu d'élargir la page ; boutons à libellé long qui passent à la ligne ;
- tableaux qui défilent dans leur cadre, y compris dans les pages légales ;
- barre du haut compacte (logo masqué sous 420 px), en-tête de connexion qui passe à la ligne ;
- filet de sécurité : la page n'a plus jamais de défilement horizontal.

Et dans `templates/dashboard/admin/moderation_detail.html` : image bornée (plus de largeur fixe) et tableau des fichiers dans un cadre défilant.

## Vérification
J'ai testé 72 pages dans un vrai navigateur à 320, 360 et 390 px (images de 2400 px de large, titres et adresses très longs), avec le filet de sécurité désactivé pour contrôler les corrections elles-mêmes : avant, 12 pages débordaient (jusqu'à 543 px sur 360) ; après, aucune. Contrôle aussi à 768, 1024 et 1440 px (page produit, accueil, explorer, tarifs, tableau de bord, connexion) : aucun changement de mise en page ni débordement.
Non testé ici : la page légale (gabarit non rendu par mon banc d'essai) et l'exécution Django réelle. Lancez `python manage.py test tests` (nouveau : `tests/test_responsive.py`) avant la mise en production.
