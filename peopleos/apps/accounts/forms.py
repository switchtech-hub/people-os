"""Authentication forms.

Django's own forms, with Bootstrap classes applied. Subclassed rather than styled
with a template-filter package so we add no dependency for presentation.
"""

from typing import Any

from django.contrib.auth import forms as auth_forms
from django.utils.translation import gettext_lazy as _


class BootstrapFormMixin:
    """Apply Bootstrap form classes to every widget."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for field in self.fields.values():  # type: ignore[attr-defined]
            widget = field.widget
            existing = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{existing} form-control".strip()


class LoginForm(BootstrapFormMixin, auth_forms.AuthenticationForm):
    """Sign-in form. The username field is an email address."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["username"].label = _("Email address")
        self.fields["username"].widget.attrs.update({"autofocus": True, "autocomplete": "email"})
        self.fields["password"].widget.attrs["autocomplete"] = "current-password"


class PasswordResetForm(BootstrapFormMixin, auth_forms.PasswordResetForm):
    """Request a reset link.

    Django's implementation deliberately reports success whether or not the
    address is registered, so the form cannot be used to discover who has an
    account. We keep that behaviour and assert it in the tests.
    """


class SetPasswordForm(BootstrapFormMixin, auth_forms.SetPasswordForm):
    pass


class PasswordChangeForm(BootstrapFormMixin, auth_forms.PasswordChangeForm):
    pass
