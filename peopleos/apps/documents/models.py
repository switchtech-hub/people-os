"""The document vault.

A document here is not an attachment. It is what the Group produces when the
National Industrial Court asks whether due process was followed, and the
fair-hearing doctrine turns on being able to show the query letter, the response
and the decision. A vault that can lose one of the three is worse than no vault,
because it looks authoritative.

Two consequences run through this module. Nothing is ever deleted or replaced in
place - a new version supersedes the old and both remain, in the order they
arrived. And every file carries a checksum taken at upload, so the question "is
this the file that was uploaded in March" has an answer that does not depend on
trusting the filesystem.
"""

import hashlib

from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.apps.documents.choices import ExpiryKind, RetentionBasis
from peopleos.apps.documents.storage import upload_to
from peopleos.apps.people.choices import ContractType
from peopleos.lib.models import ProjectBaseModel

#: Read the file in pieces when checksumming. A contract is small; a scanned
#: passport is not, and neither should be held in memory twice.
CHECKSUM_CHUNK = 64 * 1024


class DocumentTypeQuerySet(models.QuerySet):
    def active(self) -> "DocumentTypeQuerySet":
        return self.filter(is_active=True)

    def required_for(self, contract_type: str) -> "DocumentTypeQuerySet":
        """The types somebody on this kind of contract must have on file."""
        return self.active().filter(is_mandatory=True, applies_to__contains=[contract_type])


class DocumentType(ProjectBaseModel):
    """Configuration, not a list in the code.

    Which documents the Group files is a fact about the Group that HR owns and
    changes without asking anybody. Adding one is a row, not a deployment - which
    is the only reason the list will ever be kept accurate.
    """

    name = models.CharField(max_length=120, unique=True, verbose_name=_("name"))
    description = models.CharField(max_length=255, blank=True, verbose_name=_("description"))
    expires = models.BooleanField(
        default=False,
        verbose_name=_("expires"),
        help_text=_("Whether a document of this type carries an expiry date worth alerting on."),
    )
    is_mandatory = models.BooleanField(
        default=False,
        verbose_name=_("mandatory"),
        help_text=_("Whether somebody on an applicable contract must have one on file."),
    )
    applies_to = ArrayField(
        models.CharField(max_length=20, choices=ContractType.choices),
        default=list,
        blank=True,
        verbose_name=_("applies to contract types"),
        help_text=_("Leave empty to apply to everybody."),
    )
    retention_basis = models.CharField(
        max_length=20,
        choices=RetentionBasis.choices,
        default=RetentionBasis.AFTER_EXIT,
        verbose_name=_("retention starts"),
    )
    retention_years = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name=_("retention (years)"),
        help_text=_("Recorded now; nothing deletes anything until Stage 6.4."),
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("in use"),
        help_text=_("Retire a type rather than removing it. Documents already filed keep their type."),
    )

    objects = DocumentTypeQuerySet.as_manager()

    class Meta:
        verbose_name = _("document type")
        verbose_name_plural = _("document types")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def can_be_deleted(self) -> bool:
        """Documents point at their type, and a type is part of what they mean."""
        return False


class DocumentQuerySet(models.QuerySet):
    def current(self) -> "DocumentQuerySet":
        """Only the newest version of each thing.

        A superseded document is still evidence and still readable; it is simply
        not the one that is in force.
        """
        return self.filter(superseded_by__isnull=True)

    def visible_to(self, user) -> "DocumentQuerySet":
        """Follows the visibility of the person the document is about.

        A document is never more visible than its subject. Whether the reader may
        see documents *at all* is a permission, and separate - both apply.
        """
        from peopleos.apps.people.models import Person

        return self.filter(person__in=Person.objects.visible_to(user))


class Document(ProjectBaseModel):
    """One file, filed against one person, never altered after it arrives.

    ``created_user`` from ``ProjectBaseModel`` is who uploaded it. There is no
    second "uploaded by" field: two fields that must agree eventually will not.
    """

    person = models.ForeignKey(
        "people.Person",
        on_delete=models.PROTECT,
        related_name="documents",
        verbose_name=_("person"),
    )
    document_type = models.ForeignKey(
        DocumentType,
        on_delete=models.PROTECT,
        related_name="documents",
        verbose_name=_("type"),
    )
    file = models.FileField(upload_to=upload_to, max_length=255, verbose_name=_("file"))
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
        help_text=_("Taken at upload. How the file is shown to be the one that was filed."),
    )
    issued_on = models.DateField(null=True, blank=True, verbose_name=_("issued on"))
    expires_on = models.DateField(null=True, blank=True, verbose_name=_("expires on"))
    superseded_by = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="supersedes",
        verbose_name=_("superseded by"),
    )
    note = models.CharField(max_length=255, blank=True, verbose_name=_("note"))

    objects = DocumentQuerySet.as_manager()

    class Meta:
        verbose_name = _("document")
        verbose_name_plural = _("documents")
        ordering = ["-created_date"]
        indexes = [
            models.Index(fields=["person", "-created_date"], name="document_person_recent_idx"),
            models.Index(fields=["expires_on"], name="document_expiry_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(expires_on__isnull=True)
                | models.Q(issued_on__isnull=True)
                | models.Q(expires_on__gte=models.F("issued_on")),
                name="document_expires_after_issue",
            ),
        ]

    def __str__(self) -> str:
        """Deliberately no filename. A filename can name a disciplinary process,
        and this string ends up in the admin, in messages and in logs."""
        return f"{self.document_type} for {self.person}"

    def can_be_deleted(self) -> bool:
        return False

    def clean(self) -> None:
        super().clean()
        if self.superseded_by_id and self.superseded_by_id == self.pk:
            raise ValidationError({"superseded_by": _("A document cannot supersede itself.")})

    @property
    def is_current(self) -> bool:
        return self.superseded_by_id is None


def checksum_of(upload) -> str:
    """SHA-256 of an uploaded file, read in pieces and rewound afterwards."""
    position = upload.tell()
    upload.seek(0)
    digest = hashlib.sha256()
    for chunk in iter(lambda: upload.read(CHECKSUM_CHUNK), b""):
        digest.update(chunk)
    upload.seek(position)
    return digest.hexdigest()


class ExpiryAlertQuerySet(models.QuerySet):
    def about(self, obj, kind: str | None = None) -> "ExpiryAlertQuerySet":
        from django.contrib.contenttypes.models import ContentType

        found = self.filter(content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk)
        return found.filter(kind=kind) if kind else found


class ExpiryAlert(ProjectBaseModel):
    """A record that somebody was warned, not only an email that was sent.

    The whole step turns on this table existing. An engine that decides what to
    send by looking at the calendar sends nothing when it misses a day, and
    sends everything twice when it runs twice. An engine that decides by looking
    at what it has already recorded does neither, and can be run every hour by
    anything that can run a command.

    It is also the answer to "nobody told me". A warning that left no trace is
    indistinguishable from one that was never sent.

    Generic rather than a foreign key to ``Document`` on purpose. Step 3.3 puts
    contract ends and probation ends through the same engine, and the roadmap
    asks that adding a kind of expiring thing take no change to the sending
    code. ``AccessLog`` already records "something happened to this object" the
    same way, so this is the house pattern rather than a new one.
    """

    content_type = models.ForeignKey(
        "contenttypes.ContentType",
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name=_("record type"),
    )
    object_id = models.UUIDField(verbose_name=_("record"))
    subject = GenericForeignKey("content_type", "object_id")

    kind = models.CharField(
        max_length=20,
        choices=ExpiryKind.choices,
        default=ExpiryKind.DOCUMENT,
        verbose_name=_("kind of deadline"),
    )
    threshold_days = models.PositiveSmallIntegerField(
        verbose_name=_("days before expiry"),
        help_text=_("Which warning this is. One row per threshold, per kind, per thing."),
    )
    expires_on = models.DateField(
        verbose_name=_("expires on"),
        help_text=_("Copied in, so the record still reads correctly if the date is later corrected."),
    )
    sent_to = models.EmailField(blank=True, verbose_name=_("sent to"))
    emailed = models.BooleanField(
        default=True,
        verbose_name=_("an email was sent"),
        help_text=_(
            "False when this threshold had already been overtaken by a nearer one "
            "before anything ran - recorded so it is not warned about later, but "
            "nobody was emailed twice about the same document in one run."
        ),
    )

    objects = ExpiryAlertQuerySet.as_manager()

    class Meta:
        verbose_name = _("expiry alert")
        verbose_name_plural = _("expiry alerts")
        ordering = ["-created_date"]
        constraints = [
            # What makes running the command twice harmless. Not a convention,
            # not a check in the code that somebody can route around later - the
            # database will not hold a second warning at the same threshold
            # about the same thing.
            models.UniqueConstraint(
                fields=["content_type", "object_id", "kind", "threshold_days"],
                name="one_alert_per_threshold_per_kind_per_thing",
            ),
        ]
        indexes = [
            models.Index(fields=["content_type", "object_id"], name="expiryalert_subject_idx"),
        ]

    def __str__(self) -> str:
        """No filename and no person's name: this reaches logs and the admin."""
        return f"{self.get_kind_display()}: {self.threshold_days}-day warning, {self.expires_on}"

    def can_be_deleted(self) -> bool:
        """Deleting one would make the same warning send again, and would erase
        the evidence that somebody was told."""
        return False
