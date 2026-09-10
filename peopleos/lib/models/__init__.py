"""Base model infrastructure.

Every business model in People OS inherits :class:`ProjectBaseModel`. It provides:

* a UUID primary key, so record identifiers are not guessable or enumerable
* an automatic audit trail - who created and last modified the row, and when
* write-once field enforcement
* optimistic locking, so two people editing the same record cannot silently
  overwrite one another

See ``DEVELOPMENT_GUIDELINES.md`` section 4 and ``docs/adr/0006-uuid-primary-keys.md``.
"""

from __future__ import annotations

import uuid
from typing import Any

from django.db import models
from django.utils.translation import gettext_lazy as _

from peopleos.lib.middleware import get_current_user


class ConcurrentEditError(Exception):
    """Raised when a record has changed since it was read."""


class ImmutableFieldError(Exception):
    """Raised when a write-once field is modified after creation."""


class ProjectModelManager(models.Manager):
    """Default manager. Subclass it rather than replacing it."""


class SecurityBaseModel(models.Model):
    """UUID primary key and an automatic audit trail.

    ``created_user`` and ``modified_user`` are populated from the thread-local
    current user. Never set them by hand.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        verbose_name=_("identifier"),
    )
    created_user = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
        verbose_name=_("created by"),
    )
    modified_user = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
        verbose_name=_("last modified by"),
    )
    created_date = models.DateTimeField(auto_now_add=True, verbose_name=_("created on"))
    modified_date = models.DateTimeField(auto_now=True, verbose_name=_("last modified on"))

    class Meta:
        abstract = True

    def save(self, *args: Any, **kwargs: Any) -> None:
        user = get_current_user()
        if user is not None:
            if self._state.adding and self.created_user_id is None:
                self.created_user = user
            self.modified_user = user
            update_fields = kwargs.get("update_fields")
            if update_fields is not None:
                kwargs["update_fields"] = set(update_fields) | {"modified_user"}
        super().save(*args, **kwargs)


class FieldImmutabilityControlMixin(models.Model):
    """Enforce write-once fields.

    Declare them on the model::

        class Employment(ProjectBaseModel):
            immutable_fields = ("person", "employer", "start_date")
    """

    immutable_fields: tuple[str, ...] = ()

    class Meta:
        abstract = True

    @classmethod
    def _immutable_attnames(cls) -> dict[str, str]:
        """Declared field name -> the attribute the value actually loads into.

        For a plain field these are the same. For a foreign key they are not:
        ``employer`` loads as ``employer_id``, so a mixin that stashed by the
        declared name found nothing to compare and quietly protected nothing.
        """
        mapping = {}
        for name in cls.immutable_fields:
            try:
                mapping[name] = cls._meta.get_field(name).attname  # type: ignore[attr-defined]
            except Exception:  # pragma: no cover - a name that is not a field
                mapping[name] = name
        return mapping

    @classmethod
    def from_db(cls, db, field_names, values):  # type: ignore[no-untyped-def]
        instance = super().from_db(db, field_names, values)
        instance._loaded_immutables = {
            attname: values[field_names.index(attname)]
            for attname in cls._immutable_attnames().values()
            if attname in field_names
        }
        return instance

    def _check_immutable_fields(self) -> None:
        loaded = getattr(self, "_loaded_immutables", None)
        if not loaded:
            return
        changed = [attname for attname, was in loaded.items() if getattr(self, attname, None) != was]
        if changed:
            raise ImmutableFieldError(
                f"{type(self).__name__}: {', '.join(sorted(changed))} " f"cannot be changed after creation."
            )

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            self._check_immutable_fields()
        super().save(*args, **kwargs)


class ConcurrentEditsCheckingBaseModel(models.Model):
    """Optimistic locking.

    Every save of an existing row bumps ``version`` and asserts nobody else has. Two
    people editing the same salary record cannot silently overwrite one another - the
    second save raises :class:`ConcurrentEditError`.
    """

    version = models.PositiveIntegerField(default=0, editable=False, verbose_name=_("version"))

    class Meta:
        abstract = True

    @classmethod
    def from_db(cls, db, field_names, values):  # type: ignore[no-untyped-def]
        instance = super().from_db(db, field_names, values)
        if "version" in field_names:
            instance._loaded_version = values[field_names.index("version")]
        return instance

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self._state.adding:
            self.version = 1
            super().save(*args, **kwargs)
            self._loaded_version = self.version
            return

        expected = getattr(self, "_loaded_version", None)
        if expected is None:
            # Loaded with .only()/.defer(), or constructed by hand. Cannot check.
            super().save(*args, **kwargs)
            return

        self.version = expected + 1
        claimed = type(self)._base_manager.filter(pk=self.pk, version=expected).update(version=self.version)
        if claimed == 0:
            self.version = expected
            raise ConcurrentEditError(
                f"{type(self).__name__} {self.pk} was modified by someone else. " f"Reload the record and try again."
            )
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"version"}
        super().save(*args, **kwargs)
        self._loaded_version = self.version


class ProjectBaseModel(
    SecurityBaseModel,
    FieldImmutabilityControlMixin,
    ConcurrentEditsCheckingBaseModel,
):
    """Base class for every business entity in People OS."""

    objects = ProjectModelManager()

    class Meta:
        abstract = True

    def can_be_deleted(self) -> bool:
        """Business records are not deleted. Override deliberately, with a reason."""
        return False
