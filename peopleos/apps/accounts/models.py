"""User accounts.

The custom user model exists in Stage 0 rather than Stage 1 for one reason:
``AUTH_USER_MODEL`` must be set before the first migration is ever applied. Changing it
afterwards means rebuilding the database.

Roles, entity membership and the access log arrive in Stage 1.
"""

from __future__ import annotations

import uuid
from typing import Any

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class UserManager(BaseUserManager):
    """Manager for a user identified by email rather than a username."""

    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra: Any) -> "User":
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra: Any) -> "User":
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def get_by_natural_key(self, username: str | None) -> "User":
        """Look up by email, case-insensitively.

        Addresses are lowercased on save, but the authentication backend looks up
        whatever the user typed. Without this, "Ada@..." fails to find "ada@...".
        """
        return self.get(**{f"{self.model.USERNAME_FIELD}__iexact": username})

    def create_superuser(self, email: str, password: str | None = None, **extra: Any) -> "User":
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        if extra.get("is_staff") is not True or extra.get("is_superuser") is not True:
            raise ValueError("A superuser must have is_staff and is_superuser set.")
        return self._create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """A person who can sign in.

    Distinct from ``people.Person`` (Stage 2), which is the HR record. Not everyone with
    a record needs a login, and not every login is a member of staff.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, verbose_name=_("identifier"))
    email = models.EmailField(unique=True, verbose_name=_("email address"))
    full_name = models.CharField(max_length=255, verbose_name=_("full name"))
    is_active = models.BooleanField(default=True, verbose_name=_("active"))
    is_staff = models.BooleanField(default=False, verbose_name=_("admin site access"))
    date_joined = models.DateTimeField(default=timezone.now, verbose_name=_("date joined"))

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")
        ordering = ["email"]
        permissions = [
            # Granted to every role. Revoking it suspends someone's access
            # without deleting the account or losing the audit trail their
            # user id anchors.
            ("access_application", _("Can sign in and use People OS")),
        ]

    def __str__(self) -> str:
        return self.email

    def save(self, *args: Any, **kwargs: Any) -> None:
        # Email is the identity. Case must never create a second account.
        self.email = self.email.lower().strip()
        super().save(*args, **kwargs)

    def accessible_entity_ids(self) -> frozenset:
        """Entities this user may see.

        Stage 0 returns nothing, so every entity-scoped view is empty. That is
        deliberate: a security control should fail closed. **Stage 1.2 replaces this**
        with a lookup over ``EntityMembership``, and the test that asserts the empty
        default is replaced at the same time.
        """
        return frozenset()
