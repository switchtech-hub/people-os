"""Policy forms."""

from typing import Any

from django import forms
from django.utils.translation import gettext_lazy as _

from peopleos.apps.compliance.choices import BreachCategory
from peopleos.apps.compliance.models import Policy, RetentionRule
from peopleos.apps.documents.validators import validate_upload
from peopleos.apps.people.forms import BootstrapFormMixin


class PolicyForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Policy
        fields = ["name", "reference", "description"]


class PublishVersionForm(BootstrapFormMixin, forms.Form):
    """The file and the date it starts applying.

    Both required, and the date is the one that matters: a version nobody can
    place in time is the thing this whole step exists to prevent.
    """

    version = forms.CharField(
        max_length=40,
        label=_("version"),
        help_text=_("Whatever your convention is. 1.0, 2026-09, Third edition."),
    )
    file = forms.FileField(label=_("the policy document"))
    effective_from = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label=_("in force from"),
        help_text=_("The version it replaces is closed the day before this date."),
    )
    summary_of_changes = forms.CharField(
        max_length=255,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        label=_("what changed"),
        help_text=_("Shown to people when they are asked to acknowledge it. Nobody re-reads forty pages."),
    )

    def clean_file(self):  # type: ignore[no-untyped-def]
        upload = self.cleaned_data["file"]
        validate_upload(upload)
        return upload


class RecordOnBehalfForm(BootstrapFormMixin, forms.Form):
    """Writing down that somebody acknowledged it somewhere this system was not.

    The evidence field is required and the form says why. An entry on somebody's
    behalf with nothing behind it is somebody's memory written down as a fact,
    and in a hearing that is worse than no record at all.
    """

    person = forms.ModelChoiceField(queryset=None, label=_("who"))
    evidence = forms.CharField(
        max_length=255,
        label=_("what the record rests on"),
        help_text=_("“Signed paper copy in her file, dated 3 March.” Required, and shown on the record."),
    )

    def __init__(self, *args: Any, user=None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        from peopleos.apps.people.models import Person

        self.fields["person"].queryset = Person.objects.visible_to(user)


class RecordFilingForm(BootstrapFormMixin, forms.Form):
    """Recording that a filing was made.

    The receipt is optional here and the form says why. The deadline that
    matters is the filing one, and making somebody find a scanner before they
    can write down that they filed on the 10th is how the 10th gets missed.
    """

    filed_on = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), label=_("filed on"))
    reference = forms.CharField(
        max_length=80, required=False, label=_("reference"), help_text=_("Whatever the receipt calls itself.")
    )
    receipt = forms.FileField(
        required=False,
        label=_("receipt"),
        help_text=_("Optional now. Until it is here the filing shows as unevidenced, which is what it is."),
    )
    note = forms.CharField(max_length=255, required=False, label=_("note"))

    def clean_receipt(self):  # type: ignore[no-untyped-def]
        upload = self.cleaned_data.get("receipt")
        if upload:
            validate_upload(upload)
        return upload


class AttachReceiptForm(BootstrapFormMixin, forms.Form):
    receipt = forms.FileField(label=_("receipt"))

    def clean_receipt(self):  # type: ignore[no-untyped-def]
        upload = self.cleaned_data["receipt"]
        validate_upload(upload)
        return upload


class RetentionRuleForm(BootstrapFormMixin, forms.ModelForm):
    """Recording a retention period, once somebody qualified has said one.

    ``record_type`` is not on the form. The list of what the Group holds is
    structural and comes from the codebase; what is editable here is the answer,
    not the question.
    """

    class Meta:
        model = RetentionRule
        fields = ["purpose", "lawful_basis", "basis", "years", "authority"]

    def clean(self) -> dict:
        cleaned = super().clean()
        if cleaned.get("years") is not None and not cleaned.get("basis"):
            self.add_error(
                "basis",
                _("Say when the clock starts. A number of years with no starting point is not a rule."),
            )
        return cleaned


class SubjectAccessRequestForm(BootstrapFormMixin, forms.Form):
    """Recording that somebody asked for a copy of their record."""

    person = forms.ModelChoiceField(queryset=None, label=_("who asked"))
    requested_on = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label=_("the day they asked"),
        help_text=_("The thirty days run from this date, not from the day it was entered."),
    )
    how_it_arrived = forms.CharField(
        max_length=160,
        required=False,
        label=_("how it arrived"),
        help_text=_("In person, by email, through a solicitor."),
    )
    note = forms.CharField(max_length=255, required=False, label=_("note"))

    def __init__(self, *args: Any, user=None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        from peopleos.apps.people.models import Person

        self.fields["person"].queryset = Person.objects.visible_to(user)


class BreachForm(BootstrapFormMixin, forms.Form):
    """Opening a breach record.

    ``discovered_at`` is the only date that has to be right, because the clock
    runs from it. ``occurred_on`` is optional and stays optional: often nobody
    knows, and a guess entered here is worse than a blank.
    """

    reference = forms.CharField(
        max_length=40, label=_("reference"), help_text=_("Whatever it is called in the correspondence.")
    )
    discovered_at = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        label=_("when somebody here first knew"),
        help_text=_("The seventy-two hours run from this, not from when it happened."),
    )
    occurred_on = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label=_("when it happened, if known"),
    )
    what_happened = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 5}),
        label=_("what happened"),
        help_text=_("Plainly, as it would be explained to the people affected."),
    )
    categories = forms.MultipleChoiceField(
        choices=BreachCategory.choices, widget=forms.CheckboxSelectMultiple, label=_("what data")
    )
    people_affected = forms.IntegerField(
        min_value=0,
        required=False,
        label=_("how many people"),
        help_text=_("Leave empty while it is unknown. Nobody is named on a breach record."),
    )


class BreachNoteForm(BootstrapFormMixin, forms.Form):
    note = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4}),
        label=_("what was learned or done"),
        help_text=_("Added to the trail. The description of the breach itself is not edited."),
    )


class NotifyRegulatorForm(BootstrapFormMixin, forms.Form):
    notified_at = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        label=_("when they were told"),
    )
    reference = forms.CharField(max_length=80, required=False, label=_("their reference"))


class NotNotifyingForm(BootstrapFormMixin, forms.Form):
    reason = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4}),
        label=_("why the regulator was not told"),
        help_text=_("The Act allows this where there is no real risk. The reasoning is the record."),
    )


class CloseBreachForm(BootstrapFormMixin, forms.Form):
    action_taken = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 5}),
        label=_("what was done about it"),
        help_text=_("Required. A breach closed with nothing recorded is not closed."),
    )
