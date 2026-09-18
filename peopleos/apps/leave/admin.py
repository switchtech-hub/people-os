"""Leave-type admin.

Configuration that HR owns has to be editable by somebody without a deployment,
and until the module has its own screens the admin is that somebody. It follows
the reference-data pattern in ``core``: superuser only, because the admin
bypasses every view mixin this codebase relies on.
"""

from django.contrib import admin

from peopleos.apps.core.admin import SuperuserOnlyAdmin
from peopleos.apps.leave.models import LeaveType


@admin.register(LeaveType)
class LeaveTypeAdmin(SuperuserOnlyAdmin):
    list_display = ["name", "entitlement_days", "is_paid", "accrues", "is_annual_entitlement", "is_active"]
    list_filter = ["is_active", "is_paid", "accrues", "is_annual_entitlement"]
    search_fields = ["name"]
