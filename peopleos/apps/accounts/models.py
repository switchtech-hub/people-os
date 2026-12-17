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

from peopleos.lib.models import ProjectBaseModel


class AppendOnlyError(Exception):
    """Raised on any attempt to change or remove a write-once record."""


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
    must_change_password = models.BooleanField(
        default=False,
        verbose_name=_("must change password"),
        help_text=_("When set, the user is redirected to the password-change page on every request until they set a new password."),
    )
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

    @property
    def role(self) -> str | None:
        """The single role this user holds, or None.

        Roles are Django groups. A user holds at most one - see
        ``docs/01-ARCHITECTURE.md`` section 5 for why it is global rather than
        per-entity.
        """
        from peopleos.apps.accounts.roles import ALL_ROLES

        return next((g.name for g in self.groups.all() if g.name in ALL_ROLES), None)

    @property
    def has_staff_record(self) -> bool:
        """Whether anybody on the register is this account.

        Having a login and having a staff record are different things. An
        administrator has one and not the other, and so does anybody whose
        record has not been created yet. Offering them "My record" is offering
        them a link to a 404.

        ``hasattr`` is the idiom for a reverse one-to-one that may be absent:
        the descriptor raises rather than returning None.
        """
        return hasattr(self, "person")

    def assign_role(self, role: str) -> None:
        """Give this user exactly this role, removing any other."""
        from django.contrib.auth.models import Group

        from peopleos.apps.accounts.roles import ALL_ROLES

        if role not in ALL_ROLES:
            raise ValueError(f"{role!r} is not a role. Expected one of {', '.join(ALL_ROLES)}.")
        self.groups.remove(*Group.objects.filter(name__in=ALL_ROLES).exclude(name=role))
        self.groups.add(Group.objects.get(name=role))

    def accessible_entity_ids(self) -> frozenset:
        """Entities this user may see. Fails closed.

        * A user who is inactive, or holds no role, sees nothing.
        * HR, Finance and the Executive Director see every active entity - their
          remit is the group, and requiring them to be enrolled in each entity
          separately would be a membership list nobody remembers to update.
        * Everyone else sees the entities they are explicitly a member of.

        A superuser sees everything, which is what being a superuser means in
        Django; it is stated here rather than left to be discovered.
        """
        from peopleos.apps.accounts.roles import GROUP_WIDE_ROLES
        from peopleos.apps.core.models import Entity

        if not self.is_active:
            return frozenset()
        if self.is_superuser or self.role in GROUP_WIDE_ROLES:
            return frozenset(Entity.objects.active().values_list("pk", flat=True))
        return frozenset(self.entity_memberships.filter(entity__is_active=True).values_list("entity_id", flat=True))


class EntityMembership(ProjectBaseModel):
    """Which entities a user may see.

    Only meaningful for roles that are not group-wide: HR, Finance and the
    Executive Director see every entity by virtue of their role, so they do not
    need rows here. An employee or a team lead does.
    """

    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="entity_memberships",
        verbose_name=_("user"),
    )
    entity = models.ForeignKey(
        "core.Entity",
        on_delete=models.PROTECT,
        related_name="memberships",
        verbose_name=_("entity"),
    )

    class Meta:
        verbose_name = _("entity membership")
        verbose_name_plural = _("entity memberships")
        constraints = [
            models.UniqueConstraint(fields=["user", "entity"], name="unique_user_entity_membership"),
        ]
        ordering = ["entity__name"]

    def __str__(self) -> str:
        return f"{self.user} \u2192 {self.entity}"


class Invitation(ProjectBaseModel):
    """One invitation to set a password and start using People OS.

    A row per send, not per user. Resending writes another, so the record
    answers "how many times was this person asked, by whom, and where did it
    go" - which matters when somebody says they never received it.

    ``sent_to`` is stored rather than read back off the user, because an
    address can be corrected afterwards and the question a month later is where
    the message actually went.

    No token is held here. The link is built from Django's password-reset
    token, which is derived from the password hash and the last login, so it
    stops working the moment it is used. Storing a token would mean holding
    something that grants access to an account.
    """

    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="invitations",
        verbose_name=_("user"),
    )
    sent_to = models.EmailField(verbose_name=_("sent to"))

    class Meta:
        verbose_name = _("invitation")
        verbose_name_plural = _("invitations")
        ordering = ["-created_date"]

    def __str__(self) -> str:
        return f"{self.sent_to} on {self.created_date:%d %b %Y}"

    def can_be_deleted(self) -> bool:
        """An invitation is evidence that access was granted."""
        return False


class ReadOutcome(models.TextChoices):
    """Whether the reader actually got the record.

    Without this a refused attempt and a successful read look identical in the
    table, and the page that answers "who has seen my file" would name somebody
    who was turned away. That is a worse answer than saying nothing.
    """

    GRANTED = "GRANTED", _("read")
    DENIED = "DENIED", _("refused")


class AccessLogQuerySet(models.QuerySet):
    def for_object(self, obj) -> "AccessLogQuerySet":
        """Every recorded read of one particular record."""
        from django.contrib.contenttypes.models import ContentType

        return self.filter(content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk)


class AccessLog(ProjectBaseModel):
    """Who read a sensitive record, and when.

    Distinct from the change audit that every model gets from
    ``ProjectBaseModel``. That records who *wrote*; this records who *looked*.
    Only the second one can answer an employee asking who has been through
    their file, and it does not come for free.

    **Append-only.** A row is written once and never edited or removed - an
    audit trail that can be quietly tidied is not an audit trail. Enforced on
    the model rather than only in the admin, so no code path can do it either.
    """

    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="access_log_entries",
        verbose_name=_("read by"),
    )
    content_type = models.ForeignKey(
        "contenttypes.ContentType",
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name=_("record type"),
    )
    object_id = models.UUIDField(verbose_name=_("record"))
    outcome = models.CharField(
        max_length=10,
        choices=ReadOutcome.choices,
        default=ReadOutcome.GRANTED,
        verbose_name=_("outcome"),
        help_text=_(
            "A refused attempt is recorded too. Somebody working through record "
            "identifiers is the clearest signal of an insider problem this system "
            "can produce, and it is invisible if only successes are kept."
        ),
    )
    view_name = models.CharField(max_length=200, verbose_name=_("view"))
    path = models.CharField(max_length=255, blank=True, verbose_name=_("path"))
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name=_("IP address"))

    objects = AccessLogQuerySet.as_manager()

    class Meta:
        verbose_name = _("access log entry")
        verbose_name_plural = _("access log")
        ordering = ["-created_date"]
        indexes = [
            models.Index(fields=["content_type", "object_id"], name="accesslog_object_idx"),
            models.Index(fields=["-created_date"], name="accesslog_recent_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.user} read {self.content_type} {self.object_id}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise AppendOnlyError("Access log entries cannot be modified once written.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> None:
        raise AppendOnlyError("Access log entries cannot be deleted.")

    def can_be_deleted(self) -> bool:
        return False


class AccessRevocation(ProjectBaseModel):
    """Access withdrawn from an account that still exists.

    The account is never deleted. Every audit row in the system is anchored to a
    user id, and the questions asked after somebody leaves are exactly the ones
    about what they did while they were here - so what ends is the permission to
    use the application, not the record of having used it.

    ``role_held`` is kept because revoking removes the role group and the role
    is the only thing that says what they were. Somebody rehired in March needs
    it back, and reconstructing it from memory is how a returning intern ends up
    with HR's permissions.

    Append-only, like the access log it sits beside. A revocation that can be
    tidied away is not evidence that access was withdrawn.
    """

    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="access_revocations",
        verbose_name=_("account"),
    )
    role_held = models.CharField(
        max_length=40,
        blank=True,
        verbose_name=_("role at the time"),
        help_text=_("What they held when access was withdrawn. Blank if they held none."),
    )
    revoked_on = models.DateField(verbose_name=_("withdrawn on"))
    revoked_by = models.ForeignKey(
        "people.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="access_revocations_made",
        verbose_name=_("withdrawn by"),
    )
    reason = models.CharField(max_length=200, blank=True, verbose_name=_("reason"))

    immutable_fields = ("user", "role_held", "revoked_on", "revoked_by")

    class Meta:
        verbose_name = _("access revocation")
        verbose_name_plural = _("access revocations")
        ordering = ["-revoked_on"]

    def __str__(self) -> str:
        """No email: this reaches logs."""
        return f"access withdrawn {self.revoked_on}"

    def can_be_deleted(self) -> bool:
        return False
