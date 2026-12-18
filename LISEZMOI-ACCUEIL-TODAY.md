# Indpns Market : accueil « Today » (agencement façon BetaList mobile)

Seul l'agencement est repris ; marque, textes et images restent ceux de Market.

## Fichiers (à copier par-dessus le projet, mêmes chemins)
- `apps/core/views.py` : `home()` ajoute `today`, `featured` (6 produits avec visuel, mélangés à chaque visite), `new_today` (12 derniers), `chips`, `fav_ids`.
- `apps/core/templatetags/core_tags.py` : filtre `cat_emoji` (pastilles).
- `templates/public/home.html` : date + « Today », pastilles, carrousel « Featured », « New today » (colonnes de 4 lignes, défilement horizontal), « Popular » en grandes cartes, puis Free / Top rated, comment ça marche, créateurs, vendeur.
- `templates/public/components/product_row.html` (nouveau) : icône arrondie 64 px, titre, description sur 2 lignes, cœur favori (réutilise `favorites.js`).
- `templates/public/components/product_feature.html` (nouveau) : grande carte avec badge, logo + nom + description.
- `templates/public/components/navbar.html` : sous 1000 px, icônes recherche, thème (lune) et compte.
- `templates/public/base.html` : charge `css/today.css`.
- `static/css/tokens.css` : **mode sombre en noir pur** (fond #000, cartes/barre #0D0D0D, bordures #262626) sur tout le site (toutes les pages utilisent ces variables).
- `static/css/today.css` (nouveau) : styles, clair/sombre via les tokens.

## Notes
- « Top rated » devient une liste classée 1, 2, 3… (comme « Popular this week » de la capture).
- Aucune migration, aucun changement de modèle. Le « Featured » est une sélection aléatoire (pas de champ « boost »).
- Les cartes `product_card.html` de la page Explorer ne changent pas.
- Redéployez ; `collectstatic` est déjà lancé par le Dockerfile.
