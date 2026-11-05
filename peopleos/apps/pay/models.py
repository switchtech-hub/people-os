"""Salary structures, deductions, benefits, payroll runs and payslips.

Everything above the provider port is provider-agnostic. The models record
what somebody is paid, what is taken off, and what the run produced. How
statutory amounts are computed — or whether they are computed here at all —
is the provider's business. See ADR-0003.

No tax rate is hard-coded here. Rates are effective-dated configuration
inside a provider, because they change: the bands changed on 1 January 2026
and the Consolidated Relief Allowance was abolished.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.apps.pay.choices import (
    ALLOWED_RUN_TRANSITIONS,
    CalculationBasis,
    PayrollRunStatus,
    PayslipLineType,
)
from peopleos.lib.models import ProjectBaseModel
from peopleos.lib.models.effective import EffectiveDatedModel


# ---------------------------------------------------------------------------
# Configuration models — what HR sets up, not what a run produces
# ---------------------------------------------------------------------------


class SalaryStructureQuerySet(models.QuerySet):
    def active(self) -> "SalaryStructureQuerySet":
        return self.filter(is_active=True)


class SalaryStructure(ProjectBaseModel):
    """How gross pay is broken into components.

    A structure is a named template: "Standard full-time" might split gross
    into 40% basic, 20% housing, 15% transport, and 25% other allowances.
    Multiple employments can share a structure, and changing the structure
    changes every future payslip that uses it — which is intentional, because
    a restructure is a policy decision that applies to everyone on that grade.
    """

    name = models.CharField(
        max_length=120,
        unique=True,
        verbose_name=_("name"),
    )
    description = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("description"),
    )
    entity = models.ForeignKey(
        "core.Entity",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="salary_structures",
        verbose_name=_("entity"),
        help_text=_("Leave empty for a group-wide structure."),
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("in use"),
        help_text=_("Retire rather than delete."),
    )

    objects = SalaryStructureQuerySet.as_manager()

    class Meta:
        verbose_name = _("salary structure")
        verbose_name_plural = _("salary structures")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def can_be_deleted(self) -> bool:
        return False

    def total_percentage(self) -> Decimal:
        return self.lines.aggregate(
            total=models.Sum("percentage_of_gross"),
        )["total"] or Decimal("0.00")


class SalaryStructureLine(ProjectBaseModel):
    """One component of a salary structure.

    Each line says what percentage of the annual gross this component represents.
    The percentages must sum to 100 — enforced at the service layer because a
    database constraint on a sum across rows needs a trigger, and the guardrails
    say no raw SQL.
    """

    salary_structure = models.ForeignKey(
        SalaryStructure,
        on_delete=models.CASCADE,
        related_name="lines",
        verbose_name=_("salary structure"),
    )
    name = models.CharField(
        max_length=80,
        verbose_name=_("component name"),
        help_text=_("E.g. Basic Pay, Housing Allowance, Transport Allowance."),
    )
    code = models.CharField(
        max_length=20,
        verbose_name=_("code"),
        help_text=_("Short code for payslips and exports: BASIC, HOUSING, TRANSPORT."),
    )
    percentage_of_gross = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("100.00"))],
        verbose_name=_("percentage of gross"),
    )
    is_taxable = models.BooleanField(
        default=True,
        verbose_name=_("taxable"),
    )
    is_pensionable = models.BooleanField(
        default=False,
        verbose_name=_("pensionable"),
        help_text=_("Included in the pensionable-pay base for pension and NHF."),
    )
    display_order = models.PositiveSmallIntegerField(
        default=0,
        verbose_name=_("display order"),
    )

    class Meta:
        verbose_name = _("salary structure line")
        verbose_name_plural = _("salary structure lines")
        ordering = ["display_order", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["salary_structure", "code"],
                name="one_code_per_structure",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.percentage_of_gross}%)"

    def can_be_deleted(self) -> bool:
        return False


class DeductionType(ProjectBaseModel):
    """A kind of deduction, as configuration.

    Statutory deductions (pension, NHF) have rates set by law. Voluntary
    deductions (cooperative savings, loan repayments) are per-person amounts.
    PAYE is marked EXTERNAL because under the ScheduleExportProvider it is
    computed by a third party — see ADR-0003.
    """

    name = models.CharField(
        max_length=80,
        unique=True,
        verbose_name=_("name"),
    )
    code = models.CharField(
        max_length=20,
        unique=True,
        verbose_name=_("code"),
        help_text=_("PAYE, PENSION_EE, PENSION_ER, NHF, NSITF, etc."),
    )
    is_statutory = models.BooleanField(
        default=False,
        verbose_name=_("statutory"),
        help_text=_("Required by law. Cannot be opted out of."),
    )
    calculation_basis = models.CharField(
        max_length=20,
        choices=CalculationBasis.choices,
        verbose_name=_("how it is calculated"),
    )
    default_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name=_("default rate (%)"),
        help_text=_("For percentage-based deductions. Leave empty for fixed or external."),
    )
    is_employer_contribution = models.BooleanField(
        default=False,
        verbose_name=_("employer contribution"),
        help_text=_("Paid by the employer, not deducted from the employee's pay."),
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("in use"),
    )

    class Meta:
        verbose_name = _("deduction type")
        verbose_name_plural = _("deduction types")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def can_be_deleted(self) -> bool:
        return False


class BenefitType(ProjectBaseModel):
    """A kind of benefit, as configuration.

    Health insurance, life insurance, and any other employer-provided benefit
    that appears on a payslip as something the employer pays for the employee.
    """

    name = models.CharField(
        max_length=80,
        unique=True,
        verbose_name=_("name"),
    )
    code = models.CharField(
        max_length=20,
        unique=True,
        verbose_name=_("code"),
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("in use"),
    )

    class Meta:
        verbose_name = _("benefit type")
        verbose_name_plural = _("benefit types")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def can_be_deleted(self) -> bool:
        return False


# ---------------------------------------------------------------------------
# Per-employment models — what applies to a specific person
# ---------------------------------------------------------------------------


class Deduction(EffectiveDatedModel):
    """A deduction applied to an employment over a date range.

    Statutory deductions are created automatically when an employment starts.
    Voluntary ones are added by HR or Finance. The rate may override the
    type's default for cases like a different pension contribution tier.
    """

    employment = models.ForeignKey(
        "people.Employment",
        on_delete=models.PROTECT,
        related_name="deductions",
        verbose_name=_("employment"),
    )
    deduction_type = models.ForeignKey(
        DeductionType,
        on_delete=models.PROTECT,
        related_name="instances",
        verbose_name=_("deduction type"),
    )
    rate_override = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name=_("rate override (%)"),
        help_text=_("Overrides the type's default rate for this person."),
    )
    fixed_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name=_("fixed amount"),
        help_text=_("Monthly amount, for fixed deductions."),
    )

    class Meta(EffectiveDatedModel.Meta):
        verbose_name = _("deduction")
        verbose_name_plural = _("deductions")

    def __str__(self) -> str:
        return f"{self.deduction_type.code} from {self.effective_from}"

    @property
    def effective_rate(self) -> Decimal | None:
        if self.rate_override is not None:
            return self.rate_override
        return self.deduction_type.default_rate


class Benefit(EffectiveDatedModel):
    """A benefit provided to an employee over a date range.

    The monthly amount is what the employer pays; it appears on the payslip
    as a line the employee does not pay but should see.
    """

    employment = models.ForeignKey(
        "people.Employment",
        on_delete=models.PROTECT,
        related_name="benefits",
        verbose_name=_("employment"),
    )
    benefit_type = models.ForeignKey(
        BenefitType,
        on_delete=models.PROTECT,
        related_name="instances",
        verbose_name=_("benefit type"),
    )
    monthly_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name=_("monthly amount"),
        help_text=_("What the employer pays per month."),
    )
    provider_name = models.CharField(
        max_length=120,
        blank=True,
        verbose_name=_("provider"),
        help_text=_("E.g. the HMO name."),
    )

    class Meta(EffectiveDatedModel.Meta):
        verbose_name = _("benefit")
        verbose_name_plural = _("benefits")

    def __str__(self) -> str:
        return f"{self.benefit_type.code} from {self.effective_from}"


# ---------------------------------------------------------------------------
# Payroll run and payslips — what a run produces
# ---------------------------------------------------------------------------


class PayrollRunQuerySet(models.QuerySet):
    def for_entity(self, entity) -> "PayrollRunQuerySet":
        return self.filter(entity=entity)


class PayrollRun(ProjectBaseModel):
    """One month's payroll for one entity.

    Three entities file separately, so every run belongs to exactly one. A
    run that reports at group level will say "done" when one entity has run
    and two have not — and that is a compliance problem, not a UI one.
    """

    entity = models.ForeignKey(
        "core.Entity",
        on_delete=models.PROTECT,
        related_name="payroll_runs",
        verbose_name=_("entity"),
        limit_choices_to={"is_legal_employer": True},
    )
    period_year = models.PositiveSmallIntegerField(
        verbose_name=_("year"),
    )
    period_month = models.PositiveSmallIntegerField(
        verbose_name=_("month"),
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    status = models.CharField(
        max_length=12,
        choices=PayrollRunStatus.choices,
        default=PayrollRunStatus.DRAFT,
        verbose_name=_("status"),
    )
    notes = models.TextField(
        blank=True,
        verbose_name=_("notes"),
    )

    calculated_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("calculated"),
    )
    calculated_by = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payroll_runs_calculated",
        verbose_name=_("calculated by"),
    )
    reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("reviewed"),
    )
    reviewed_by = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payroll_runs_reviewed",
        verbose_name=_("reviewed by"),
    )
    approved_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("approved"),
    )
    approved_by = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payroll_runs_approved",
        verbose_name=_("approved by"),
    )
    disbursed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("disbursed"),
    )
    disbursed_by = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payroll_runs_disbursed",
        verbose_name=_("disbursed by"),
    )

    total_gross = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name=_("total gross"),
    )
    total_deductions = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name=_("total deductions"),
    )
    total_net = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name=_("total net"),
    )
    headcount = models.PositiveSmallIntegerField(
        default=0,
        verbose_name=_("headcount"),
    )

    objects = PayrollRunQuerySet.as_manager()

    class Meta:
        verbose_name = _("payroll run")
        verbose_name_plural = _("payroll runs")
        ordering = ["-period_year", "-period_month"]
        constraints = [
            models.UniqueConstraint(
                fields=["entity", "period_year", "period_month"],
                name="one_run_per_entity_per_month",
            ),
            models.CheckConstraint(
                condition=models.Q(period_month__gte=1, period_month__lte=12),
                name="payroll_month_between_1_and_12",
            ),
        ]
        indexes = [
            models.Index(fields=["entity", "-period_year", "-period_month"], name="payrollrun_entity_period_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.entity.code} {self.period_year}-{self.period_month:02d}"

    def can_be_deleted(self) -> bool:
        return False

    def may_become(self, status: str) -> bool:
        return status in ALLOWED_RUN_TRANSITIONS.get(self.status, ())

    @property
    def period_label(self) -> str:
        import calendar

        return f"{calendar.month_name[self.period_month]} {self.period_year}"


class Payslip(ProjectBaseModel):
    """One person's pay for one run.

    Point-in-time: the gross, deductions and net are captured when the run is
    calculated, not recomputed later. A payslip is a record of what was paid,
    not a live view of what would be paid if you ran it again.
    """

    payroll_run = models.ForeignKey(
        PayrollRun,
        on_delete=models.PROTECT,
        related_name="payslips",
        verbose_name=_("payroll run"),
    )
    person = models.ForeignKey(
        "people.Person",
        on_delete=models.PROTECT,
        related_name="payslips",
        verbose_name=_("person"),
    )
    employment = models.ForeignKey(
        "people.Employment",
        on_delete=models.PROTECT,
        related_name="payslips",
        verbose_name=_("employment"),
    )
    salary_structure = models.ForeignKey(
        SalaryStructure,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payslips",
        verbose_name=_("salary structure used"),
    )
    annual_gross = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name=_("annual gross at run time"),
    )
    monthly_gross = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name=_("monthly gross"),
    )
    total_earnings = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name=_("total earnings"),
    )
    total_deductions = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name=_("total deductions"),
    )
    total_benefits = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name=_("total benefits"),
    )
    net_pay = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name=_("net pay"),
    )

    immutable_fields = ("payroll_run", "person", "employment")

    class Meta:
        verbose_name = _("payslip")
        verbose_name_plural = _("payslips")
        ordering = ["-payroll_run__period_year", "-payroll_run__period_month"]
        constraints = [
            models.UniqueConstraint(
                fields=["payroll_run", "person"],
                name="one_payslip_per_person_per_run",
            ),
        ]

    def __str__(self) -> str:
        return f"Payslip {self.payroll_run.period_year}-{self.payroll_run.period_month:02d}"

    def can_be_deleted(self) -> bool:
        return False


class PayslipLine(ProjectBaseModel):
    """One line item on a payslip.

    Captures the component name and amount at point-in-time. The payslip is a
    photograph of what was calculated, not a pointer to configuration that
    might change.
    """

    payslip = models.ForeignKey(
        Payslip,
        on_delete=models.CASCADE,
        related_name="lines",
        verbose_name=_("payslip"),
    )
    line_type = models.CharField(
        max_length=12,
        choices=PayslipLineType.choices,
        verbose_name=_("type"),
    )
    name = models.CharField(
        max_length=80,
        verbose_name=_("name"),
    )
    code = models.CharField(
        max_length=20,
        verbose_name=_("code"),
    )
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name=_("amount"),
    )
    display_order = models.PositiveSmallIntegerField(
        default=0,
        verbose_name=_("display order"),
    )

    class Meta:
        verbose_name = _("payslip line")
        verbose_name_plural = _("payslip lines")
        ordering = ["line_type", "display_order"]

    def __str__(self) -> str:
        return f"{self.name}: {self.amount}"

    def can_be_deleted(self) -> bool:
        return False


class AuditExport(ProjectBaseModel):
    """A record that somebody exported payroll data.

    The export itself is a file generated on demand. This model records who
    generated it and when, so "who had access to the full payroll" is
    answerable.
    """

    payroll_run = models.ForeignKey(
        PayrollRun,
        on_delete=models.PROTECT,
        related_name="audit_exports",
        verbose_name=_("payroll run"),
    )
    exported_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="payroll_exports",
        verbose_name=_("exported by"),
    )
    export_type = models.CharField(
        max_length=20,
        verbose_name=_("export type"),
        help_text=_("EXCEL, PDF, or SCHEDULE."),
    )
    notes = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("notes"),
    )

    immutable_fields = ("payroll_run", "exported_by", "export_type")

    class Meta:
        verbose_name = _("audit export")
        verbose_name_plural = _("audit exports")
        ordering = ["-created_date"]

    def __str__(self) -> str:
        return f"{self.export_type} export of {self.payroll_run}"

    def can_be_deleted(self) -> bool:
        return False
