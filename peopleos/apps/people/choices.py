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


class ContractType(models.TextChoices):
    """How someone is engaged.

    Interns and corps members are on the register on the same footing as anyone
    else: they hold statutory numbers, take leave and have contract end dates
    that need chasing. The type changes the rules that apply to them, not
    whether they are here.
    """

    FULL_TIME = "FULL_TIME", _("Full-time")
    PART_TIME = "PART_TIME", _("Part-time")
    INTERN = "INTERN", _("Intern")
    NYSC = "NYSC", _("NYSC corps member")
    CONSULTANT = "CONSULTANT", _("Consultant")
    RETAINER = "RETAINER", _("Retainer")


#: Engagements that always run to a fixed end date. The register carries several
#: of these at any time and each one needs chasing before it lapses.
FIXED_TERM_TYPES = frozenset({ContractType.INTERN, ContractType.NYSC})
