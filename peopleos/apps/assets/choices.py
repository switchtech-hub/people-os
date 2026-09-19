"""Constants for the asset register."""

from django.db import models
from django.utils.translation import gettext_lazy as _


class AssetCategory(models.TextChoices):
    """What sort of thing it is.

    Broad on purpose. The register exists so somebody leaving cannot walk off
    with a laptop, not so that hardware can be inventoried by specification, and
    a taxonomy nobody maintains is worse than four buckets everybody uses.
    """

    LAPTOP = "LAPTOP", _("laptop or desktop")
    PHONE = "PHONE", _("phone or tablet")
    SIM = "SIM", _("SIM or data line")
    OTHER = "OTHER", _("something else")


class Condition(models.TextChoices):
    """Condition at a moment, always recorded against an event.

    Never a column that somebody edits. "What condition is it in" is a question
    about the last time anybody actually looked at it, and a field that can be
    changed without an event attached cannot say when that was.
    """

    NEW = "NEW", _("new")
    GOOD = "GOOD", _("good")
    FAIR = "FAIR", _("fair, working")
    POOR = "POOR", _("poor, still working")
    BROKEN = "BROKEN", _("not working")


class WriteOffReason(models.TextChoices):
    LOST = "LOST", _("lost")
    STOLEN = "STOLEN", _("stolen")
    BEYOND_REPAIR = "BEYOND_REPAIR", _("beyond repair")
    DISPOSED = "DISPOSED", _("sold or disposed of")
