"""Concrete models used only to test peopleos.lib. Never installed outside tests."""

import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.lib.models import ProjectBaseModel
from peopleos.lib.models.effective import EffectiveDatedModel
from peopleos.lib.models.file_fields import FileFieldsModel


class Widget(ProjectBaseModel):
    """Exercises audit fields, immutability and optimistic locking."""

    immutable_fields = ("serial", "origin")

    serial = models.CharField(max_length=50, verbose_name=_("serial"))
    # A foreign key among the immutable fields: it loads as origin_id, which is
    # the case the mixin used to miss entirely.
    origin = models.ForeignKey(
        "libsupport.ScopedThing",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="widgets",
        verbose_name=_("origin"),
    )
    label = models.CharField(max_length=50, blank=True, verbose_name=_("label"))

    class Meta:
        verbose_name = _("widget")


class DatedRate(EffectiveDatedModel):
    """Exercises effective dating."""

    amount = models.DecimalField(max_digits=14, decimal_places=2, verbose_name=_("amount"))

    class Meta:
        verbose_name = _("dated rate")
        ordering = ["-effective_from"]


class ScopedThing(ProjectBaseModel):
    """Exercises EntityScopedMixin without depending on the Entity model."""

    entity = models.UUIDField(default=uuid.uuid4, verbose_name=_("entity"))
    name = models.CharField(max_length=50, verbose_name=_("name"))

    class Meta:
        verbose_name = _("scoped thing")


def _filed_upload_to(instance: "FiledThing", filename: str) -> str:
    return f"test-filed/{filename}"


class FiledThing(FileFieldsModel, ProjectBaseModel):
    """Exercises the file-fields mixin."""

    file = models.FileField(upload_to=_filed_upload_to, max_length=255, verbose_name=_("file"))
    checksum = models.CharField(
        max_length=64,
        verbose_name=_("SHA-256 checksum"),
        help_text=_("Taken at upload."),
    )

    class Meta:
        verbose_name = _("filed thing")
