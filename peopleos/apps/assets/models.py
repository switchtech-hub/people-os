"""The asset register.

It exists for one moment: somebody leaving with a laptop. An asset register kept
separately from offboarding is an asset register that is wrong, because the only
time anybody reliably thinks about the hardware is on the way out.

Two decisions run through it.

**Condition is never a column somebody edits.** It is recorded against an event -
registration, issue, return - so that "what condition is it in" is answerable as
"this, when somebody last actually looked, on this date". A mutable field cannot
say when it was last true.

**Nothing is deleted.** A laptop that was stolen is not an absence in the
register; it is a laptop that was stolen, with a date and a reason, because the
question asked afterwards is what happened to it.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.apps.assets.choices import AssetCategory, Condition, WriteOffReason
from peopleos.lib.models import ProjectBaseModel


class AssetQuerySet(models.QuerySet):
    def live(self) -> "AssetQuerySet":
        """Everything not written off."""
        return self.filter(written_off_on__isnull=True)

    def issued(self) -> "AssetQuerySet":
        """Assets somebody currently has.

        ``Exists`` and not ``filter(issues__returned_on__isnull=True)``. That
        version turns the join into a LEFT OUTER JOIN and matches every asset
        that has *never* been issued as well, because the all-null row satisfies
        ``IS NULL`` - so a register of two laptops, one out, would report both
        as out.
        """
        return self.filter(models.Exists(AssetIssue.objects.filter(asset=models.OuterRef("pk"), returned_on=None)))

    def held_by(self, person) -> "AssetQuerySet":
        return self.filter(
            models.Exists(AssetIssue.objects.filter(asset=models.OuterRef("pk"), person=person, returned_on=None))
        )

    def visible_to(self, user) -> "AssetQuerySet":
        """Scoped by the entity that owns the asset, not by who holds it.

        An asset belongs to the company that bought it. Somebody who may not see
        an entity has no business reading its equipment list either, whoever
        happens to be carrying it today.
        """
        if user is None or not user.is_authenticated or not user.is_active:
            return self.none()
        if user.is_superuser:
            return self.all()
        return self.filter(entity_id__in=user.accessible_entity_ids())


class Asset(ProjectBaseModel):
    """One piece of equipment, owned by one entity."""

    entity = models.ForeignKey(
        "core.Entity",
        on_delete=models.PROTECT,
        related_name="assets",
        verbose_name=_("owned by"),
        help_text=_("The company that bought it, which is not always the company the holder works for."),
    )
    category = models.CharField(max_length=20, choices=AssetCategory.choices, verbose_name=_("kind"))
    description = models.CharField(
        max_length=160,
        verbose_name=_("description"),
        help_text=_("What somebody would call it out loud. “MacBook Pro 14, space grey”."),
    )
    identifier = models.CharField(
        max_length=80,
        unique=True,
        verbose_name=_("serial or tag"),
        help_text=_("What distinguishes this one from the identical one on the next desk."),
    )
    acquired_on = models.DateField(null=True, blank=True, verbose_name=_("acquired"))
    condition_when_registered = models.CharField(
        max_length=12, choices=Condition.choices, verbose_name=_("condition when registered")
    )
    written_off_on = models.DateField(null=True, blank=True, verbose_name=_("written off"))
    write_off_reason = models.CharField(
        max_length=20, choices=WriteOffReason.choices, blank=True, verbose_name=_("what happened to it")
    )
    write_off_note = models.CharField(max_length=255, blank=True, verbose_name=_("note"))

    immutable_fields = ("entity", "identifier", "condition_when_registered")

    objects = AssetQuerySet.as_manager()

    class Meta:
        verbose_name = _("asset")
        verbose_name_plural = _("assets")
        ordering = ["entity__name", "category", "description"]
        indexes = [models.Index(fields=["entity", "category"], name="asset_entity_idx")]

    def __str__(self) -> str:
        """Description and tag, no holder. This reaches logs, and who is
        carrying what is not a log line's business."""
        return f"{self.description} ({self.identifier})"

    def can_be_deleted(self) -> bool:
        """A laptop that was stolen is not an absence in the register."""
        return False

    def clean(self) -> None:
        super().clean()
        if self.written_off_on and not self.write_off_reason:
            raise ValidationError(
                {"write_off_reason": _("Say what happened to it. A write-off with no reason explains nothing.")}
            )

    @property
    def is_written_off(self) -> bool:
        return self.written_off_on is not None

    def current_issue(self) -> "AssetIssue | None":
        """Who has it now, if anybody."""
        return self.issues.filter(returned_on__isnull=True).select_related("person").first()

    def last_known_condition(self) -> str:
        """Condition the last time anybody actually looked at it.

        Falls back to registration, which is the last time anybody looked if it
        has never been issued.
        """
        returned = self.issues.filter(returned_on__isnull=False).order_by("-returned_on").first()
        if returned is not None and returned.condition_at_return:
            return returned.condition_at_return
        return self.condition_when_registered


class AssetIssueQuerySet(models.QuerySet):
    def outstanding(self) -> "AssetIssueQuerySet":
        return self.filter(returned_on__isnull=True)

    def for_person(self, person) -> "AssetIssueQuerySet":
        return self.filter(person=person)


class AssetIssue(ProjectBaseModel):
    """One period during which one person held one asset.

    Append-only in the sense that matters: a row is never removed and its issue
    half is never rewritten. Returning it fills in the return half, which is the
    only edit the model allows.
    """

    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, related_name="issues", verbose_name=_("asset"))
    person = models.ForeignKey(
        "people.Person", on_delete=models.PROTECT, related_name="assets_held", verbose_name=_("issued to")
    )
    issued_on = models.DateField(verbose_name=_("issued"))
    issued_by = models.ForeignKey(
        "people.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assets_issued",
        verbose_name=_("issued by"),
    )
    condition_at_issue = models.CharField(
        max_length=12, choices=Condition.choices, verbose_name=_("condition when issued")
    )
    cross_entity_reason = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("why it crosses an entity"),
        help_text=_(
            "Filled in only where the asset belongs to an entity the holder does not work for. "
            "Ordinary for shared-service people; it is recorded rather than prevented, so that "
            "it never happens silently."
        ),
    )
    returned_on = models.DateField(null=True, blank=True, verbose_name=_("returned"))
    received_by = models.ForeignKey(
        "people.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assets_received",
        verbose_name=_("received by"),
    )
    condition_at_return = models.CharField(
        max_length=12, choices=Condition.choices, blank=True, verbose_name=_("condition when returned")
    )
    note = models.CharField(max_length=255, blank=True, verbose_name=_("note"))

    immutable_fields = ("asset", "person", "issued_on", "issued_by", "condition_at_issue")

    objects = AssetIssueQuerySet.as_manager()

    class Meta:
        verbose_name = _("asset issue")
        verbose_name_plural = _("asset issues")
        ordering = ["-issued_on"]
        constraints = [
            # One holder at a time, enforced by the database rather than by the
            # service alone. Two people cannot both have the laptop, and a race
            # between two HR screens must not be the thing that decides it.
            models.UniqueConstraint(
                fields=["asset"],
                condition=models.Q(returned_on__isnull=True),
                name="one_holder_per_asset",
            ),
        ]
        indexes = [models.Index(fields=["person", "returned_on"], name="assetissue_person_idx")]

    def __str__(self) -> str:
        """No name: this reaches logs."""
        return f"issued {self.issued_on}"

    def can_be_deleted(self) -> bool:
        return False

    def clean(self) -> None:
        super().clean()
        if self.returned_on and self.returned_on < self.issued_on:
            raise ValidationError({"returned_on": _("It cannot come back before it went out.")})
        if self.returned_on and not self.condition_at_return:
            raise ValidationError(
                {"condition_at_return": _("Record what condition it came back in. That is the point of the return.")}
            )

    @property
    def is_outstanding(self) -> bool:
        return self.returned_on is None

    def days_held(self, on: dt.date) -> int:
        return max(((self.returned_on or on) - self.issued_on).days, 0)
