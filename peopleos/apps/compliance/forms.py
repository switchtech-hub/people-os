"""Policy forms."""

from typing import Any

from django import forms
from django.utils.translation import gettext_lazy as _

from peopleos.apps.compliance.models import Policy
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
