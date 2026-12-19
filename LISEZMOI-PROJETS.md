# Mise à jour Market — publication immédiate, modification et suppression de projets

## Ce qui change
1. **Mise en vente immédiate** : le bouton « Publish now » met le projet en ligne tout de suite.
   Plus de file de modération, plus de vérification d'identité pour commencer à vendre.
   Les contrôles automatiques restent : fiche complète (titre, catégorie, description ≥ 50 caractères,
   image de couverture, prix de la licence personnelle) et fichier analysé/sûr.
2. **Modification libre** : toutes les étapes (infos, description, technologies, médias, fichiers, prix)
   restent modifiables, même quand le projet est en ligne. Les changements sont visibles dès l'enregistrement.
3. **Suppression** : bouton « Delete » dans Dashboard > Products.
   - Projet jamais vendu : supprimé définitivement (fiche, images, fichiers).
   - Projet déjà acheté : retiré de la boutique (archivé), les acheteurs gardent leur accès et leurs factures.
4. **Archiver / Republier** : un projet archivé peut être remis en vente (« Republish »).
5. Un projet **suspendu** par l'équipe ne peut ni être republié ni être archivé par le vendeur.

## Ce qui ne change pas
- La vérification d'identité (KYC) reste nécessaire **uniquement pour retirer l'argent** (retraits), pas pour vendre.
  Les ventes s'accumulent dans le solde du vendeur en attendant.
- L'administrateur garde le droit de suspendre/réactiver un projet (Admin > Products).
- Aucune migration de base de données.

## Fichiers
apps/products/services.py, apps/dashboard/views.py, apps/dashboard/urls.py,
templates/dashboard/seller/products.html, templates/dashboard/seller/product_edit.html,
templates/public/pages/how-to-sell.html, templates/public/pages/faq.html,
templates/public/legal/seller-terms.html, tests/test_product_manage.py
