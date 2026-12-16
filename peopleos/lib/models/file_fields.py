"""File attachment metadata.

Three models today — ``Document``, ``PolicyVersion`` and the future ``Payslip`` —
carry the same four metadata fields alongside a ``FileField``. Each has a different
``upload_to`` and a different relationship to its subject, so the ``FileField``
itself stays on the concrete model. The metadata, the checksum helper, and the
convention that these fields never change after creation belong in one place.

``ObligationInstance`` carries a similar set prefixed ``receipt_`` and all optional.
It does not fit this abstract without ``db_column`` gymnastics and is left alone.
"""

from __future__ import annotations

import hashlib
from typing import IO

from django.core.files.uploadedfile import UploadedFile
from django.db import models
from django.utils.translation import gettext_lazy as _

#: Read the file in pieces when checksumming. A contract is small; a scanned
#: bundle of payslips may not be.
_CHUNK_SIZE = 8192


def checksum_of(upload: UploadedFile | IO[bytes]) -> str:
    """SHA-256 of an uploaded file, read in pieces and rewound afterwards."""
    sha = hashlib.sha256()
    position = upload.tell()
    upload.seek(0)
    while True:
        chunk = upload.read(_CHUNK_SIZE)
        if not chunk:
            break
        sha.update(chunk)
    upload.seek(position)
    return sha.hexdigest()


class FileFieldsModel(models.Model):
    """Metadata every file-bearing record carries.

    A mixin, not a base: it provides ``original_filename``, ``content_type``,
    ``size_bytes`` and ``checksum`` and nothing else. Concrete models inherit
    their identity (``ProjectBaseModel``, ``EffectiveDatedModel``, …) from the
    project's own hierarchy and mix this in for the file metadata.

    The ``FileField`` itself stays on the concrete model because ``upload_to``
    is model-specific.

    The concrete model should include ``checksum`` in its ``immutable_fields``
    tuple — a changed checksum means a different file, which is a supersede,
    not an edit.
    """

    original_filename = models.CharField(
        max_length=255,
        verbose_name=_("original filename"),
        help_text=_("What it was called when it was uploaded. Shown, never used as a path."),
    )
    content_type = models.CharField(max_length=100, verbose_name=_("content type"))
    size_bytes = models.PositiveIntegerField(verbose_name=_("size in bytes"))
    checksum = models.CharField(
        max_length=64,
        verbose_name=_("SHA-256 checksum"),
    )

    class Meta:
        abstract = True
