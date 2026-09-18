"""Leave types.

The list of leave types is the part of this stage most likely to be wrong on the
first attempt and most likely to change after the first year. It is configuration
for that reason: adding one is a row, not a branch in the code, which is what
allows it to be corrected in a review rather than in a release.

Nothing here decides anybody's balance. Entitlement and accrual are Step 4.3,
and the paid/unpaid flag is recorded now and acted on in Stage 9.
"""

from decimal import Decimal

from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.apps.leave.choices import (
    DAYS_DECIMAL_PLACES,
    DAYS_MAX_DIGITS,
    STATUTORY_ANNUAL_LEAVE_DAYS,
    AccrualMethod,
    LedgerEntryKind,
    ProrationRounding,
)
from peopleos.apps.people.choices import ContractType
from peopleos.lib.models import ProjectBaseModel


class LeaveTypeQuerySet(models.QuerySet):
    def active(self) -> "LeaveTypeQuerySet":
        return self.filter(is_active=True)

    def for_contract_type(self, contract_type: str) -> "LeaveTypeQuerySet":
        """What somebody on this kind of contract may take.

        An empty ``applies_to`` means everybody, which is the common case and
        saves whoever configures this from listing all six every time.
        """
        return self.active().filter(models.Q(applies_to__len=0) | models.Q(applies_to__contains=[contract_type]))


class LeaveType(ProjectBaseModel):
    """One kind of leave, as configuration."""

    name = models.CharField(max_length=80, unique=True, verbose_name=_("name"))
    description = models.CharField(max_length=255, blank=True, verbose_name=_("description"))

    is_paid = models.BooleanField(
        default=True,
        verbose_name=_("paid"),
        help_text=_("Recorded now. Nothing acts on it until payroll, in Stage 9."),
    )
    accrues = models.BooleanField(
        default=True,
        verbose_name=_("accrues"),
        help_text=_("Whether days build up over the year. Compassionate leave usually does not."),
    )
    is_annual_entitlement = models.BooleanField(
        default=False,
        verbose_name=_("counts as the statutory annual leave"),
        help_text=_(
            "The paid annual leave the Labour Act requires. A type marked this way "
            "cannot be configured below the statutory floor."
        ),
    )
    entitlement_days = models.DecimalField(
        max_digits=DAYS_MAX_DIGITS,
        decimal_places=DAYS_DECIMAL_PLACES,
        default=Decimal("0.0"),
        validators=[MinValueValidator(Decimal("0.0"))],
        verbose_name=_("entitlement (working days a year)"),
    )
    accrual_method = models.CharField(
        max_length=20,
        choices=AccrualMethod.choices,
        blank=True,
        verbose_name=_("how it accrues"),
        help_text=_("Required when the type accrues. There is no default: it is a policy choice."),
    )
    proration_rounding = models.CharField(
        max_length=10,
        choices=ProrationRounding.choices,
        blank=True,
        verbose_name=_("rounding for part years"),
        help_text=_("What to do with the fraction when somebody joins mid-year. No default."),
    )
    applies_to = ArrayField(
        models.CharField(max_length=20, choices=ContractType.choices),
        default=list,
        blank=True,
        verbose_name=_("applies to contract types"),
        help_text=_("Leave empty to apply to everybody."),
    )

    requires_certificate = models.BooleanField(
        default=False,
        verbose_name=_("needs a certificate"),
    )
    certificate_required_after_days = models.DecimalField(
        max_digits=DAYS_MAX_DIGITS,
        decimal_places=DAYS_DECIMAL_PLACES,
        null=True,
        blank=True,
        verbose_name=_("certificate needed after"),
        help_text=_("Days before a certificate is required. Leave empty to require one always."),
    )
    allowed_before_probation_ends = models.BooleanField(
        default=False,
        verbose_name=_("may be taken before probation ends"),
    )
    allows_half_days = models.BooleanField(
        default=True,
        verbose_name=_("may be taken in half-days"),
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name=_("in use"),
        help_text=_("Retire a type rather than removing it. Leave already taken keeps its type."),
    )

    objects = LeaveTypeQuerySet.as_manager()

    class Meta:
        verbose_name = _("leave type")
        verbose_name_plural = _("leave types")
        ordering = ["name"]
        constraints = [
            # The floor, at the database rather than only in code. A type that
            # claims to be the statutory annual leave and grants less than the
            # law requires is not a configuration mistake somebody can be
            # trusted to notice - the person it shortchanges will notice, a year
            # later, and by then they have already not taken the days.
            models.CheckConstraint(
                condition=models.Q(is_annual_entitlement=False)
                | models.Q(entitlement_days__gte=STATUTORY_ANNUAL_LEAVE_DAYS),
                name="annual_leave_not_below_the_statutory_floor",
            ),
            models.CheckConstraint(
                condition=models.Q(entitlement_days__gte=Decimal("0.0")),
                name="leave_entitlement_not_negative",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def can_be_deleted(self) -> bool:
        """Leave already taken points at its type, and the type is part of what
        the record means. Retire it instead."""
        return False

    def clean(self) -> None:
        super().clean()
        if self.is_annual_entitlement and self.entitlement_days < STATUTORY_ANNUAL_LEAVE_DAYS:
            raise ValidationError(
                {
                    "entitlement_days": _(
                        "The Labour Act requires at least %(floor)s working days of paid annual "
                        "leave after twelve months' service. This type is marked as the statutory "
                        "annual leave, so it cannot grant less."
                    )
                    % {"floor": STATUTORY_ANNUAL_LEAVE_DAYS.normalize()}
                }
            )
        if self.accrues and not self.accrual_method:
            raise ValidationError(
                {
                    "accrual_method": _(
                        "A type that accrues has to say how. Both a twelfth a month and the "
                        "whole year in January are common here, and guessing would be "
                        "choosing somebody's policy for them."
                    )
                }
            )
        if self.accrues and not self.proration_rounding:
            raise ValidationError(
                {
                    "proration_rounding": _(
                        "Say what happens to the fraction when somebody joins mid-year. Nine "
                        "and a bit days becomes nine, nine and a half or ten, and the "
                        "difference is a day of somebody's holiday."
                    )
                }
            )
        if self.certificate_required_after_days is not None and not self.requires_certificate:
            raise ValidationError(
                {
                    "certificate_required_after_days": _(
                        "This type does not require a certificate, so a threshold has no effect. "
                        "Tick 'needs a certificate' or clear this."
                    )
                }
            )

    def applies_to_everybody(self) -> bool:
        return not self.applies_to

    def certificate_needed_for(self, days: Decimal) -> bool:
        """Whether a request of this length needs one.

        An empty threshold means always, which is what "needs a certificate"
        with no qualification ought to mean.
        """
        if not self.requires_certificate:
            return False
        if self.certificate_required_after_days is None:
            return True
        return Decimal(days) > self.certificate_required_after_days


class PublicHolidayQuerySet(models.QuerySet):
    def in_year(self, year: int) -> "PublicHolidayQuerySet":
        return self.filter(date__year=year).order_by("date")

    def applying_to(self, entity=None) -> "PublicHolidayQuerySet":
        """National holidays, plus any declared for this entity.

        A holiday with no entities listed applies everywhere, which is the
        common case and saves whoever enters Independence Day from listing all
        three companies. Asking without naming an entity can only answer
        nationally, and must not quietly pick up somebody else's local holiday.
        """
        national = models.Q(entities__isnull=True)
        if entity is None:
            return self.filter(national).distinct()
        return self.filter(national | models.Q(entities=entity)).distinct()


class PublicHoliday(ProjectBaseModel):
    """A day nobody is expected at work.

    Editable data, not a list in the code. Nigerian public holidays are gazetted
    at short notice - sometimes days ahead - and the Eid dates move with the
    moon. A calendar compiled into the application is wrong by design, and one
    loaded at deploy is wrong by the second week of Ramadan.

    ``is_confirmed`` is the part that is not obvious. A date we have estimated
    and a date the Federal Government has gazetted are different things, and a
    calendar that cannot tell them apart will quietly treat a guess as a fact -
    which is the same failure as hard-coding it, arriving by a longer route.
    """

    date = models.DateField(verbose_name=_("date"))
    name = models.CharField(max_length=120, verbose_name=_("name"))
    entities = models.ManyToManyField(
        "core.Entity",
        blank=True,
        related_name="public_holidays",
        verbose_name=_("applies to"),
        help_text=_("Leave empty for a national holiday."),
    )
    is_confirmed = models.BooleanField(
        default=True,
        verbose_name=_("gazetted"),
        help_text=_(
            "Untick for a date we expect but that has not been declared. The Eid "
            "and Maulud dates move with the moon and are announced only days ahead."
        ),
    )
    note = models.CharField(max_length=255, blank=True, verbose_name=_("note"))

    objects = PublicHolidayQuerySet.as_manager()

    class Meta:
        verbose_name = _("public holiday")
        verbose_name_plural = _("public holidays")
        ordering = ["date"]
        constraints = [
            models.UniqueConstraint(fields=["date", "name"], name="one_holiday_per_name_per_day"),
        ]
        indexes = [models.Index(fields=["date"], name="publicholiday_date_idx")]

    def __str__(self) -> str:
        return f"{self.name}, {self.date:%d %b %Y}"

    def can_be_deleted(self) -> bool:
        """A holiday that was in force when leave was approved is part of why
        that leave cost what it did. Correct it with a note, do not remove it."""
        return False


class LeaveLedgerEntryQuerySet(models.QuerySet):
    def up_to(self, on) -> "LeaveLedgerEntryQuerySet":
        return self.filter(effective_date__lte=on)

    def total_days(self):
        """The balance. Always a sum, never a stored number."""
        return self.aggregate(total=models.Sum("days"))["total"] or Decimal("0.0")


class LeaveLedgerEntry(ProjectBaseModel):
    """One movement of days, and the reason for it.

    A ledger rather than a balance. A stored number drifts, and the drift is
    invisible until somebody disputes it and nobody can reconstruct how it got
    there. This answers "why do I have 14.5 days" with a list.

    It is also the only version that survives a correction. The entry that took
    two days off in error stays where it is and another entry puts them back,
    so the history says what happened rather than what somebody wishes had.
    That is the same reason salary is superseded rather than overwritten.

    **Append-only.** ``days`` and ``effective_date`` are immutable once written,
    and nothing deletes a row. Correct it with another entry.
    """

    person = models.ForeignKey(
        "people.Person",
        on_delete=models.PROTECT,
        related_name="leave_ledger",
        verbose_name=_("person"),
    )
    leave_type = models.ForeignKey(
        LeaveType,
        on_delete=models.PROTECT,
        related_name="ledger_entries",
        verbose_name=_("leave type"),
    )
    days = models.DecimalField(
        max_digits=DAYS_MAX_DIGITS,
        decimal_places=DAYS_DECIMAL_PLACES,
        verbose_name=_("working days"),
        help_text=_("Signed. Positive adds to the balance; negative takes from it."),
    )
    kind = models.CharField(max_length=20, choices=LedgerEntryKind.choices, verbose_name=_("kind"))
    effective_date = models.DateField(
        verbose_name=_("takes effect"),
        help_text=_("A balance is asked for on a date, so every entry carries one."),
    )
    period = models.DateField(
        null=True,
        blank=True,
        verbose_name=_("period"),
        help_text=_(
            "The month an accrual is for, as its first day. What makes running the "
            "accrual twice harmless: the database will not hold a second entry for "
            "the same person, type and month."
        ),
    )
    reason = models.CharField(max_length=255, blank=True, verbose_name=_("reason"))

    immutable_fields = ("person", "leave_type", "days", "effective_date", "kind", "period")

    objects = LeaveLedgerEntryQuerySet.as_manager()

    class Meta:
        verbose_name = _("leave ledger entry")
        verbose_name_plural = _("leave ledger")
        ordering = ["effective_date", "created_date"]
        constraints = [
            # What makes the accrual command safe to run every hour. Not a
            # convention in the code that a later change can route around: the
            # database will not hold two accruals for one person, one type and
            # one month. A double-posted accrual is a balance nobody trusts
            # again, and nobody can tell afterwards which half was real.
            models.UniqueConstraint(
                fields=["person", "leave_type", "kind", "period"],
                condition=models.Q(period__isnull=False),
                name="one_entry_per_period_per_kind",
            ),
        ]
        indexes = [
            models.Index(fields=["person", "leave_type", "effective_date"], name="ledger_balance_idx"),
        ]

    def __str__(self) -> str:
        """No name: this reaches logs and the admin, and a leave type plus a
        person says more about somebody than a log line should."""
        return f"{self.get_kind_display()} {self.days:+} on {self.effective_date}"

    def can_be_deleted(self) -> bool:
        """Deleting an entry rewrites a balance and leaves nothing to say it
        happened. Correct it with another entry."""
        return False
