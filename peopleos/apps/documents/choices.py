"""What the vault accepts, and how big.

An allowlist, not a blocklist: anything not named here is refused. The reasoning,
and what this deliberately does not protect against, is ADR-0009.
"""

from django.db import models
from django.utils.translation import gettext_lazy as _

#: Declared content type -> (human label, permitted suffixes, magic-number prefixes).
#:
#: The prefixes are what the file must actually begin with. A file is accepted
#: only when its first bytes match one of them, whatever it is called - see
#: ``validators.check_magic_number``.
ALLOWED_UPLOADS: dict[str, tuple[str, tuple[str, ...], tuple[bytes, ...]]] = {
    "application/pdf": ("PDF", (".pdf",), (b"%PDF-",)),
    "image/jpeg": ("JPEG image", (".jpg", ".jpeg"), (b"\xff\xd8\xff",)),
    "image/png": ("PNG image", (".png",), (b"\x89PNG\r\n\x1a\n",)),
}

#: Read far enough to recognise the longest signature above, and no further.
MAGIC_BYTES_READ = 16


class RetentionBasis(models.TextChoices):
    """When the clock on a retention period starts.

    Nothing acts on this yet - deletion is Stage 6.4. It is recorded now because
    it is a fact about the document type that HR knows at the moment they define
    it, and asking for it retrospectively across every type is a worse
    conversation.
    """

    AFTER_EXIT = "AFTER_EXIT", _("after the employee leaves")
    AFTER_ISSUE = "AFTER_ISSUE", _("after the document was issued")
    AFTER_EXPIRY = "AFTER_EXPIRY", _("after the document expires")
    INDEFINITE = "INDEFINITE", _("kept indefinitely")
