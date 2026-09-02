from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from peopleos.apps.accounts.models import User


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
