from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from peopleos.apps.accounts.models import AccessLog, EntityMembership, User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    """Admin bypasses view mixins entirely, so keep it narrow and superuser-only."""

    ordering = ["email"]
    list_display = ["email", "full_name", "is_active", "is_staff"]
    search_fields = ["email", "full_name"]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal", {"fields": ("full_name",)}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "full_name", "password1", "password2")}),)

    def has_module_permission(self, request) -> bool:  # type: ignore[no-untyped-def]
        return bool(request.user and request.user.is_superuser)


@admin.register(EntityMembership)
class EntityMembershipAdmin(admin.ModelAdmin):
    list_display = ["user", "entity"]
    list_filter = ["entity"]
    search_fields = ["user__email", "entity__name"]

    def has_module_permission(self, request) -> bool:  # type: ignore[no-untyped-def]
        return bool(request.user and request.user.is_superuser)


@admin.register(AccessLog)
class AccessLogAdmin(admin.ModelAdmin):
    """Readable, never writable.

    The model refuses edits and deletes itself; this closes the admin as well,
    so the trail cannot be tidied from either direction.
    """

    list_display = ["created_date", "user", "content_type", "object_id", "view_name", "ip_address"]
    list_filter = ["content_type", "created_date"]
    search_fields = ["user__email", "object_id", "view_name"]
    date_hierarchy = "created_date"

    def has_module_permission(self, request) -> bool:  # type: ignore[no-untyped-def]
        return bool(request.user and request.user.is_superuser)

    def has_add_permission(self, request) -> bool:  # type: ignore[no-untyped-def]
        return False

    def has_change_permission(self, request, obj=None) -> bool:  # type: ignore[no-untyped-def]
        return False

    def has_delete_permission(self, request, obj=None) -> bool:  # type: ignore[no-untyped-def]
        return False
