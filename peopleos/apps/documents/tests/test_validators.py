"""What the vault refuses, and why.

Every one of these is a file somebody could plausibly upload - not an exotic
attack. The dangerous case is the ordinary-looking one.
"""

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

import pytest

from peopleos.apps.documents.factories import HTML_BYTES, JPEG_BYTES, PDF_BYTES, PNG_BYTES, SVG_BYTES
from peopleos.apps.documents.validators import max_upload_bytes, validate_upload


def _upload(data: bytes, name: str, content_type: str = "application/octet-stream"):
    return SimpleUploadedFile(name, data, content_type=content_type)


class TestWhatIsAccepted:
    @pytest.mark.parametrize(
        "data,name,expected",
        [
            (PDF_BYTES, "contract.pdf", "application/pdf"),
            (PNG_BYTES, "scan.png", "image/png"),
            (JPEG_BYTES, "passport.jpg", "image/jpeg"),
            (JPEG_BYTES, "passport.jpeg", "image/jpeg"),
            (PDF_BYTES, "CONTRACT.PDF", "application/pdf"),
        ],
    )
    def test_the_three_types_the_vault_takes(self, data, name, expected):
        assert validate_upload(_upload(data, name)) == expected

    def test_the_type_returned_is_the_one_the_bytes_say(self):
        """Not the one the browser declared. The browser is the uploader."""
        upload = _upload(PDF_BYTES, "contract.pdf", content_type="image/png")

        assert validate_upload(upload) == "application/pdf"

    def test_the_file_is_left_where_the_caller_had_it(self):
        """Validation reads the first bytes. Anything after it - the checksum,
        the write to storage - must not find the file half-consumed."""
        upload = _upload(PDF_BYTES, "contract.pdf")

        validate_upload(upload)

        assert upload.read() == PDF_BYTES


class TestWhatIsRefused:
    def test_html_dressed_as_a_pdf(self):
        """The case the roadmap names. A file is whatever its first bytes say."""
        with pytest.raises(ValidationError) as caught:
            validate_upload(_upload(HTML_BYTES, "contract.pdf"))

        assert caught.value.code == "type_not_allowed"

    def test_an_svg_whatever_it_is_called(self):
        """An SVG rendered inline runs JavaScript in the origin that holds
        everybody's identity documents."""
        for name in ("logo.svg", "logo.png", "logo.pdf"):
            with pytest.raises(ValidationError):
                validate_upload(_upload(SVG_BYTES, name))

    def test_html_whatever_it_is_called(self):
        for name in ("page.html", "page.pdf", "page.jpg"):
            with pytest.raises(ValidationError):
                validate_upload(_upload(HTML_BYTES, name))

    def test_a_real_pdf_with_the_wrong_extension(self):
        """Refused rather than quietly corrected. Somebody renamed it, and this
        code cannot tell whether that was a slip or an attempt."""
        with pytest.raises(ValidationError) as caught:
            validate_upload(_upload(PDF_BYTES, "contract.png"))

        assert caught.value.code == "suffix_disagrees"

    def test_a_file_with_no_extension_at_all(self):
        with pytest.raises(ValidationError) as caught:
            validate_upload(_upload(PDF_BYTES, "contract"))

        assert caught.value.code == "suffix_disagrees"

    def test_an_empty_file(self):
        with pytest.raises(ValidationError) as caught:
            validate_upload(_upload(b"", "empty.pdf"))

        assert caught.value.code == "type_not_allowed"

    def test_a_zip_archive_which_is_what_docx_is(self):
        """Office formats are ZIPs, so a magic number can only say "a ZIP" and
        not what is inside. Excluded deliberately - ADR-0009."""
        with pytest.raises(ValidationError):
            validate_upload(_upload(b"PK\x03\x04" + b"\x00" * 20, "contract.docx"))


class TestSize:
    @override_settings(DOCUMENT_MAX_UPLOAD_BYTES=1024)
    def test_something_over_the_ceiling(self):
        with pytest.raises(ValidationError) as caught:
            validate_upload(_upload(PDF_BYTES + b"\x00" * 2048, "big.pdf"))

        assert caught.value.code == "too_large"

    @override_settings(DOCUMENT_MAX_UPLOAD_BYTES=1024)
    def test_the_message_says_what_the_limit_is(self):
        """Being told "too large" without being told the limit is being told
        nothing you can act on."""
        with pytest.raises(ValidationError) as caught:
            validate_upload(_upload(PDF_BYTES + b"\x00" * 2048, "big.pdf"))

        assert "1 KB" in caught.value.messages[0]

    @override_settings(DOCUMENT_MAX_UPLOAD_BYTES=1024)
    def test_size_is_refused_before_the_contents_are_read(self):
        """An oversized upload must not be pulled through the type check first.

        The bytes here are not a PDF, so if size were checked second this would
        fail as the wrong type instead.
        """
        with pytest.raises(ValidationError) as caught:
            validate_upload(_upload(b"\x00" * 4096, "big.pdf"))

        assert caught.value.code == "too_large"

    def test_the_ceiling_is_configuration(self):
        assert max_upload_bytes() == 10 * 1024 * 1024

        with override_settings(DOCUMENT_MAX_UPLOAD_BYTES=123):
            assert max_upload_bytes() == 123


class TestTheSizeIsReadable:
    """A limit nobody can picture is a limit nobody can work to."""

    @pytest.mark.parametrize(
        "ceiling,expected",
        [(10 * 1024 * 1024, "10.0 MB"), (2048, "2 KB"), (500, "500 bytes")],
    )
    def test_the_limit_is_shown_in_units_a_person_uses(self, ceiling, expected):
        with override_settings(DOCUMENT_MAX_UPLOAD_BYTES=ceiling):
            with pytest.raises(ValidationError) as caught:
                validate_upload(_upload(PDF_BYTES + b"\x00" * (ceiling + 1), "big.pdf"))

        assert expected in caught.value.messages[0]
