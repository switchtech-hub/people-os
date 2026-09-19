"""Constants for compliance."""

from django.db import models
from django.utils.translation import gettext_lazy as _


class AcknowledgementSource(models.TextChoices):
    """How the record came to exist, which is not a detail.

    Somebody ticking a box for themselves and HR writing down that a signed
    paper copy exists are different facts about different acts. A record that
    cannot tell them apart claims more than it can support, and the place that
    matters is a hearing.
    """

    SELF = "SELF", _("they acknowledged it themselves")
    ON_BEHALF = "ON_BEHALF", _("recorded by somebody else, from evidence")


class Cadence(models.TextChoices):
    MONTHLY = "MONTHLY", _("every month")
    ANNUAL = "ANNUAL", _("every year")


class DeadlineRule(models.TextChoices):
    """How a due date is worked out from the period it covers.

    Four rules cover every filing the Group makes, and each one is a fact of
    Nigerian law rather than a Group preference - which is why they can be
    written down here, unlike a probation length.
    """

    DAY_OF_NEXT_MONTH = "DAY_OF_NEXT_MONTH", _("by a day of the following month")
    WORKING_DAYS_AFTER = "WORKING_DAYS_AFTER", _("within so many working days of the period ending")
    MONTHS_AFTER = "MONTHS_AFTER", _("within so many calendar months of the period ending")
    FIXED_DATE_NEXT_YEAR = "FIXED_DATE_NEXT_YEAR", _("by a fixed date in the following year")


class FilingStatus(models.TextChoices):
    DUE = "DUE", _("not filed")
    FILED = "FILED", _("filed")
