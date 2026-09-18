"""The upload form.

It carries the validation so a person gets told what is wrong field by field;
`services.file_document` runs the same checks again because a form is one way in
and the service is the one everything shares.
"""

from django import forms
from django.utils.translation import gettext_lazy as _

from peopleos.apps.documents.models import Document, DocumentType
from peopleos.apps.documents.validators import validate_upload


class DocumentUploadForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ["document_type", "file", "issued_on", "expires_on", "note"]
        widgets = {
            "issued_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "expires_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        super().__init__(*args, **kwargs)
        self.fields["document_type"].queryset = DocumentType.objects.active()

    def clean_file(self):  # type: ignore[no-untyped-def]
        upload = self.cleaned_data["file"]
        validate_upload(upload)
        return upload

    def clean(self):  # type: ignore[no-untyped-def]
        cleaned = super().clean()
        issued, expires = cleaned.get("issued_on"), cleaned.get("expires_on")
        if issued and expires and expires < issued:
            self.add_error("expires_on", _("A document cannot expire before it was issued."))
        document_type = cleaned.get("document_type")
        if document_type and document_type.expires and not expires:
            self.add_error("expires_on", _("This type of document carries an expiry date."))
        return cleaned
