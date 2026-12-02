from django.contrib import admin

from .models import AuditLog, ContactMessage
from .permissions import is_site_owner


def _owner_only(request):
    """Admin Django : propriétaire uniquement (ADMIN_EMAIL, e-mail confirmé), comme le tableau de bord."""
    return is_site_owner(request.user) and request.user.is_staff


admin.site.has_permission = _owner_only


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "target_type", "target_id")
    list_filter = ("action",)
    search_fields = ("action", "target_id")
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(ContactMessage)
