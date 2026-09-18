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

from peopleos.apps.leave.choices import DAYS_DECIMAL_PLACES, DAYS_MAX_DIGITS, STATUTORY_ANNUAL_LEAVE_DAYS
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
