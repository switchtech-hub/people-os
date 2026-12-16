"""Forms for asking for leave and for turning it down."""

from django import forms
from django.utils.translation import gettext_lazy as _

from peopleos.apps.leave.models import ApprovalDelegation, LeaveRequest, LeaveType
from peopleos.apps.people.models import Person


class LeaveRequestForm(forms.ModelForm):
    class Meta:
        model = LeaveRequest
        fields = [
            "leave_type",
            "start_date",
            "half_day_start",
            "end_date",
            "half_day_end",
            "note",
            "certificate",
        ]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, person=None, **kwargs):  # type: ignore[no-untyped-def]
        super().__init__(*args, **kwargs)
        self.person = person
        employment = person.employments.current().first() if person else None
        types = LeaveType.objects.active()
        if employment:
            types = LeaveType.objects.for_contract_type(employment.contract_type)
        self.fields["leave_type"].queryset = types

    def clean(self):  # type: ignore[no-untyped-def]
        cleaned = super().clean()
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", _("The last day cannot be before the first."))

        leave_type = cleaned.get("leave_type")
        halves = (cleaned.get("half_day_start"), cleaned.get("half_day_end"))
        if leave_type and any(halves) and not leave_type.allows_half_days:
            self.add_error("half_day_start", _("This type cannot be taken in half days."))

        if start and end and start == end and all(halves):
            self.add_error(
                "half_day_end",
                _("For a single day, say which half it is in the first box and leave this empty."),
            )
        return cleaned


class ApprovalDelegationForm(forms.ModelForm):
    class Meta:
        model = ApprovalDelegation
        fields = ["approver", "delegate", "start_date", "end_date", "reason"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"),
            "reason": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, user=None, **kwargs):  # type: ignore[no-untyped-def]
        super().__init__(*args, **kwargs)
        people = Person.objects.visible_to(user).order_by("legal_name") if user else Person.objects.none()
        self.fields["approver"].queryset = people
        self.fields["delegate"].queryset = people
        for name in ("approver", "delegate"):
            self.fields[name].widget.attrs["class"] = "form-select"

    def clean(self):  # type: ignore[no-untyped-def]
        cleaned = super().clean()
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", _("The end date cannot be before the start."))
        approver, delegate = cleaned.get("approver"), cleaned.get("delegate")
        if approver and delegate and approver == delegate:
            self.add_error("delegate", _("The delegate must be a different person."))
        return cleaned


class RefuseLeaveForm(forms.Form):
    """A refusal needs a reason, and the form is the first place to say so."""

    reason = forms.CharField(
        max_length=255,
        widget=forms.Textarea(attrs={"rows": 3}),
        label=_("why"),
        help_text=_("The employee sees this. A refusal with no reason is the commonest complaint there is."),
    )
