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
        _i("dashboard:buyer_notifications", _("Notifications"), "bell"),
        _i("dashboard:buyer_security", _("Security"), "shield"),
        _i("dashboard:buyer_profile", _("Profile & settings"), "user"),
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
