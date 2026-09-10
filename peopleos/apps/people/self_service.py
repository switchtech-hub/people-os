"""What an employee may ask to change about their own record.

The allowlist is here, in one place, as data. Every path that accepts a change
request checks it - the form builds its fields from it, and the service checks
again before writing anything. The second check is the one that matters: hiding
a field in a template is presentation, not access control, and a form post can
name any field it likes.

Only text-shaped fields are listed. A change request carries the requested value
as a string, and something that needs parsing into a date, a choice or a decimal
would need a validation story of its own before it belonged here.
"""

from django.utils.translation import gettext_lazy as _

#: "app_label.modelname" -> the fields an employee may ask to change on it.
ALLOWED_FIELDS: dict[str, tuple[str, ...]] = {
    "people.contactdetail": (
        "personal_email",
        "phone",
        "alternative_phone",
        "residential_address",
    ),
    "people.nextofkin": (
        "full_name",
        "relationship",
        "phone",
        "alternative_phone",
        "email",
        "address",
    ),
    "people.bankaccount": (
        "bank_name",
        "account_name",
        "account_number",
    ),
}

#: How each editable model is described on screen.
MODEL_LABELS: dict[str, object] = {
    "people.contactdetail": _("Contact details"),
    "people.nextofkin": _("Next of kin"),
    "people.bankaccount": _("Bank account"),
}


def model_key(instance_or_model) -> str:
    """The ``app_label.modelname`` key used throughout this module."""
    meta = instance_or_model._meta
    return f"{meta.app_label}.{meta.model_name}"


def is_allowed(instance_or_model, field_name: str) -> bool:
    """True if an employee may ask to change this field on this model."""
    return field_name in ALLOWED_FIELDS.get(model_key(instance_or_model), ())
