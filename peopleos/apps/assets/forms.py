"""Asset register forms."""

from typing import Any

from django import forms
from django.utils.translation import gettext_lazy as _

from peopleos.apps.assets.choices import Condition, WriteOffReason
from peopleos.apps.assets.models import Asset
from peopleos.apps.core.models import Entity
from peopleos.apps.people.forms import BootstrapFormMixin
from peopleos.apps.people.models import Person


class AssetForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Asset
        fields = ["entity", "category", "description", "identifier", "acquired_on", "condition_when_registered"]
        widgets = {"acquired_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["entity"].queryset = Entity.objects.active()


class IssueAssetForm(BootstrapFormMixin, forms.Form):
    """Hand it over.

    ``cross_entity_reason`` is on the form always rather than appearing
    conditionally, because whether it is needed depends on the person chosen,
    which is not known until the form is submitted. The service decides; this
    just carries the answer.
    """

    person = forms.ModelChoiceField(queryset=Person.objects.none(), label=_("issue to"))
    issued_on = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), label=_("issued on"))
    condition = forms.ChoiceField(choices=Condition.choices, label=_("condition now"))
    cross_entity_reason = forms.CharField(
        max_length=255,
        required=False,
        label=_("if it crosses an entity, why"),
        help_text=_("Only needed when the asset belongs to a company the holder does not work for."),
    )
    note = forms.CharField(max_length=255, required=False, label=_("note"))

    def __init__(self, *args: Any, user=None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Scoped, not just validated: somebody out of this user's scope should
        # never appear in the list to begin with.
        self.fields["person"].queryset = Person.objects.visible_to(user)


class ReturnAssetForm(BootstrapFormMixin, forms.Form):
    returned_on = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), label=_("returned on")
    )
    condition = forms.ChoiceField(
        choices=Condition.choices,
        label=_("condition it came back in"),
        help_text=_("Not optional. Whether it came back broken is the only question anybody asks afterwards."),
    )
    note = forms.CharField(max_length=255, required=False, label=_("note"))


class WriteOffForm(BootstrapFormMixin, forms.Form):
    written_off_on = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), label=_("written off on")
    )
    reason = forms.ChoiceField(choices=WriteOffReason.choices, label=_("what happened to it"))
    note = forms.CharField(max_length=255, required=False, label=_("note"))
