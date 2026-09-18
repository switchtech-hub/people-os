"""Constants the leave module is built on.

The statutory floor is here rather than in a model so that it is one line to
find when somebody asks where the number comes from, and one line to change if
the law does.
"""

from decimal import Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _

#: Paid annual leave the Labour Act requires, in working days, after twelve
#: months' continuous service.
#:
#: This is a floor and not the policy. The Group grants more, and what it grants
#: is Phibi's to state - see the Stage 4 preamble in docs/02-ROADMAP.md. What
#: this constant is for is refusing a configuration that goes *under* the law,
#: which is a mistake nobody would make deliberately and which nothing else would
#: catch.
STATUTORY_ANNUAL_LEAVE_DAYS = Decimal("6.0")

#: Leave is counted in working days to one decimal place. Not an integer,
#: because a half-day is a real unit and somebody taking a morning for a clinic
#: appointment should not spend a whole day; not a float, because money-shaped
#: quantities that people argue about should not be stored in binary fractions.
DAYS_DECIMAL_PLACES = 1
DAYS_MAX_DIGITS = 5


class AccrualMethod(models.TextChoices):
    """How a year's entitlement arrives.

    Deliberately has no default. Whoever configures a leave type has to choose,
    because both are common in Nigeria and picking one here would be picking
    somebody's policy for them - it would look right in the admin and nobody
    would ever question it.
    """

    MONTHLY = "MONTHLY", _("a twelfth each month")
    ANNUAL_UPFRONT = "ANNUAL_UPFRONT", _("the whole year at once, in January")


class ProrationRounding(models.TextChoices):
    """What to do with the fraction when somebody joins part-way through a year.

    Also has no default, and for the same reason. Nine and a bit days becomes
    nine, nine and a half, or ten depending on a policy nobody has written down,
    and the difference is a day of somebody's holiday.
    """

    DOWN = "DOWN", _("down, to the half day")
    NEAREST = "NEAREST", _("to the nearest half day")
    UP = "UP", _("up, to the half day")


class LedgerEntryKind(models.TextChoices):
    """Why days moved.

    Taking and returning leave arrive with the request workflow in Step 4.4;
    carry-over and its expiry in Step 4.6. What is here is what Step 4.3 can
    cause on its own.
    """

    OPENING = "OPENING", _("opening balance")
    ACCRUAL = "ACCRUAL", _("accrued")
    TAKEN = "TAKEN", _("taken")
    RETURNED = "RETURNED", _("returned")
    CARRY_OVER = "CARRY_OVER", _("carried over")
    LAPSED = "LAPSED", _("lapsed")
    CORRECTION = "CORRECTION", _("correction")


#: Days are held to the half. Not to the tenth, whatever the column allows - a
#: quarter of a day is not a thing anybody takes, and allowing one would produce
#: balances nobody can reconcile against a timesheet.
HALF = Decimal("0.5")


class LeaveRequestStatus(models.TextChoices):
    """Where a request has got to.

    Explicit rather than a pair of booleans. "Approved but cancelled" and
    "refused and then cancelled" are different things that a flag cannot tell
    apart, and somebody will ask which one happened.
    """

    DRAFT = "DRAFT", _("draft")
    SUBMITTED = "SUBMITTED", _("waiting for a decision")
    APPROVED = "APPROVED", _("approved")
    REFUSED = "REFUSED", _("refused")
    CANCELLED = "CANCELLED", _("cancelled")


#: What may follow what. Anything not listed here is refused, by name, rather
#: than quietly allowed because nobody thought of it.
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    LeaveRequestStatus.DRAFT: (LeaveRequestStatus.SUBMITTED, LeaveRequestStatus.CANCELLED),
    LeaveRequestStatus.SUBMITTED: (
        LeaveRequestStatus.APPROVED,
        LeaveRequestStatus.REFUSED,
        LeaveRequestStatus.CANCELLED,
    ),
    LeaveRequestStatus.APPROVED: (LeaveRequestStatus.CANCELLED,),
    LeaveRequestStatus.REFUSED: (),
    LeaveRequestStatus.CANCELLED: (),
}


class HalfDay(models.TextChoices):
    """Which half of a day somebody is away for.

    Not a nicety. It is how a colleague takes a morning for a clinic appointment
    without spending a whole day, and a system that cannot do it gets worked
    around with unrecorded absence - which is worse than not having the system.
    """

    MORNING = "MORNING", _("the morning")
    AFTERNOON = "AFTERNOON", _("the afternoon")
