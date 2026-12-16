"""File-fields mixin and checksum helper.

The mixin provides four metadata fields (``original_filename``, ``content_type``,
``size_bytes``, ``checksum``) and ``checksum_of()`` computes a SHA-256 of an
upload. Both are exercised through a concrete test model, ``FiledThing``.
"""

from __future__ import annotations

import hashlib
import io

from django.core.files.uploadedfile import SimpleUploadedFile

import pytest

from peopleos.lib.models.file_fields import FileFieldsModel, checksum_of
from peopleos.lib.tests.support.models import FiledThing

pytestmark = pytest.mark.django_db

#: The smallest thing that is genuinely a PDF as far as the magic-number check
#: is concerned. Copied from the documents test suite for consistency.
PDF_BYTES = b"%PDF-1.4 test"


def _upload(content: bytes = PDF_BYTES, name: str = "test.pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type="application/pdf")


class TestFileFieldsModelIsAbstract:
    def test_meta_abstract_is_true(self):
        assert FileFieldsModel._meta.abstract is True

    def test_concrete_model_has_the_four_inherited_fields(self):
        names = {f.name for f in FiledThing._meta.get_fields()}
        assert {"original_filename", "content_type", "size_bytes", "checksum"} <= names

    def test_concrete_model_also_has_its_own_file_field(self):
        assert FiledThing._meta.get_field("file") is not None


class TestFiledThingRoundTrip:
    def test_create_and_read_back(self):
        content = PDF_BYTES
        upload = _upload(content)
        sha = hashlib.sha256(content).hexdigest()

        obj = FiledThing.objects.create(
            file=upload,
            original_filename="contract.pdf",
            content_type="application/pdf",
            size_bytes=len(content),
            checksum=sha,
        )

        obj.refresh_from_db()
        assert obj.original_filename == "contract.pdf"
        assert obj.content_type == "application/pdf"
        assert obj.size_bytes == len(content)
        assert obj.checksum == sha
        assert obj.file.name.startswith("test-filed/")


class TestChecksumOf:
    def test_returns_sha256_hex(self):
        upload = _upload()
        expected = hashlib.sha256(PDF_BYTES).hexdigest()
        assert checksum_of(upload) == expected

    def test_rewinds_the_file_after_reading(self):
        upload = _upload()
        checksum_of(upload)
        assert upload.read() == PDF_BYTES

    def test_works_on_a_plain_bytesio(self):
        buf = io.BytesIO(b"hello world")
        expected = hashlib.sha256(b"hello world").hexdigest()
        assert checksum_of(buf) == expected

    def test_empty_file(self):
        upload = _upload(content=b"", name="empty.pdf")
        expected = hashlib.sha256(b"").hexdigest()
        assert checksum_of(upload) == expected


class TestReExportFromDocuments:
    """The old import path still works so nothing breaks silently."""

    def test_checksum_of_is_importable_from_documents_models(self):
        from peopleos.apps.documents.models import checksum_of as re_exported

        assert re_exported is checksum_of
