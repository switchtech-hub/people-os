"""Format validators for Nigerian statutory identifiers.

Each of these is checked at the point of entry rather than trusted from an
import, because a malformed TIN is not discovered until a return is rejected,
and by then it is a filing problem rather than a typo.

Deliberately strict where a format is genuinely fixed (NIN, RSA PIN) and
permissive where it is not (TIN, NHF), so that real data is never refused for
looking unfamiliar.
"""

import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

NIN_RE = re.compile(r"^\d{11}$")
# Modern TINs are a run of digits; the older JTB format is 8 digits, a hyphen
# and 4 more. Both are still in circulation.
TIN_RE = re.compile(r"^(\d{10,14}|\d{8}-\d{4})$")
# A Retirement Savings Account PIN is "PEN" followed by twelve digits.
RSA_PIN_RE = re.compile(r"^PEN\d{12}$")
PHONE_RE = re.compile(r"^\+?\d[\d\s\-]{7,19}$")


def validate_nin(value: str) -> None:
    """National Identity Number: exactly eleven digits."""
    if not NIN_RE.match(value or ""):
        raise ValidationError(_("A NIN is eleven digits, with no spaces or letters."), code="invalid_nin")


def validate_tin(value: str) -> None:
    """Tax Identification Number, in either format still in use."""
    if not TIN_RE.match(value or ""):
        raise ValidationError(
            _("A TIN is 10 to 14 digits, or the older 8-digit form with a four-digit suffix."),
            code="invalid_tin",
        )


def validate_rsa_pin(value: str) -> None:
    """Pension Retirement Savings Account PIN."""
    if not RSA_PIN_RE.match(value or ""):
        raise ValidationError(_("An RSA PIN is the letters PEN followed by twelve digits."), code="invalid_rsa_pin")


def validate_phone(value: str) -> None:
    """Loose on purpose: numbers arrive in several shapes and all of them work."""
    if not PHONE_RE.match((value or "").strip()):
        raise ValidationError(
            _("Enter a phone number, for example 0803 123 4567 or +234 803 123 4567."),
            code="invalid_phone",
        )
