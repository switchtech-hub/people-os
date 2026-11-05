"""Pay admin — configuration that HR needs to edit without a deployment."""

from django.contrib import admin

from peopleos.apps.core.admin import SuperuserOnlyAdmin
from peopleos.apps.pay.models import BenefitType, DeductionType, SalaryStructure, SalaryStructureLine


class SalaryStructureLineInline(admin.TabularInline):
    model = SalaryStructureLine
    extra = 1
    fields = ["name", "code", "percentage_of_gross", "is_taxable", "is_pensionable", "display_order"]


@admin.register(SalaryStructure)
class SalaryStructureAdmin(SuperuserOnlyAdmin):
    list_display = ["name", "entity", "is_active"]
    list_filter = ["is_active", "entity"]
    search_fields = ["name"]
    inlines = [SalaryStructureLineInline]


@admin.register(DeductionType)
class DeductionTypeAdmin(SuperuserOnlyAdmin):
    list_display = ["name", "code", "is_statutory", "calculation_basis", "default_rate", "is_active"]
    list_filter = ["is_statutory", "is_active", "calculation_basis"]
    search_fields = ["name", "code"]


@admin.register(BenefitType)
class BenefitTypeAdmin(SuperuserOnlyAdmin):
    list_display = ["name", "code", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["name", "code"]
