"""The payroll provider interface.

Everything above this port — salary structures, deductions, benefits, run
approval, payslips, the audit export — is provider-agnostic and gets built
either way. Nothing outside ``apps/pay/providers/`` imports a provider
directly; they are resolved through ``get_payroll_provider()`` from settings.

See ADR-0003.
"""

from __future__ import annotations

import dataclasses
from abc import ABC, abstractmethod
from decimal import Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from peopleos.apps.pay.models import PayrollRun


@dataclasses.dataclass
class PayslipData:
    """What the provider hands back for one person after calculation."""

    person_id: str
    employment_id: str
    annual_gross: Decimal
    monthly_gross: Decimal
    earnings: list[LineData]
    deductions: list[LineData]
    benefits: list[LineData]
    total_earnings: Decimal
    total_deductions: Decimal
    total_benefits: Decimal
    net_pay: Decimal


@dataclasses.dataclass
class LineData:
    """One line on a payslip, as data."""

    name: str
    code: str
    amount: Decimal
    display_order: int = 0


class PayrollProvider(ABC):
    """The interface every provider must satisfy."""

    @abstractmethod
    def calculate(self, payroll_run: "PayrollRun") -> list[PayslipData]:
        """Calculate payslips for all eligible employees in the run.

        Returns a list of PayslipData, one per person. The caller writes them
        to Payslip and PayslipLine rows — the provider never touches the ORM.
        """

    @abstractmethod
    def export_schedule(self, payroll_run: "PayrollRun") -> bytes:
        """Export the payment schedule as a file (CSV or Excel).

        The file is what somebody hands to the bank or to a payroll house.
        """

    @abstractmethod
    def export_statutory_returns(self, payroll_run: "PayrollRun") -> bytes:
        """Export statutory returns (pension, PAYE, NHF) for filing."""
