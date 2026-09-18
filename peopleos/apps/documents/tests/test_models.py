"""The vault's promises about what it keeps."""

import datetime as dt
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction

import pytest

from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.documents import services
from peopleos.apps.documents.factories import PDF_BYTES, DocumentFactory, DocumentTypeFactory
from peopleos.apps.documents.models import Document, DocumentType, checksum_of
from peopleos.apps.people.choices import ContractType
from peopleos.apps.people.factories import PersonFactory

pytestmark = pytest.mark.django_db


def _upload(data: bytes = PDF_BYTES, name: str = "contract.pdf"):
    return SimpleUploadedFile(name, data, content_type="application/pdf")


class TestDocumentTypeIsConfiguration:
    def test_adding_a_type_needs_no_code_and_no_migration(self):
        """The acceptance criterion, stated as a test.

        If this ever needs a code change the list stops being accurate, because
        HR will stop asking for changes that take a deployment.
        """
        DocumentType.objects.create(name="Work permit", expires=True, retention_years=7)

        assert DocumentType.objects.filter(name="Work permit").exists()

    def test_a_type_can_be_limited_to_some_contract_types(self):
        DocumentTypeFactory(name="Consultancy agreement", is_mandatory=True, applies_to=[ContractType.CONSULTANT])
        DocumentTypeFactory(name="Applies to everybody", is_mandatory=True, applies_to=[])

        required = DocumentType.objects.required_for(ContractType.CONSULTANT)

        assert required.filter(name="Consultancy agreement").exists()
        assert not required.filter(name="Applies to everybody").exists()

    def test_retiring_a_type_keeps_the_documents_already_filed_under_it(self):
        """Removing it would orphan evidence. Retiring it takes it off the form."""
        document_type = DocumentTypeFactory(name="Old form")
        DocumentFactory(document_type=document_type)

        document_type.is_active = False
        document_type.save()

        assert document_type.can_be_deleted() is False
        assert DocumentType.objects.active().filter(name="Old form").count() == 0
        assert Document.objects.filter(document_type=document_type).count() == 1


class TestADocumentIsNeverLost:
    def test_it_cannot_be_deleted(self):
        assert DocumentFactory().can_be_deleted() is False

    def test_superseding_keeps_both_versions(self):
        person = PersonFactory()
        old = DocumentFactory(person=person)
        new = DocumentFactory(person=person)

        services.supersede(old=old, new=new)

        old.refresh_from_db()
        assert old.superseded_by == new
        assert old.is_current is False
        assert new.is_current is True
        assert Document.objects.count() == 2
        assert list(Document.objects.current()) == [new]

    def test_a_document_cannot_supersede_itself(self):
        document = DocumentFactory()

        with pytest.raises(ValidationError, match="cannot supersede itself"):
            services.supersede(old=document, new=document)

    def test_a_document_cannot_be_superseded_by_one_about_somebody_else(self):
        """Otherwise a contract can be quietly replaced by another person's."""
        with pytest.raises(ValidationError, match="the same person"):
            services.supersede(old=DocumentFactory(), new=DocumentFactory())

    def test_superseding_twice_is_refused(self):
        """A chain with two heads is not a history, it is a contradiction."""
        person = PersonFactory()
        old, new, newer = (DocumentFactory(person=person) for _ in range(3))
        services.supersede(old=old, new=new)

        with pytest.raises(ValidationError, match="already been superseded"):
            services.supersede(old=old, new=newer)

    def test_two_documents_cannot_claim_to_supersede_the_same_one(self):
        """Enforced by the database, not only by the service."""
        person = PersonFactory()
        old, new, other = (DocumentFactory(person=person) for _ in range(3))
        services.supersede(old=old, new=new)

        with pytest.raises(IntegrityError), transaction.atomic():
            Document.objects.filter(pk=other.pk).update(superseded_by=new)


class TestTheFileItself:
    def test_the_stored_name_is_generated_not_the_uploaders(self):
        """A filename is a path traversal waiting to be tried, and it is also
        personal data - "Ada disciplinary response.pdf" discloses a process."""
        document = services.file_document(
            person=PersonFactory(),
            document_type=DocumentTypeFactory(),
            upload=_upload(name="../../etc/passwd.pdf"),
            uploaded_by=UserFactory(),
        )

        stored = Path(document.file.name).name
        assert ".." not in document.file.name
        assert "passwd" not in stored
        assert stored.endswith(".pdf")
        # Django strips the directory part of an upload's name before we ever
        # see it, so what is kept for display is already free of a path. Worth
        # asserting rather than assuming: this is the layer that would change.
        assert document.original_filename == "passwd.pdf"

    def test_the_file_is_written_under_private_media(self):
        from django.conf import settings

        document = DocumentFactory()
        path = Path(document.file.path)

        assert path.is_relative_to(Path(settings.MEDIA_ROOT))
        assert "private-media" in str(settings.MEDIA_ROOT)

    def test_there_is_no_url_to_hand_out(self):
        """No MEDIA_URL is configured, so asking for one raises rather than
        producing an address that would work for anybody who guessed it."""
        with pytest.raises(ValueError):
            DocumentFactory().file.url

    def test_the_checksum_is_of_the_contents(self):
        import hashlib

        document = services.file_document(
            person=PersonFactory(),
            document_type=DocumentTypeFactory(),
            upload=_upload(),
            uploaded_by=UserFactory(),
        )

        assert document.checksum == hashlib.sha256(PDF_BYTES).hexdigest()

    def test_checksumming_rewinds_the_file(self):
        upload = _upload()

        checksum_of(upload)

        assert upload.read() == PDF_BYTES

    def test_the_stored_content_type_is_the_one_we_worked_out(self):
        """Not the one the browser sent, which comes from the uploader."""
        upload = SimpleUploadedFile("contract.pdf", PDF_BYTES, content_type="text/html")

        document = services.file_document(
            person=PersonFactory(),
            document_type=DocumentTypeFactory(),
            upload=upload,
            uploaded_by=UserFactory(),
        )

        assert document.content_type == "application/pdf"

    def test_filing_records_who_did_it(self):
        uploader = UserFactory()

        document = services.file_document(
            person=PersonFactory(),
            document_type=DocumentTypeFactory(),
            upload=_upload(),
            uploaded_by=uploader,
        )

        assert document.created_user == uploader

    def test_the_service_refuses_a_file_the_form_would_have_refused(self):
        """The form is one way in. The service is the one everything shares."""
        with pytest.raises(ValidationError):
            services.file_document(
                person=PersonFactory(),
                document_type=DocumentTypeFactory(),
                upload=SimpleUploadedFile("x.pdf", b"<html>", content_type="application/pdf"),
                uploaded_by=UserFactory(),
            )

        assert Document.objects.count() == 0


class TestDates:
    def test_expiring_before_being_issued_is_refused_by_the_database(self):
        person, document_type = PersonFactory(), DocumentTypeFactory()

        with pytest.raises(IntegrityError), transaction.atomic():
            Document.objects.create(
                person=person,
                document_type=document_type,
                file="x.pdf",
                original_filename="x.pdf",
                content_type="application/pdf",
                size_bytes=1,
                checksum="0" * 64,
                issued_on=dt.date(2026, 6, 1),
                expires_on=dt.date(2026, 1, 1),
            )

    def test_a_document_with_no_dates_is_fine(self):
        """Most are. A degree certificate does not expire."""
        assert DocumentFactory(issued_on=None, expires_on=None).pk


class TestWhatItSaysAboutItself:
    def test_it_never_names_the_file(self):
        """__str__ reaches the admin, messages and logs. A filename can name a
        disciplinary process, so it is not in there."""
        document = DocumentFactory(original_filename="Ada disciplinary response.pdf")

        assert "disciplinary response.pdf" not in str(document)
        assert str(document.document_type) in str(document)


class TestWhoCanSeeADocument:
    def test_it_follows_the_visibility_of_the_person_it_is_about(self):
        """A document is never more visible than its subject.

        Whether somebody may see documents at all is a permission and separate;
        this is only the question of whose.
        """
        from peopleos.apps.accounts import roles

        mine = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        DocumentFactory(person=mine)
        DocumentFactory(person=PersonFactory())

        visible = Document.objects.visible_to(mine.user)

        assert visible.count() == 1
        assert visible.get().person == mine

    def test_somebody_with_no_role_sees_no_documents_at_all(self):
        DocumentFactory()

        assert Document.objects.visible_to(UserFactory()).count() == 0


class TestCleanCatchesWhatTheServiceWouldHaveRefused:
    def test_a_document_that_names_itself_as_its_own_replacement(self):
        """Reachable through the admin, which does not go through the service."""
        document = DocumentFactory()
        document.superseded_by_id = document.pk

        with pytest.raises(ValidationError, match="cannot supersede itself"):
            document.clean()
