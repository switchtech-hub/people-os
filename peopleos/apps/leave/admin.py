"""Leave-type admin.

Configuration that HR owns has to be editable by somebody without a deployment,
and until the module has its own screens the admin is that somebody. It follows
the reference-data pattern in ``core``: superuser only, because the admin
bypasses every view mixin this codebase relies on.
"""

from django.contrib import admin

from peopleos.apps.core.admin import SuperuserOnlyAdmin
from peopleos.apps.leave.models import LeaveType, PublicHoliday


@admin.register(LeaveType)
class LeaveTypeAdmin(SuperuserOnlyAdmin):
    list_display = ["name", "entitlement_days", "is_paid", "accrues", "is_annual_entitlement", "is_active"]
    list_filter = ["is_active", "is_paid", "accrues", "is_annual_entitlement"]
    search_fields = ["name"]


@admin.register(PublicHoliday)
class PublicHolidayAdmin(SuperuserOnlyAdmin):
    """Where the moon-dependent dates get corrected.

    Nigerian public holidays are gazetted days ahead, so this page is not a
    convenience - it is the only thing that keeps the calendar true between now
    and the announcement.
    """

    list_display = ["date", "name", "is_confirmed", "note"]
    list_filter = ["is_confirmed", "entities"]
    search_fields = ["name"]
    date_hierarchy = "date"
    filter_horizontal = ["entities"]
