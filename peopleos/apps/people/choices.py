"""Choices specific to person records."""

from django.db import models
from django.utils.translation import gettext_lazy as _


class Gender(models.TextChoices):
    """Recorded because donors require gender-disaggregated reporting.

    ``PREFER_NOT_TO_SAY`` is a real option rather than a courtesy: forcing a
    declaration to use the system would be worse than an incomplete return, and
    the count of undisclosed answers is itself honest reporting.
    """

    FEMALE = "F", _("Female")
    MALE = "M", _("Male")
    OTHER = "O", _("Other")
    PREFER_NOT_TO_SAY = "N", _("Prefer not to say")


class ContactPreference(models.TextChoices):
    PHONE = "PHONE", _("Phone")
    EMAIL = "EMAIL", _("Email")
    WHATSAPP = "WHATSAPP", _("WhatsApp")
