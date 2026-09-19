"""Policies, and what they said at the time.

The question asked in a dispute is **what the policy said in March**, not what it
says now. A single model with an editable file answers only the second, and
answers it in a way that looks authoritative - which is worse than not answering
at all.

So a ``Policy`` is a name that survives rewrites and a ``PolicyVersion`` is what
was actually in force over a period. Publishing a new version closes the old one
the day before; nothing is replaced and nothing is overwritten.

**A policy file is deliberately not a ``Document``.** Every row in the vault is
filed against a person and takes its visibility from that person. A policy has no
person to follow, and making ``Document.person`` nullable to accommodate one
would put a hole in the middle of the rule that keeps personal files private.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.apps.compliance.storage import upload_to
from peopleos.lib.models import ProjectBaseModel
from peopleos.lib.models.effective import EffectiveDatedModel


class PolicyQuerySet(models.QuerySet):
    def active(self) -> "PolicyQuerySet":
        return self.filter(is_active=True)

    def published(self) -> "PolicyQuerySet":
        """Policies that have at least one version.

        ``Exists`` rather than ``filter(versions__isnull=False)``: the second
        turns the join into a LEFT OUTER JOIN and matches policies with no
        versions at all, which is the opposite of what it says.
        """
        return self.filter(models.Exists(PolicyVersion.objects.filter(policy=models.OuterRef("pk"))))


class Policy(ProjectBaseModel):
    """A named thing that persists across rewrites.

    "Disciplinary procedure" is one policy however many times it is rewritten.
    Somebody asking whether they breached it needs the version that was in force
    when they did, and that question only has an answer if the name outlives the
    file.
    """

    name = models.CharField(max_length=160, unique=True, verbose_name=_("name"))
    reference = models.CharField(
        max_length=40,
        blank=True,
        verbose_name=_("reference"),
        help_text=_("Whatever HR calls it on paper, if anything. HR-03, or blank."),
    )
    description = models.CharField(max_length=255, blank=True, verbose_name=_("what it covers"))
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("in use"),
        help_text=_("Retire a policy rather than removing it. Versions already published stay readable."),
    )

    objects = PolicyQuerySet.as_manager()

    class Meta:
        verbose_name = _("policy")
        verbose_name_plural = _("policies")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def can_be_deleted(self) -> bool:
        """Somebody was disciplined under it. That does not stop being true."""
        return False

    def current_version(self, on: dt.date | None = None) -> "PolicyVersion | None":
        """What was in force on a given day, or today.

        A method rather than a flag. A boolean gets out of step the first time
        somebody publishes a version dated last month, and the answer it gives
        then is wrong in the one situation the model exists for.
        """
        from django.utils import timezone

        return self.versions.as_of(on or timezone.localdate()).first()


class PolicyVersion(EffectiveDatedModel):
    """One version of one policy, in force over a period.

    ``effective_to`` is inclusive, the same as everywhere else in this codebase:
    the outgoing version ends the day before the incoming one begins, so no date
    falls in both and none falls in neither.
    """

    policy = models.ForeignKey(Policy, on_delete=models.PROTECT, related_name="versions", verbose_name=_("policy"))
    label = models.CharField(
        max_length=40,
        verbose_name=_("version"),
        help_text=_(
            "Whatever HR's convention is. 1.0, 2026-09, Third edition. Called "
            "``label`` and not ``version`` because every model in this codebase "
            "already has a ``version`` - the optimistic-locking counter on "
            "ProjectBaseModel - and shadowing it silently breaks concurrent-write "
            "protection on this model."
        ),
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
        help_text=_("Taken at upload. How the file is shown to be the one that was published."),
    )
    summary_of_changes = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("what changed"),
        help_text=_(
            "Shown to people when a new version asks for their acknowledgement. "
            "Nobody re-reads forty pages to find the paragraph that moved."
        ),
    )

    immutable_fields = ("policy", "label", "effective_from", "checksum")

    class Meta:
        verbose_name = _("policy version")
        verbose_name_plural = _("policy versions")
        ordering = ["-effective_from"]
        constraints = [
            models.UniqueConstraint(fields=["policy", "label"], name="one_version_label_per_policy"),
            models.CheckConstraint(
                condition=models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=models.F("effective_from")),
                name="policy_version_ends_after_it_starts",
            ),
        ]

    def __str__(self) -> str:
        """No filename: a filename is a display string, not an identifier, and
        this reaches the admin and the logs."""
        return f"{self.policy.name} {self.label}"

    def can_be_deleted(self) -> bool:
        return False

    def clean(self) -> None:
        super().clean()
        if self.superseded_by_id and self.superseded_by_id == self.pk:
            raise ValidationError({"superseded_by": _("A version cannot supersede itself.")})
