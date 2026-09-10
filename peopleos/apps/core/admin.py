"""Reference-data admin.

Admin bypasses every view mixin, so it is superuser-only - see
docs/05-SECURITY-AND-DATA-PROTECTION.md.
"""

from django.contrib import admin

from peopleos.apps.core.models import Department, Entity, Location


class SuperuserOnlyAdmin(admin.ModelAdmin):
    def has_module_permission(self, request) -> bool:  # type: ignore[no-untyped-def]
        return bool(request.user and request.user.is_superuser)


@admin.register(Entity)
class EntityAdmin(SuperuserOnlyAdmin):
    list_display = ["name", "code", "is_legal_employer", "paye_state", "is_active"]
    list_filter = ["is_legal_employer", "is_active"]
    search_fields = ["name", "code"]
    readonly_fields = ["code"]


@admin.register(Department)
class DepartmentAdmin(SuperuserOnlyAdmin):
    list_display = ["name", "is_active"]
    search_fields = ["name"]


@admin.register(Location)
class LocationAdmin(SuperuserOnlyAdmin):
    list_display = ["name", "state", "is_active"]
    list_filter = ["state", "is_active"]
    search_fields = ["name"]
