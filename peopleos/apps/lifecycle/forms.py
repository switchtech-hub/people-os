"""Probation forms.

The refusals that matter live in ``probation.py``, because a form is one way in
and the service is the one everything shares. What is here is the part a form
can do better: not offering an option that is not available, so that nobody
records an extension believing the Group had one to give.
"""

from typing import Any

from django import forms
from django.utils.translation import gettext_lazy as _

from peopleos.apps.documents.models import DocumentType
from peopleos.apps.documents.validators import validate_upload
from peopleos.apps.lifecycle.choices import ProbationOutcome
from peopleos.apps.lifecycle.probation import may_be_extended
from peopleos.apps.people.forms import BootstrapFormMixin


class StartProbationForm(BootstrapFormMixin, forms.Form):
    """Standards are on this form and not on a later one, on purpose.

    A probation started now with the standards written down in month two is the
    arrangement the court takes apart, because what was written afterwards was
    not what the person was told.
    """

    ends_on = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label=_("probation ends"),
        help_text=_("A decision has to be recorded before this date."),
    )
    standards = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 6}),
        label=_("assessed against"),
        help_text=_("One per line. These are what the person is told, and they are kept as written."),
    )
    contract_allows_extension = forms.BooleanField(
        required=False,
        label=_("the contract provides for an extension"),
        help_text=_(
            "Only tick this if the contract actually says so. Extending a probation "
            "without a contractual basis has been held unlawful, and leaving it off "
            "means extension is never offered."
        ),
    )

    def clean_standards(self) -> list[str]:
        """One per line, blank lines dropped.

        No "at least one" check here: the field strips, so a box holding only
        whitespace is caught as required before this runs, and a box holding
        anything else yields at least one line.
        """
        return [line.strip() for line in self.cleaned_data["standards"].splitlines() if line.strip()]


class AddStandardForm(BootstrapFormMixin, forms.Form):
    description = forms.CharField(
        max_length=255,
        label=_("assessed against"),
        help_text=_("Kept with the day it was written down, next to the ones recorded at the start."),
    )


class DecisionForm(BootstrapFormMixin, forms.Form):
    """Where the contract is silent, extension is absent rather than disabled.

    A greyed-out third button still teaches somebody that extending is a thing
    the Group does, and the next person asks why it was not used.
    """

    outcome = forms.ChoiceField(choices=[], label=_("decision"), widget=forms.RadioSelect)
    reason = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4}),
        label=_("reason"),
        help_text=_("What this is based on. A decision with no recorded reason cannot be defended."),
    )
    extended_to = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label=_("extended to"),
    )

    def __init__(self, *args: Any, probation=None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.probation = probation
        choices = [
            (ProbationOutcome.CONFIRMED, ProbationOutcome.CONFIRMED.label),
            (ProbationOutcome.NOT_CONFIRMED, ProbationOutcome.NOT_CONFIRMED.label),
        ]
        if probation is not None and may_be_extended(probation):
            choices.append((ProbationOutcome.EXTENDED, ProbationOutcome.EXTENDED.label))
        else:
            del self.fields["extended_to"]
        self.fields["outcome"].choices = choices


class LetterForm(BootstrapFormMixin, forms.Form):
    """The letter the person was actually given, filed against the decision.

    Its own form rather than three more fields on the decision, because the two
    happen at different times: the decision has to be recordable on the day it
    is made, or the deadline that matters gets missed while somebody looks for a
    scanner.
    """

    document_type = forms.ModelChoiceField(queryset=DocumentType.objects.none(), label=_("filed as"))
    file = forms.FileField(label=_("the signed letter"))
    issued_on = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        label=_("issued on"),
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["document_type"].queryset = DocumentType.objects.active()

    def clean_file(self):  # type: ignore[no-untyped-def]
        upload = self.cleaned_data["file"]
        validate_upload(upload)
        return upload


class ExitInterviewForm(BootstrapFormMixin, forms.Form):
    """Held, or declined. Both are records; neither is a blank.

    The notes are required when it was held, because a tick saying an interview
    happened with nothing in it is the same as no interview for every purpose it
    is kept for.
    """

    declined = forms.BooleanField(required=False, label=_("they declined to have one"))
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 8}),
        label=_("notes"),
        help_text=_("What was said, as they said it. Kept as written."),
    )

    def clean(self) -> dict:
        cleaned = super().clean()
        if not cleaned.get("declined") and not (cleaned.get("notes") or "").strip():
            self.add_error("notes", _("Write down what was said, or tick that they declined."))
        return cleaned
