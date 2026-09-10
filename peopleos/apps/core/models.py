"""Reference data: who the employers are, and how work is organised.

``Entity`` is the load-bearing one. The Group operates as three separately
CAC-registered companies plus a grouping that employs nobody, and
``is_legal_employer`` is what keeps that distinction honest everywhere else:
an employment relationship may only point at a real employer, while the work
itself may be assigned to any entity, the Group included.
"""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.apps.core.choices import NigerianState
from peopleos.lib.models import ProjectBaseModel, ProjectModelManager


class EntityQuerySet(models.QuerySet):
    def legal_employers(self) -> "EntityQuerySet":
        """Entities that actually employ people and file their own returns."""
        return self.filter(is_legal_employer=True, is_active=True)

    def active(self) -> "EntityQuerySet":
        return self.filter(is_active=True)

    def visible_to(self, user) -> "EntityQuerySet":
        """Entities this user may see.

        The scope half of access control. Holding ``core.view_entity`` says a
        user may look at entities in principle; this says which ones. Views need
        both, and the permission alone is never enough.
        """
        if user is None or not user.is_authenticated:
            return self.none()
        return self.filter(pk__in=user.accessible_entity_ids())


class EntityManager(ProjectModelManager.from_queryset(EntityQuerySet)):  # type: ignore[misc]
    pass


class Entity(ProjectBaseModel):
    """A company in the group, or the group itself.

    Three of these are legal employers - CISD, GX Media House and Switch, each
    separately registered with CAC and with FCT-IRS. Greenswitch Group is not:
    it is a grouping that holds group-level objectives and assignments.
    """

    immutable_fields = ("code",)

    name = models.CharField(max_length=120, unique=True, verbose_name=_("name"))
    code = models.CharField(
        max_length=10,
        unique=True,
        verbose_name=_("code"),
        help_text=_("Short identifier used in exports and filenames. Cannot be changed once set."),
    )
    is_legal_employer = models.BooleanField(
        default=False,
        verbose_name=_("is a legal employer"),
        help_text=_("True only for entities that employ staff and file their own statutory returns."),
    )
    is_active = models.BooleanField(default=True, verbose_name=_("active"))

    # Populated only where is_legal_employer is True. Left blank until Finance
    # supplies the real values - an invented TIN is worse than a missing one.
    employer_tin = models.CharField(max_length=30, blank=True, verbose_name=_("employer TIN"))
    paye_state = models.CharField(
        max_length=2,
        blank=True,
        choices=NigerianState.choices,
        verbose_name=_("PAYE registered with"),
        help_text=_("The state internal revenue service this employer files PAYE returns with."),
    )
    pension_employer_code = models.CharField(max_length=30, blank=True, verbose_name=_("pension employer code"))

    objects = EntityManager()

    class Meta:
        verbose_name = _("entity")
        verbose_name_plural = _("entities")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        """An entity that employs nobody must not carry employer registrations."""
        super().clean()
        if not self.is_legal_employer:
            stray = [name for name in ("employer_tin", "paye_state", "pension_employer_code") if getattr(self, name)]
            if stray:
                from django.core.exceptions import ValidationError

                raise ValidationError(
                    {
                        name: _("Only a legal employer can hold this. %(entity)s is not one.") % {"entity": self.name}
                        for name in stray
                    }
                )


class Department(ProjectBaseModel):
    """A function, group-wide.

    Deliberately not scoped to an entity: Research & Data exists in more than one
    company, and duplicating the name per entity would make "everyone in Research
    & Data" a join across rows that mean the same thing. The pairing of entity
    and department belongs on an assignment, from Step 2.3.
    """

    name = models.CharField(max_length=120, unique=True, verbose_name=_("name"))
    is_active = models.BooleanField(default=True, verbose_name=_("active"))

    class Meta:
        verbose_name = _("department")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Location(ProjectBaseModel):
    """A place people work from."""

    name = models.CharField(max_length=120, unique=True, verbose_name=_("name"))
    address = models.TextField(blank=True, verbose_name=_("address"))
    state = models.CharField(max_length=2, choices=NigerianState.choices, verbose_name=_("state"))
    is_active = models.BooleanField(default=True, verbose_name=_("active"))

    class Meta:
        verbose_name = _("location")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name
