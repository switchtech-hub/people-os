"""Constants the pay module is built on.

Money is DecimalField(max_digits=14, decimal_places=2) throughout, and the
currency is NGN. There is no multi-currency requirement - see
docs/01-ARCHITECTURE.md section 9.
"""

from django.db import models
from django.utils.translation import gettext_lazy as _


class ComponentType(models.TextChoices):
    """Whether a salary-structure line is an earning or an information-only item.

    Every line in a salary structure is an earning - it is part of the gross.
    The split exists so that payslip lines can also hold deductions and benefits
    alongside earnings, giving one flat list that reads top to bottom.
    """

    EARNING = "EARNING", _("earning")
    DEDUCTION = "DEDUCTION", _("deduction")
    BENEFIT = "BENEFIT", _("benefit")


class CalculationBasis(models.TextChoices):
    """How a deduction is worked out.

    PERCENTAGE_OF_BASIC — most statutory deductions (pension, NHF) are a
    percentage of a defined pensionable base, which in Nigeria is
    basic + housing + transport.

    FIXED_AMOUNT — a flat naira amount per month.

    EXTERNAL — computed outside the system (PAYE under the ScheduleExportProvider,
    or anything a third-party payroll house handles). Recorded but not calculated.
    """

    PERCENTAGE_OF_BASIC = "PCT_BASIC", _("percentage of pensionable pay")
    FIXED_AMOUNT = "FIXED", _("fixed amount per month")
    EXTERNAL = "EXTERNAL", _("calculated externally")


class PayrollRunStatus(models.TextChoices):
    """Where a payroll run has got to.

    Explicit state machine. Two booleans cannot tell "approved but not yet
    paid" from "paid without approval", and somebody will ask which one
    happened.
    """

    DRAFT = "DRAFT", _("draft")
    CALCULATED = "CALCULATED", _("calculated")
    REVIEWED = "REVIEWED", _("reviewed")
    APPROVED = "APPROVED", _("approved")
    DISBURSED = "DISBURSED", _("disbursed")


ALLOWED_RUN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    PayrollRunStatus.DRAFT: (PayrollRunStatus.CALCULATED,),
    PayrollRunStatus.CALCULATED: (PayrollRunStatus.REVIEWED, PayrollRunStatus.DRAFT),
    PayrollRunStatus.REVIEWED: (PayrollRunStatus.APPROVED, PayrollRunStatus.CALCULATED),
    PayrollRunStatus.APPROVED: (PayrollRunStatus.DISBURSED,),
    PayrollRunStatus.DISBURSED: (),
}


class PayslipLineType(models.TextChoices):
    EARNING = "EARNING", _("earning")
    DEDUCTION = "DEDUCTION", _("deduction")
    BENEFIT = "BENEFIT", _("benefit")
