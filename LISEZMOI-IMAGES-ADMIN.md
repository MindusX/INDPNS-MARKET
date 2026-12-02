# Correctif : images de produits cassées + lien Administration dans la barre latérale

(À appliquer après le zip « style pro + console admin » : plusieurs fichiers le prolongent.)

## Mise en place
Copiez les fichiers de ce zip aux mêmes chemins, puis `git add . && git commit -m "Images produits + lien admin" && git push`. Aucune migration, aucune dépendance.

## 1) Lien Administration
- Le sélecteur du haut de page n'affiche plus que **Buyer** et **Seller**.
- **Administration** est maintenant dans la barre latérale du tableau de bord (au-dessus de « Marketplace »), visible **uniquement** pour le compte propriétaire (`ADMIN_EMAIL`). Sur téléphone, il reste dans le menu (☰) sous « Admin overview ».

## 2) Images de produits
Ce que le code fait désormais :
- **Détection du vrai type de l'image** à l'envoi et à l'affichage (JPEG, PNG, GIF, WebP) : une image enregistrée avec un type absent ou faux, ou sans extension, s'affiche au lieu d'être servie en « téléchargement » (cause d'image cassée).
- **Adresses d'images versionnées** (`?v=2`) : les navigateurs qui avaient gardé une mauvaise réponse en cache (1 an) la rechargent.
- **Plus d'icône « image cassée »** : si un fichier est introuvable, un visuel neutre s'affiche à la place.
- **Vendeur** : dans Produit > Médias, un message signale la couverture ou l'image de galerie dont le fichier a disparu.
- **Admin > System** : ligne « Product images » (ex. « 12 found · 3 missing ») et ligne « Public images storage ».
- **Commande** `python manage.py check_media` (Shell Render) : liste les images manquantes ; `--http` teste aussi l'adresse publique de chaque image (détecte un bucket S3 non public) ; `--clear` retire les références cassées.

Ce que le code ne peut pas faire : **récupérer un fichier qui n'existe plus.** Si l'admin System affiche des images « missing », elles ont été envoyées quand le stockage était le disque de Render (effacé à chaque déploiement) : les vendeurs doivent les renvoyer, maintenant qu'elles sont gardées dans la base.
Si vous utilisez S3 (variables `AWS_*`), les images doivent être lisibles publiquement : sinon elles restent cassées ; `check_media --http` le montre.

## Fichiers
Modifiés : `apps/core/storage.py`, `apps/core/views.py`, `apps/dashboard/{navigation,views,views_admin}.py`, `static/css/pro.css`, `static/js/main.js`, `templates/dashboard/components/sidebar.html`, `templates/dashboard/seller/product_edit.html`
Nouveaux : `apps/core/management/commands/check_media.py`, `static/js/modules/media_fallback.js`, `tests/test_media_and_nav.py`

## Tests
`python manage.py test tests` (Django n'était pas disponible là où j'ai travaillé : lancez-les avant la mise en production).
