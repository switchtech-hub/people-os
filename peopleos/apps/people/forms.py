"""Forms for the person record."""

from typing import Any

from django import forms
from django.utils.translation import gettext_lazy as _

from peopleos.apps.core.models import Entity
from peopleos.apps.people.choices import ContractType
from peopleos.apps.people.models import Person


class BootstrapFormMixin:
    """Apply Bootstrap classes without pulling in a template-filter package."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for field in self.fields.values():  # type: ignore[attr-defined]
            widget = field.widget
            css = "form-select" if isinstance(widget, forms.Select) else "form-control"
            existing = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{existing} {css}".strip()


class PersonForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Person
        fields = ["legal_name", "preferred_name", "date_of_birth", "gender", "is_active"]
        widgets = {"date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}


class StartEmploymentForm(BootstrapFormMixin, forms.Form):
    """Take someone on. Only entities that actually employ people are offered."""

    employer = forms.ModelChoiceField(queryset=Entity.objects.none(), label=_("employer"))
    contract_type = forms.ChoiceField(choices=ContractType.choices, label=_("contract type"))
    start_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), label=_("start date")
    )
    probation_end_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label=_("probation ends"),
        help_text=_("A decision must be recorded before this date. It cannot be extended later."),
    )
    notice_period_days = forms.IntegerField(min_value=0, initial=0, label=_("notice period (days)"))
    annual_gross = forms.DecimalField(
        required=False, min_value=0, max_digits=14, decimal_places=2, label=_("annual gross")
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # The queryset, not just the validator: an employer that cannot legally
        # employ anyone should never appear in the list to begin with.
        self.fields["employer"].queryset = Entity.objects.legal_employers()


class EndEmploymentForm(BootstrapFormMixin, forms.Form):
    end_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), label=_("last day"))
    reason = forms.CharField(max_length=200, required=False, label=_("reason for leaving"))


class ChangeSalaryForm(BootstrapFormMixin, forms.Form):
    annual_gross = forms.DecimalField(min_value=0, max_digits=14, decimal_places=2, label=_("new annual gross"))
    effective_from = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label=_("effective from"),
        help_text=_("The record it replaces is closed the day before this date."),
    )
