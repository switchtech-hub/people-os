"""Tests for ProjectBaseModel: identity, audit trail, immutability, locking."""

import uuid

import pytest

from peopleos.lib.middleware import set_current_user
from peopleos.lib.models import ConcurrentEditError, ImmutableFieldError
from peopleos.lib.tests.support.models import Widget

pytestmark = pytest.mark.django_db


class TestIdentity:
    def test_primary_key_is_a_uuid(self):
        widget = Widget.objects.create(serial="SN-1")
        assert isinstance(widget.pk, uuid.UUID)

    def test_two_records_do_not_have_adjacent_identifiers(self):
        # Sequential ids would leak headcount and allow enumeration.
        first, second = Widget.objects.create(serial="SN-1"), Widget.objects.create(serial="SN-2")
        assert first.pk != second.pk


class TestAuditTrail:
    def test_created_and_modified_user_are_set_from_the_current_user(self, user):
        set_current_user(user)
        widget = Widget.objects.create(serial="SN-1")

        assert widget.created_user == user
        assert widget.modified_user == user

    def test_modified_user_changes_but_created_user_does_not(self, user, other_user):
        set_current_user(user)
        widget = Widget.objects.create(serial="SN-1")

        set_current_user(other_user)
        widget.label = "updated"
        widget.save()
        widget.refresh_from_db()

        assert widget.created_user == user
        assert widget.modified_user == other_user

    def test_audit_users_are_null_when_there_is_no_current_user(self):
        widget = Widget.objects.create(serial="SN-1")
        assert widget.created_user is None
        assert widget.modified_user is None

    def test_timestamps_are_populated(self):
        widget = Widget.objects.create(serial="SN-1")
        assert widget.created_date is not None
        assert widget.modified_date is not None

    def test_update_fields_still_records_the_modifying_user(self, user, other_user):
        set_current_user(user)
        widget = Widget.objects.create(serial="SN-1")

        set_current_user(other_user)
        widget.label = "updated"
        widget.save(update_fields=["label"])
        widget.refresh_from_db()

        assert widget.modified_user == other_user


class TestImmutability:
    def test_an_immutable_field_cannot_be_changed_after_creation(self):
        widget = Widget.objects.create(serial="SN-1")
        reloaded = Widget.objects.get(pk=widget.pk)
        reloaded.serial = "SN-2"

        with pytest.raises(ImmutableFieldError, match="serial"):
            reloaded.save()

    def test_a_mutable_field_can_be_changed(self):
        widget = Widget.objects.create(serial="SN-1")
        reloaded = Widget.objects.get(pk=widget.pk)
        reloaded.label = "fine"
        reloaded.save()

        assert Widget.objects.get(pk=widget.pk).label == "fine"

    def test_setting_an_immutable_field_to_the_same_value_is_allowed(self):
        widget = Widget.objects.create(serial="SN-1")
        reloaded = Widget.objects.get(pk=widget.pk)
        reloaded.serial = "SN-1"
        reloaded.save()  # no exception

    def test_immutability_is_not_checked_on_an_instance_never_loaded_from_the_db(self):
        widget = Widget.objects.create(serial="SN-1")
        widget.serial = "SN-2"
        widget.save()  # in-memory instance has no loaded state to compare against

    def test_an_immutable_foreign_key_cannot_be_changed(self):
        """A FK loads as <name>_id, and the check used to look for <name>.

        It found nothing to compare and silently protected nothing - which is
        the worst way for a control like this to fail, because everything looks
        configured.
        """
        from peopleos.lib.tests.support.models import ScopedThing

        first, second = ScopedThing.objects.create(name="a"), ScopedThing.objects.create(name="b")
        widget = Widget.objects.create(serial="SN-1", origin=first)

        reloaded = Widget.objects.get(pk=widget.pk)
        reloaded.origin = second
        with pytest.raises(ImmutableFieldError, match="origin"):
            reloaded.save()

    def test_setting_an_immutable_foreign_key_to_the_same_value_is_allowed(self):
        from peopleos.lib.tests.support.models import ScopedThing

        thing = ScopedThing.objects.create(name="a")
        widget = Widget.objects.create(serial="SN-1", origin=thing)

        reloaded = Widget.objects.get(pk=widget.pk)
        reloaded.origin = thing
        reloaded.save()  # no exception

    def test_deferred_load_does_not_break_the_check(self):
        widget = Widget.objects.create(serial="SN-1")
        partial = Widget.objects.only("id", "label", "version").get(pk=widget.pk)
        partial.label = "fine"
        partial.save()


class TestOptimisticLocking:
    def test_version_starts_at_one(self):
        assert Widget.objects.create(serial="SN-1").version == 1

    def test_version_increments_on_each_save(self):
        widget = Widget.objects.create(serial="SN-1")
        reloaded = Widget.objects.get(pk=widget.pk)
        reloaded.label = "a"
        reloaded.save()

        assert Widget.objects.get(pk=widget.pk).version == 2

    def test_a_stale_write_is_rejected(self):
        widget = Widget.objects.create(serial="SN-1")
        first = Widget.objects.get(pk=widget.pk)
        second = Widget.objects.get(pk=widget.pk)

        first.label = "phibi's edit"
        first.save()

        second.label = "funso's edit"
        with pytest.raises(ConcurrentEditError):
            second.save()

    def test_the_first_writer_wins_and_the_record_is_unchanged_by_the_loser(self):
        widget = Widget.objects.create(serial="SN-1")
        first = Widget.objects.get(pk=widget.pk)
        second = Widget.objects.get(pk=widget.pk)

        first.label = "kept"
        first.save()
        second.label = "discarded"
        with pytest.raises(ConcurrentEditError):
            second.save()

        assert Widget.objects.get(pk=widget.pk).label == "kept"

    def test_reloading_after_a_conflict_allows_the_write(self):
        widget = Widget.objects.create(serial="SN-1")
        Widget.objects.get(pk=widget.pk).save()

        reloaded = Widget.objects.get(pk=widget.pk)
        reloaded.label = "second attempt"
        reloaded.save()

        assert Widget.objects.get(pk=widget.pk).label == "second attempt"

    def test_update_fields_still_bumps_the_version(self):
        widget = Widget.objects.create(serial="SN-1")
        reloaded = Widget.objects.get(pk=widget.pk)
        reloaded.label = "a"
        reloaded.save(update_fields=["label"])

        assert Widget.objects.get(pk=widget.pk).version == 2

    def test_an_instance_whose_version_was_deferred_saves_without_checking(self):
        # Loaded with .defer("version"), so there is nothing to compare against.
        # The save must still succeed rather than crash.
        widget = Widget.objects.create(serial="SN-1")
        partial = Widget.objects.defer("version").get(pk=widget.pk)
        partial.label = "saved anyway"
        partial.save()

        assert Widget.objects.get(pk=widget.pk).label == "saved anyway"


class TestDeletionPolicy:
    def test_business_records_are_not_deletable_by_default(self):
        assert Widget.objects.create(serial="SN-1").can_be_deleted() is False
