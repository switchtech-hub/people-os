"""Effective-dated records.

Anything that changes over time is a dated row, never an overwritten field - salary,
cadre, role, entity, reporting line. Each of those is evidence in a promotion case, an
audit or a tribunal, and "what did we pay this person in March" must have an answer.

**Convention: ``effective_to`` is inclusive.** A record with
``effective_from=2026-01-01`` and ``effective_to=2026-03-31`` applies *on* 31 March and
not on 1 April. This matches how HR describes it, and it is tested at both boundaries.

``effective_to = NULL`` means "still current".
"""

from __future__ import annotations

import datetime as dt

from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.lib.models import ProjectBaseModel, ProjectModelManager


class EffectiveDatedQuerySet(models.QuerySet):
    """Queryset helpers for dated records."""

    def current(self) -> "EffectiveDatedQuerySet":
        """Rows with no end date."""
        return self.filter(effective_to__isnull=True)

    def as_of(self, when: dt.date) -> "EffectiveDatedQuerySet":
        """Rows in force on ``when``. ``effective_to`` is inclusive."""
        return self.filter(effective_from__lte=when).filter(
            models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=when)
        )


class EffectiveDatedManager(ProjectModelManager.from_queryset(EffectiveDatedQuerySet)):  # type: ignore[misc]
    """Default manager for effective-dated models."""


class EffectiveDatedModel(ProjectBaseModel):
    """A record that applies over a period of time."""

    effective_from = models.DateField(verbose_name=_("effective from"))
    effective_to = models.DateField(null=True, blank=True, verbose_name=_("effective to"))
    superseded_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="supersedes",
        verbose_name=_("superseded by"),
    )

    objects = EffectiveDatedManager()

    class Meta:
        abstract = True
        ordering = ["-effective_from"]

    def is_current(self) -> bool:
        """True when this record has not been closed."""
        return self.effective_to is None

    def applies_on(self, when: dt.date) -> bool:
        """True when this record is in force on ``when``."""
        if when < self.effective_from:
            return False
        return self.effective_to is None or when <= self.effective_to
