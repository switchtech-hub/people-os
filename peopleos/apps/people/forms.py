"""Forms for the person record."""

from typing import Any

from django import forms
from django.utils.translation import gettext_lazy as _

from peopleos.apps.core.models import Department, Entity
from peopleos.apps.lifecycle import offboarding as lifecycle_offboarding
from peopleos.apps.lifecycle import services as lifecycle_services
from peopleos.apps.lifecycle.models import TaskTemplate
from peopleos.apps.people import services
from peopleos.apps.people.choices import ContractType
from peopleos.apps.people.models import BankAccount, ContactDetail, NextOfKin, Person, StatutoryIdentity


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

    def name_matches(self) -> list[Person]:
        """People already on the register whose legal name matches exactly."""
        name = self.cleaned_data.get("legal_name", "").strip()
        if not name:
            return []
        qs = Person.objects.filter(legal_name__iexact=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        return list(qs[:5])


class ContactDetailForm(BootstrapFormMixin, forms.ModelForm):
    """HR completing a joiner's contact details.

    The employee edits the same fields through a change request; HR edits them
    directly, because somebody has to be able to write the first version. The
    field list is the same in both places on purpose - see `self_service`.
    """

    class Meta:
        model = ContactDetail
        fields = ["personal_email", "phone", "alternative_phone", "residential_address", "preferred_contact"]
        widgets = {"residential_address": forms.Textarea(attrs={"rows": 3})}


class NextOfKinForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = NextOfKin
        fields = ["full_name", "relationship", "phone", "alternative_phone", "email", "address", "is_primary"]
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}


class BankAccountForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = BankAccount
        fields = ["bank_name", "account_name", "account_number"]


class StatutoryIdentityForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = StatutoryIdentity
        fields = ["nin", "tin", "state_of_residence", "pfa_name", "rsa_pin", "nhf_number"]


class IssueLoginForm(BootstrapFormMixin, forms.Form):
    """Give somebody a way in. No password field, on purpose.

    Nobody should be able to type a colleague's password. An account whose
    password somebody else has seen is not that person's account, and a
    temporary one gets spoken aloud, written in a message and reused.
    """

    email = forms.EmailField(
        label=_("work email address"),
        help_text=_("Where the invitation goes, and what they sign in with."),
    )
    role = forms.ChoiceField(
        label=_("role"),
        choices=[(r, r.replace("_", " ").title()) for r in services.ROLES_HR_MAY_GRANT],
        help_text=_("HR, Finance and Executive Director accounts are granted by the technology team."),
    )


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
    joining_template = forms.ModelChoiceField(
        queryset=TaskTemplate.objects.none(),
        required=False,
        empty_label=_("do not start one"),
        label=_("start a joining checklist"),
        help_text=_("The steps are copied now. Editing the template afterwards will not change them."),
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # The queryset, not just the validator: an employer that cannot legally
        # employ anyone should never appear in the list to begin with.
        self.fields["employer"].queryset = Entity.objects.legal_employers()

        # Offered, not imposed. A rehire or a contract renewal is an employment
        # starting without anybody joining, and HR should not have to undo a
        # checklist that started itself - there is no undo, checklists are kept.
        templates = lifecycle_services.joining_templates()
        self.fields["joining_template"].queryset = templates
        self.fields["joining_template"].initial = templates.first()
        if not templates.exists():
            del self.fields["joining_template"]


class EndEmploymentForm(BootstrapFormMixin, forms.Form):
    """Let somebody go, and offer to start them on a leaving checklist."""

    end_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), label=_("last day"))
    reason = forms.CharField(max_length=200, required=False, label=_("reason for leaving"))
    leaving_template = forms.ModelChoiceField(
        queryset=TaskTemplate.objects.none(),
        required=False,
        empty_label=_("do not start one"),
        label=_("start a leaving checklist"),
        help_text=_("The steps are copied now. Editing the template afterwards will not change them."),
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Offered rather than imposed, for the same reason as joining: not every
        # employment ending is somebody leaving the Group. A fixed-term contract
        # rolling into a permanent one ends an employment and starts another.
        templates = lifecycle_offboarding.leaving_templates()
        self.fields["leaving_template"].queryset = templates
        self.fields["leaving_template"].initial = templates.first()
        if not templates.exists():
            del self.fields["leaving_template"]


class ChangeSalaryForm(BootstrapFormMixin, forms.Form):
    annual_gross = forms.DecimalField(min_value=0, max_digits=14, decimal_places=2, label=_("new annual gross"))
    effective_from = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label=_("effective from"),
        help_text=_("The record it replaces is closed the day before this date."),
    )


class AssignmentAllocationForm(BootstrapFormMixin, forms.Form):
    """One share of somebody's time. Used in a formset; the sum rule lives there."""

    entity = forms.ModelChoiceField(queryset=Entity.objects.none(), label=_("entity"))
    department = forms.ModelChoiceField(queryset=Department.objects.none(), required=False, label=_("department"))
    reports_to = forms.ModelChoiceField(queryset=Person.objects.none(), required=False, label=_("reports to"))
    percentage = forms.IntegerField(min_value=1, max_value=100, initial=100, label=_("allocation %"))

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["entity"].queryset = Entity.objects.active()
        self.fields["department"].queryset = Department.objects.filter(is_active=True)
        self.fields["reports_to"].queryset = Person.objects.active().order_by("legal_name")


class BaseAllocationFormSet(forms.BaseFormSet):
    """Enforces the rule that is about the set rather than any one row."""

    def clean(self) -> None:
        super().clean()
        if any(self.errors):
            return
        rows = [f.cleaned_data for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if not rows:
            raise forms.ValidationError(_("Give at least one assignment."))
        total = sum(row["percentage"] for row in rows)
        if total != 100:
            raise forms.ValidationError(
                _("Assignments must total 100%%. These come to %(total)s%%.") % {"total": total}
            )


AllocationFormSet = forms.formset_factory(
    AssignmentAllocationForm, formset=BaseAllocationFormSet, extra=2, max_num=5, validate_max=True
)


class AssignmentDateForm(BootstrapFormMixin, forms.Form):
    effective_from = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label=_("effective from"),
        help_text=_("Assignments in force are closed the day before this date."),
    )


def change_request_form_class(instance) -> type[forms.ModelForm]:
    """A form carrying only the fields an employee may ask to change.

    Built from ``self_service.ALLOWED_FIELDS`` so the form and the service agree
    by construction. The service checks again regardless - this narrows what the
    page offers, and offering less is not the same as refusing more.
    """
    from peopleos.apps.people import self_service

    # Named `allowed`, not `fields`: assigning `fields` inside the Meta body
    # would make the name local to that body and the lookup on the right-hand
    # side would fail. Class bodies do not close over the enclosing scope the
    # way functions do.
    allowed = tuple(self_service.ALLOWED_FIELDS.get(self_service.model_key(instance), ()))

    class _ChangeRequestForm(BootstrapFormMixin, forms.ModelForm):
        class Meta:
            model = type(instance)
            fields = allowed

        def save(self, commit: bool = True):  # pragma: no cover - never used
            raise NotImplementedError("Change requests are queued, not saved directly.")

    return _ChangeRequestForm


class RejectChangeForm(BootstrapFormMixin, forms.Form):
    reason = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        label=_("Why not?"),
        help_text=_("The employee is sent this."),
    )
