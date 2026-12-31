from django.utils.translation import gettext_lazy as _


def _i(url_name, label, icon):
    return {"url_name": url_name, "label": label, "icon": icon}


MENUS = {
    "buyer": [
        _i("dashboard:buyer_home", _("Overview"), "dashboard"),
        _i("dashboard:buyer_library", _("Library & downloads"), "download"),
        _i("dashboard:buyer_orders", _("Orders & invoices"), "receipt"),
        _i("dashboard:buyer_favorites", _("Favorites"), "heart"),
        _i("dashboard:buyer_reviews", _("My reviews"), "star"),
        _i("dashboard:affiliate", _("Affiliate program"), "users"),
        _i("dashboard:buyer_notifications", _("Notifications"), "bell"),
        _i("dashboard:buyer_security", _("Security"), "shield"),
        _i("dashboard:buyer_profile", _("Public profile"), "user"),
        _i("dashboard:settings", _("Settings"), "settings"),
    ],
    "seller": [
        _i("dashboard:seller_home", _("Overview"), "dashboard"),
        _i("dashboard:seller_products", _("Products"), "box"),
        _i("dashboard:seller_sales", _("Sales"), "receipt"),
        _i("dashboard:seller_revenue", _("Revenue & commissions"), "wallet"),
        _i("dashboard:seller_payouts", _("Payouts"), "wallet"),
        _i("dashboard:seller_payout_methods", _("Payout methods"), "wallet"),
        _i("dashboard:seller_reviews", _("Reviews"), "star"),
        _i("dashboard:seller_shop", _("Shop settings"), "store"),
        _i("dashboard:seller_verification", _("Identity verification"), "shield"),
    ],
    "admin": [
        _i("dashboard:admin_home", _("Overview"), "dashboard"),
        _i("dashboard:admin_users", _("Users"), "users"),
        _i("dashboard:admin_products", _("Products"), "box"),
        _i("dashboard:admin_moderation", _("Moderation queue"), "shield"),
        _i("dashboard:admin_orders", _("Orders & refunds"), "receipt"),
        _i("dashboard:admin_payouts", _("Payouts"), "wallet"),
        _i("dashboard:admin_affiliates", _("Affiliates"), "users"),
        _i("dashboard:admin_kyc", _("Identity checks"), "key"),
        _i("dashboard:admin_reports", _("Reports"), "flag"),
        _i("dashboard:admin_plans", _("Seller plans"), "tag"),
        _i("dashboard:admin_messages", _("Messages"), "mail"),
        _i("dashboard:admin_announce", _("Announcements"), "megaphone"),
        _i("dashboard:admin_security", _("Security"), "lock"),
        _i("dashboard:admin_audit", _("Audit log"), "file"),
        _i("dashboard:admin_system", _("System"), "activity"),
    ],
}


def spaces_for(user):
    """Espaces proposés dans le sélecteur de la barre du haut : acheteur et vendeur seulement.
    L'administration n'y figure plus : son lien est dans la barre latérale (propriétaire uniquement)."""
    s = [("buyer", _("Buyer"), "dashboard:buyer_home")]
    if user.is_seller:
        s.append(("seller", _("Seller"), "dashboard:seller_home"))
    return s


# Liens vendeur affichés aussi dans l'espace « Acheteur » : un vendeur doit toujours les trouver, où qu'il se trouve.
SELLER_SHORTCUTS = [
    _i("dashboard:seller_payout_methods", _("Payout methods"), "wallet"),
    _i("dashboard:seller_verification", _("Identity verification"), "shield"),
]


def menu_for(space, user):
    menu = list(MENUS[space])
    if space == "buyer" and getattr(user, "is_seller", False):
        menu += SELLER_SHORTCUTS
    return menu


# Pages de détail : le menu met en évidence la rubrique parente (ex. fiche utilisateur → « Users »).
PARENT_VIEW = {
    "dashboard:admin_user_detail": "dashboard:admin_users",
    "dashboard:admin_plan_new": "dashboard:admin_plans",
    "dashboard:admin_plan_edit": "dashboard:admin_plans",
    "dashboard:admin_moderation_detail": "dashboard:admin_moderation",
    "dashboard:admin_kyc_detail": "dashboard:admin_kyc",
}


def context(request, space, **extra):
    view_name = request.resolver_match.view_name if request.resolver_match else ""
    ctx = {"space": space, "menu": menu_for(space, request.user), "spaces": spaces_for(request.user),
           "current_view": PARENT_VIEW.get(view_name, view_name)}
    ctx.update(extra)
    return ctx


def _group(key, label, icon, items, current):
    links = [dict(item, active=item["url_name"] == current) for item in items]
    return {"key": key, "label": label, "icon": icon, "links": links, "open": any(link["active"] for link in links)}


def groups_for(space, user, current=""):
    """Barre latérale unique (modèle Mindus Forge) : groupes repliables selon le rôle.
    Affichage seulement : l'accès reste contrôlé par les décorateurs des vues."""
    if space == "admin" and getattr(user, "is_internal", False):
        groups = [_group("admin", _("Administration"), "shield", MENUS["admin"], current)]
    else:
        groups = [_group("account", _("My account"), "dashboard", MENUS["buyer"], current)]
        if getattr(user, "is_seller", False):
            groups.append(_group("seller", _("Seller"), "store", MENUS["seller"], current))
        if getattr(user, "is_internal", False):
            groups.append(_group("admin", _("Administration"), "shield", [_i("dashboard:admin_home", _("Admin panel"), "shield")], current))
    groups.append(_group("market", _("Marketplace"), "store", [
        _i("core:home", _("Home"), "external"),
        _i("products:explore", _("Explore products"), "search"),
        _i("sellers:list", _("Sellers"), "users"),
        _i("sellers:pricing", _("Pricing"), "tag"),
    ], current))
    groups.append(_group("help", _("Help & company"), "file", [
        _i("core:help", _("Help center"), "file"),
        _i("core:contact", _("Support"), "mail"),
        _i("core:about", _("About"), "users"),
    ], current))
    if not any(g["open"] for g in groups):
        groups[0]["open"] = True
    return groups
