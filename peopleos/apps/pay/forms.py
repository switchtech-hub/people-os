"""Forms for payroll operations."""

import datetime as dt

from django import forms
from django.utils.translation import gettext_lazy as _

from peopleos.apps.core.models import Entity
from peopleos.apps.pay.models import PayrollRun


class PayrollRunCreateForm(forms.Form):
    """Start a new payroll run for an entity and month."""

    entity = forms.ModelChoiceField(
        queryset=Entity.objects.filter(is_legal_employer=True),
        label=_("entity"),
    )
    period_year = forms.IntegerField(
        label=_("year"),
        min_value=2020,
        max_value=2099,
    )
    period_month = forms.IntegerField(
        label=_("month"),
        min_value=1,
        max_value=12,
    )

    def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        super().__init__(*args, **kwargs)
        today = dt.date.today()
        self.fields["period_year"].initial = today.year
        self.fields["period_month"].initial = today.month
        for field in self.fields.values():
            widget = field.widget
            css = "form-select" if isinstance(widget, forms.Select) else "form-control"
            existing = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{existing} {css}".strip()


class RefuseRunForm(forms.Form):
    """A reason for sending a run back."""

    reason = forms.CharField(
        max_length=255,
        widget=forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
        label=_("reason"),
    )
