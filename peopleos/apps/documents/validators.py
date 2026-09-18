"""Server-side checks on an upload. Nothing here trusts the browser.

The order matters. Size is checked before anything reads the file, so an
oversized upload is refused without being pulled into memory. Only then is the
first handful of bytes read, and only then is the name looked at - and the name
is never believed on its own.
"""

from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from peopleos.apps.documents.choices import ALLOWED_UPLOADS, MAGIC_BYTES_READ


def max_upload_bytes() -> int:
    """Configuration, so the ceiling can move without a deployment."""
    return int(getattr(settings, "DOCUMENT_MAX_UPLOAD_BYTES", 10 * 1024 * 1024))


def check_size(upload) -> None:
    """Refused on the declared size, before the file is read.

    Django has the size from the request before the content arrives, so this
    costs nothing and refuses a hundred-megabyte upload without holding it.
    """
    ceiling = max_upload_bytes()
    if upload.size > ceiling:
        raise ValidationError(
            _("That file is %(size)s. The limit is %(limit)s.")
            % {"size": _human_size(upload.size), "limit": _human_size(ceiling)},
            code="too_large",
        )


def check_magic_number(upload) -> str:
    """What the file actually is, from its first bytes. Returns the content type.

    The browser's declared type and the file's extension are both supplied by
    whoever is uploading, so neither decides anything. A file beginning
    ``<html>`` is HTML whatever it is called, and is refused because HTML is not
    in the allowlist - which is the same reason an SVG is refused.
    """
    position = upload.tell()
    upload.seek(0)
    head = upload.read(MAGIC_BYTES_READ)
    upload.seek(position)

    for content_type, (_label, _suffixes, prefixes) in ALLOWED_UPLOADS.items():
        if any(head.startswith(prefix) for prefix in prefixes):
            return content_type

    raise ValidationError(
        _("That is not a kind of file the vault accepts. Allowed: %(allowed)s.")
        % {"allowed": ", ".join(label for label, _s, _p in ALLOWED_UPLOADS.values())},
        code="type_not_allowed",
    )


def check_suffix_agrees(upload, content_type: str) -> None:
    """The name and the contents must tell the same story.

    A PDF named ``.png`` is refused rather than silently corrected. Somebody
    renamed it, and whether that was a mistake or an attempt is not something
    this code can tell - so it stops and says so instead of choosing.
    """
    _label, suffixes, _prefixes = ALLOWED_UPLOADS[content_type]
    suffix = Path(upload.name or "").suffix.lower()
    if suffix not in suffixes:
        raise ValidationError(
            _("The file is a %(actual)s but is named %(suffix)s. Rename it and try again.")
            % {"actual": ALLOWED_UPLOADS[content_type][0], "suffix": suffix or _("with no extension")},
            code="suffix_disagrees",
        )


def validate_upload(upload) -> str:
    """Every check, in the order that refuses soonest. Returns the content type."""
    check_size(upload)
    content_type = check_magic_number(upload)
    check_suffix_agrees(upload, content_type)
    return content_type


def _human_size(count: int) -> str:
    """Bytes as something a person can act on. Never logged - see the module docstring
    in `storage`; a size is not personal data, but the message it appears in may be."""
    if count >= 1024 * 1024:
        return f"{count / (1024 * 1024):.1f} MB"
    if count >= 1024:
        return f"{count / 1024:.0f} KB"
    return f"{count} bytes"
