"""Pay admin — configuration and per-employee pay data."""

from django.contrib import admin

from peopleos.apps.core.admin import SuperuserOnlyAdmin
from peopleos.apps.pay.models import (
    Benefit,
    BenefitType,
    Deduction,
    DeductionType,
    SalaryStructure,
    SalaryStructureLine,
)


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


@admin.register(Deduction)
class DeductionAdmin(SuperuserOnlyAdmin):
    list_display = ["employment", "deduction_type", "effective_from", "effective_to"]
    list_filter = ["deduction_type", "effective_from"]
    search_fields = ["employment__person__legal_name", "deduction_type__name"]
    raw_id_fields = ["employment"]


@admin.register(Benefit)
class BenefitAdmin(SuperuserOnlyAdmin):
    list_display = ["employment", "benefit_type", "monthly_amount", "effective_from", "effective_to"]
    list_filter = ["benefit_type", "effective_from"]
    search_fields = ["employment__person__legal_name", "benefit_type__name"]
    raw_id_fields = ["employment"]
