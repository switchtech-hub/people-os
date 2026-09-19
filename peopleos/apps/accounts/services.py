"""Withdrawing access without destroying the record of it.

``access_application`` exists for exactly this. Every audit row in the system is
anchored to a user id, so deleting the account of somebody who has left takes
the trail with it - and the questions asked after somebody leaves are precisely
the ones about what was true while they were here.

What ends is the permission to use the application. The account, the access log
and the register entry all remain.
"""

import datetime as dt

from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.accounts.models import AccessRevocation, User
from peopleos.apps.accounts.roles import ALL_ROLES
from peopleos.lib.log import getLogger

logger = getLogger(__name__)

ACCESS = "access_application"


def has_access(user: User) -> bool:
    """Whether this account can still use the application.

    Asked of a fresh instance every time. Django caches permissions on the
    user object for the life of a request, and a check that ran against a
    cached copy would report access somebody no longer has - which, on the one
    screen whose whole purpose is confirming access is gone, is the worst
    possible place to be wrong.
    """
    return User.objects.get(pk=user.pk).has_perm(f"accounts.{ACCESS}")


@transaction.atomic
def revoke_access(*, user: User, by=None, reason: str = "", on: dt.date | None = None) -> AccessRevocation:
    """Take away the ability to sign in and use the application.

    Removes the role group and any directly granted ``access_application``.
    Both, because a permission granted the second way survives losing the first
    and would leave somebody quietly still holding it.

    Deliberately not ``is_active = False``. That stops authentication, which
    sounds stronger and is worse: an account that cannot authenticate cannot be
    distinguished later from one that never existed, and django-axes lockouts,
    password resets and the login log all behave differently around it. One
    switch, in one place, so that "has access been withdrawn" has one answer.
    """
    on = on or timezone.localdate()
    if not has_access(user):
        raise ValidationError(_("That account no longer has access."), code="already_revoked")

    role_held = user.role or ""
    user.groups.remove(*Group.objects.filter(name__in=ALL_ROLES))
    user.user_permissions.remove(*Permission.objects.filter(content_type__app_label="accounts", codename=ACCESS))
    logger.info("access revoked", extra={"user_id": str(user.pk), "role_held": role_held})
    return AccessRevocation.objects.create(user=user, role_held=role_held, revoked_on=on, revoked_by=by, reason=reason)
