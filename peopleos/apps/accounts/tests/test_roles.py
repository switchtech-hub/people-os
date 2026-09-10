"""The role x permission matrix.

This file is the specification. When HR changes who may do what, this changes
first and the table in ``accounts/roles.py`` follows.
"""

from django.contrib.auth.models import Group, Permission

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import EntityMembershipFactory, SuperUserFactory, UserFactory
from peopleos.apps.accounts.models import User
from peopleos.apps.core.factories import EntityFactory
from peopleos.apps.core.models import Entity

pytestmark = pytest.mark.django_db

#: Every permission named anywhere in the table.
ALL_NAMED_PERMISSIONS = sorted({p for perms in roles.ROLE_PERMISSIONS.values() for p in perms})

#: Every cell of the matrix: one row per (role, permission) pair.
MATRIX = [
    (role, permission, permission in roles.ROLE_PERMISSIONS[role])
    for role in roles.ALL_ROLES
    for permission in ALL_NAMED_PERMISSIONS
]


class TestTheMatrix:
    @pytest.mark.parametrize(
        "role,permission,expected",
        MATRIX,
        ids=[f"{r}-{p}-{'allow' if e else 'deny'}" for r, p, e in MATRIX],
    )
    def test_every_cell(self, role, permission, expected):
        """Walks all {roles} x {permissions} combinations, allow and deny alike."""
        user = UserFactory(role=role, can_access=False)
        # Re-fetch: permission caching on the instance would mask the group.
        user = User.objects.get(pk=user.pk)

        assert user.has_perm(permission) is expected

    def test_the_matrix_is_not_trivially_empty(self):
        """Guards against the parametrisation silently collapsing to nothing."""
        assert len(MATRIX) == len(roles.ALL_ROLES) * len(ALL_NAMED_PERMISSIONS)
        assert len(ALL_NAMED_PERMISSIONS) >= 10

    def test_every_named_permission_actually_exists(self):
        """A typo in the table would otherwise be a permission nobody ever holds."""
        for entry in ALL_NAMED_PERMISSIONS:
            app_label, codename = entry.split(".", 1)
            assert Permission.objects.filter(
                content_type__app_label=app_label, codename=codename
            ).exists(), f"{entry} does not exist"

    def test_nobody_may_create_or_rename_an_employer(self):
        """Entities change through a migration, so the change leaves a trail."""
        for role in roles.ALL_ROLES:
            assert "core.add_entity" not in roles.ROLE_PERMISSIONS[role]
            assert "core.change_entity" not in roles.ROLE_PERMISSIONS[role]
            assert "core.delete_entity" not in roles.ROLE_PERMISSIONS[role]


class TestSyncRoles:
    def test_the_groups_exist_after_migrate_without_anyone_running_a_command(self):
        assert set(Group.objects.values_list("name", flat=True)) >= set(roles.ALL_ROLES)

    def test_every_role_ends_up_holding_exactly_what_the_table_names(self):
        """The receiver tolerates permissions that do not exist yet, because it
        cannot know INSTALLED_APPS order. This is where that tolerance is paid
        for: after migrations, nothing may be missing and nothing extra may
        remain. A typo in the table fails here rather than passing silently.
        """
        for role, expected in roles.ROLE_PERMISSIONS.items():
            held = {
                f"{p.content_type.app_label}.{p.codename}"
                for p in Group.objects.get(name=role).permissions.select_related("content_type")
            }
            assert held == set(expected), f"{role} does not match the table"

    def test_running_it_twice_changes_nothing(self):
        first = roles.sync_roles()
        before = {g.name: set(g.permissions.values_list("pk", flat=True)) for g in Group.objects.all()}

        second = roles.sync_roles()
        after = {g.name: set(g.permissions.values_list("pk", flat=True)) for g in Group.objects.all()}

        assert first == second
        assert before == after

    def test_removing_a_permission_from_the_table_removes_it_from_the_group(self):
        """It sets permissions rather than adding them, so the table stays the truth."""
        group = Group.objects.get(name=roles.HR)
        extra = Permission.objects.get(content_type__app_label="core", codename="delete_location")
        group.permissions.add(extra)
        assert extra in group.permissions.all()

        roles.sync_roles()

        assert extra not in Group.objects.get(name=roles.HR).permissions.all()

    def test_an_unknown_permission_is_an_error_not_a_silent_skip(self):
        with pytest.raises(roles.UnknownPermissionError, match="core.view_unicorn"):
            roles.create_or_modify_group_by_name("MADE_UP", ("core.view_unicorn",))

    def test_allow_missing_lets_a_transitional_state_through(self, monkeypatch):
        monkeypatch.setitem(roles.ROLE_PERMISSIONS, "MADE_UP", ("core.view_unicorn",))
        report = roles.sync_roles(allow_missing=True)
        assert "MADE_UP" not in report
        assert roles.HR in report


class TestAssignRole:
    def test_assigning_a_role_grants_its_permissions(self):
        user = UserFactory(can_access=False, role=roles.FINANCE)
        assert User.objects.get(pk=user.pk).has_perm("core.view_entity")

    def test_a_user_holds_at_most_one_role(self):
        user = UserFactory(can_access=False, role=roles.HR)
        user.assign_role(roles.FINANCE)

        assert user.role == roles.FINANCE
        assert set(user.groups.values_list("name", flat=True)) == {roles.FINANCE}

    def test_a_user_with_no_role_has_none(self):
        assert UserFactory(can_access=False).role is None

    def test_an_unknown_role_is_refused(self):
        with pytest.raises(ValueError, match="not a role"):
            UserFactory().assign_role("SUPREME_LEADER")


class TestEntityScope:
    """Scope is separate from permission: which rows, not whether at all."""

    @pytest.mark.parametrize("role", sorted(roles.GROUP_WIDE_ROLES))
    def test_group_wide_roles_see_every_active_entity(self, role):
        user = UserFactory(role=role)
        assert user.accessible_entity_ids() == frozenset(Entity.objects.active().values_list("pk", flat=True))

    def test_an_employee_sees_only_the_entities_they_belong_to(self):
        user = UserFactory(role=roles.EMPLOYEE)
        cisd = Entity.objects.get(code="CISD")
        EntityMembershipFactory(user=user, entity=cisd)

        assert user.accessible_entity_ids() == frozenset({cisd.pk})

    def test_a_user_with_no_membership_sees_nothing_at_all(self):
        """Not an empty list they can browse - nothing."""
        assert UserFactory(role=roles.EMPLOYEE).accessible_entity_ids() == frozenset()

    def test_an_inactive_user_sees_nothing_whatever_their_role(self):
        user = UserFactory(role=roles.HR, is_active=False)
        assert user.accessible_entity_ids() == frozenset()

    def test_a_deactivated_entity_drops_out_of_scope(self):
        user = UserFactory(role=roles.EMPLOYEE)
        entity = EntityFactory(is_active=False)
        EntityMembershipFactory(user=user, entity=entity)

        assert user.accessible_entity_ids() == frozenset()

    def test_a_superuser_sees_everything(self):
        assert SuperUserFactory().accessible_entity_ids() == frozenset(
            Entity.objects.active().values_list("pk", flat=True)
        )

    def test_membership_reads_as_user_to_entity(self):
        user = UserFactory(email="ada@example.test")
        membership = EntityMembershipFactory(user=user, entity=Entity.objects.get(code="SW"))
        assert str(membership) == "ada@example.test \u2192 Switch"

    def test_a_person_cannot_be_enrolled_in_the_same_entity_twice(self):
        from django.db import IntegrityError

        user = UserFactory()
        entity = EntityFactory()
        EntityMembershipFactory(user=user, entity=entity)
        with pytest.raises(IntegrityError):
            EntityMembershipFactory(user=user, entity=entity)


class TestVisibleTo:
    def test_an_anonymous_visitor_sees_no_entities(self):
        from django.contrib.auth.models import AnonymousUser

        assert Entity.objects.visible_to(AnonymousUser()).count() == 0

    def test_none_is_treated_as_anonymous(self):
        assert Entity.objects.visible_to(None).count() == 0

    def test_hr_sees_all_four(self):
        assert Entity.objects.visible_to(UserFactory(role=roles.HR)).count() == 4

    def test_an_employee_sees_only_their_own(self):
        user = UserFactory(role=roles.EMPLOYEE)
        gx = Entity.objects.get(code="GX")
        EntityMembershipFactory(user=user, entity=gx)

        assert list(Entity.objects.visible_to(user)) == [gx]

    def test_holding_the_permission_is_not_the_same_as_seeing_the_row(self):
        """Finance holds core.view_entity but scope still decides which rows."""
        user = UserFactory(role=roles.FINANCE)
        assert user.has_perm("core.view_entity") is True
        assert Entity.objects.visible_to(user).count() == 4

        user.is_active = False
        assert Entity.objects.visible_to(user).count() == 0
