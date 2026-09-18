"""Test factories for documents.

Never real staff data, and never a real file off this machine - every fixture
here is bytes constructed in the test, so nothing personal can be committed by
accident.
"""

import factory
import factory.django

from peopleos.apps.documents.choices import RetentionBasis
from peopleos.apps.documents.models import Document, DocumentType
from peopleos.apps.people.factories import PersonFactory

#: The smallest thing that is genuinely a PDF as far as the magic-number check
#: is concerned. Tests that care about content build their own.
PDF_BYTES = b"%PDF-1.4\n%%EOF\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 24
HTML_BYTES = b"<html><script>alert(1)</script></html>"
SVG_BYTES = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


class DocumentTypeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = DocumentType
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"Document type {n}")
    expires = False
    is_mandatory = False
    applies_to = factory.List([])
    retention_basis = RetentionBasis.AFTER_EXIT
    retention_years = 7
    is_active = True


class DocumentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Document

    person = factory.SubFactory(PersonFactory)
    document_type = factory.SubFactory(DocumentTypeFactory)
    file = factory.django.FileField(data=PDF_BYTES, filename="filed.pdf")
    original_filename = "filed.pdf"
    content_type = "application/pdf"
    size_bytes = len(PDF_BYTES)
    checksum = "0" * 64
