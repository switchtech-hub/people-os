"""The upload form.

It exists so somebody gets told what is wrong field by field. The same checks
run again in the service, because a form is one way in and the service is the
one every way in shares.
"""

import datetime as dt

from django.core.files.uploadedfile import SimpleUploadedFile

import pytest

from peopleos.apps.documents.factories import HTML_BYTES, PDF_BYTES, DocumentTypeFactory
from peopleos.apps.documents.forms import DocumentUploadForm

pytestmark = pytest.mark.django_db


def _files(data: bytes = PDF_BYTES, name: str = "contract.pdf"):
    return {"file": SimpleUploadedFile(name, data, content_type="application/pdf")}


class TestTheUploadForm:
    def test_a_good_upload_validates(self):
        form = DocumentUploadForm(
            data={"document_type": DocumentTypeFactory().pk, "issued_on": "", "expires_on": "", "note": ""},
            files=_files(),
        )

        assert form.is_valid(), form.errors

    def test_a_bad_file_is_reported_against_the_file_field(self):
        """Not as a page-level error. The person needs to know which box to fix."""
        form = DocumentUploadForm(
            data={"document_type": DocumentTypeFactory().pk},
            files=_files(HTML_BYTES, "contract.pdf"),
        )

        assert not form.is_valid()
        assert "file" in form.errors

    def test_only_types_still_in_use_are_offered(self):
        """A retired type stays on the documents already filed under it, and off
        the form for anything new."""
        live = DocumentTypeFactory(name="In use")
        retired = DocumentTypeFactory(name="Retired", is_active=False)

        offered = DocumentUploadForm().fields["document_type"].queryset

        assert live in offered
        assert retired not in offered

    def test_a_type_that_expires_must_be_given_an_expiry(self):
        """Otherwise Step 3.2 has nothing to alert on, and the gap is invisible
        until the day somebody needed the alert."""
        form = DocumentUploadForm(
            data={"document_type": DocumentTypeFactory(expires=True).pk, "issued_on": "2026-01-01"},
            files=_files(),
        )

        assert not form.is_valid()
        assert "expires_on" in form.errors

    def test_a_type_that_does_not_expire_needs_no_expiry(self):
        form = DocumentUploadForm(
            data={"document_type": DocumentTypeFactory(expires=False).pk, "issued_on": "2026-01-01"},
            files=_files(),
        )

        assert form.is_valid(), form.errors

    def test_expiring_before_being_issued_is_caught_before_the_database(self):
        form = DocumentUploadForm(
            data={
                "document_type": DocumentTypeFactory().pk,
                "issued_on": "2026-06-01",
                "expires_on": "2026-01-01",
            },
            files=_files(),
        )

        assert not form.is_valid()
        assert "expires_on" in form.errors

    def test_a_valid_expiry_after_issue_is_accepted(self):
        form = DocumentUploadForm(
            data={
                "document_type": DocumentTypeFactory(expires=True).pk,
                "issued_on": "2026-01-01",
                "expires_on": "2027-01-01",
            },
            files=_files(),
        )

        assert form.is_valid(), form.errors
        assert form.cleaned_data["expires_on"] == dt.date(2027, 1, 1)
