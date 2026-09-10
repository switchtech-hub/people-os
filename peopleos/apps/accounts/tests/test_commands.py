"""The sync_roles management command.

It runs on deploy, so its failure modes matter as much as its success one.
"""

from io import StringIO

from django.contrib.auth.models import Group
from django.core.management import call_command

import pytest

from peopleos.apps.accounts import roles

pytestmark = pytest.mark.django_db


def test_it_reports_each_role_and_its_permission_count():
    out = StringIO()
    call_command("sync_roles", stdout=out)
    output = out.getvalue()

    for role in roles.ALL_ROLES:
        assert role in output
    assert "5 roles synced" in output


def test_it_repairs_a_group_someone_edited_by_hand():
    """The table is the truth; the database is a projection of it."""
    Group.objects.get(name=roles.FINANCE).permissions.clear()

    call_command("sync_roles", stdout=StringIO())

    assert Group.objects.get(name=roles.FINANCE).permissions.count() == len(roles.ROLE_PERMISSIONS[roles.FINANCE])


def test_an_unknown_permission_fails_the_command(monkeypatch):
    monkeypatch.setitem(roles.ROLE_PERMISSIONS, "MADE_UP", ("core.view_unicorn",))
    with pytest.raises(roles.UnknownPermissionError):
        call_command("sync_roles", stdout=StringIO())


def test_allow_missing_lets_it_through(monkeypatch):
    monkeypatch.setitem(roles.ROLE_PERMISSIONS, "MADE_UP", ("core.view_unicorn",))
    out = StringIO()
    call_command("sync_roles", "--allow-missing", stdout=out)
    assert "5 roles synced" in out.getvalue()
