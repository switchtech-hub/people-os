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
