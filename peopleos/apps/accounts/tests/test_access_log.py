"""Access logging.

The change audit that every model inherits records who *wrote*. This records
who *looked*, which is the only thing that can answer an employee asking who
has been through their file.
"""

import uuid

from django.contrib.contenttypes.models import ContentType
from django.test import RequestFactory
from django.urls import reverse
from django.views.generic import DetailView

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.accounts.mixins import SensitiveReadLogMixin
from peopleos.apps.accounts.models import AccessLog, AppendOnlyError
from peopleos.lib.tests.support.models import ScopedThing

pytestmark = pytest.mark.django_db


class LoggedDetailView(SensitiveReadLogMixin, DetailView):
    model = ScopedThing


def _view(user, obj, **meta):
    request = RequestFactory().get(f"/things/{obj.pk}/", **meta)
    request.user = user
    view = LoggedDetailView()
    view.request = request
    view.kwargs = {"pk": obj.pk}
    return view


class TestRecordingARead:
    def test_reading_a_sensitive_record_writes_exactly_one_row(self):
        user, thing = UserFactory(), ScopedThing.objects.create(name="payslip")

        _view(user, thing).get_object()

        assert AccessLog.objects.count() == 1
        entry = AccessLog.objects.get()
        assert entry.user == user
        assert entry.object_id == thing.pk
        assert entry.content_type == ContentType.objects.get_for_model(thing)
        assert entry.view_name == "LoggedDetailView"

    def test_two_reads_are_two_rows(self):
        user, thing = UserFactory(), ScopedThing.objects.create(name="payslip")
        _view(user, thing).get_object()
        _view(user, thing).get_object()

        assert AccessLog.objects.for_object(thing).count() == 2

    def test_it_records_the_client_address(self):
        user, thing = UserFactory(), ScopedThing.objects.create(name="payslip")
        _view(user, thing, REMOTE_ADDR="41.58.0.9").get_object()

        assert AccessLog.objects.get().ip_address == "41.58.0.9"

    def test_it_prefers_the_forwarded_address_behind_a_proxy(self):
        """Railway sits behind a proxy; REMOTE_ADDR would be the proxy, not the user."""
        user, thing = UserFactory(), ScopedThing.objects.create(name="payslip")
        _view(user, thing, HTTP_X_FORWARDED_FOR="41.58.0.9, 10.0.0.1", REMOTE_ADDR="10.0.0.1").get_object()

        assert AccessLog.objects.get().ip_address == "41.58.0.9"

    def test_an_anonymous_read_records_nothing(self):
        from django.contrib.auth.models import AnonymousUser

        thing = ScopedThing.objects.create(name="payslip")
        _view(AnonymousUser(), thing).get_object()

        assert AccessLog.objects.count() == 0

    def test_the_log_records_the_id_not_the_contents(self):
        """A log of what people read must not itself become a copy of the data."""
        user, thing = UserFactory(), ScopedThing.objects.create(name="secret-payslip")
        _view(user, thing).get_object()

        assert "secret-payslip" not in str(AccessLog.objects.get().__dict__)


class TestItNeverBreaksTheRequest:
    def test_a_failure_to_log_does_not_fail_the_read(self, monkeypatch, caplog):
        """Losing the audit row is the lesser harm; the read already happened."""
        user, thing = UserFactory(), ScopedThing.objects.create(name="payslip")

        def explode(*args, **kwargs):
            raise RuntimeError("database on fire")

        monkeypatch.setattr(AccessLog.objects, "create", explode)

        with caplog.at_level("ERROR", logger="peopleos.apps.accounts.mixins"):
            obj = _view(user, thing).get_object()

        assert obj == thing  # the page still renders
        assert "failed to write access log" in caplog.text

    def test_the_failure_log_names_the_id_not_the_person(self, monkeypatch, caplog):
        user, thing = UserFactory(), ScopedThing.objects.create(name="payslip")
        monkeypatch.setattr(AccessLog.objects, "create", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))

        with caplog.at_level("ERROR", logger="peopleos.apps.accounts.mixins"):
            _view(user, thing).get_object()

        assert str(thing.pk) in caplog.text
        assert "payslip" not in caplog.text


class TestAppendOnly:
    def test_an_entry_cannot_be_edited(self):
        user, thing = UserFactory(), ScopedThing.objects.create(name="payslip")
        _view(user, thing).get_object()

        entry = AccessLog.objects.get()
        entry.view_name = "SomethingElse"
        with pytest.raises(AppendOnlyError, match="cannot be modified"):
            entry.save()

    def test_an_entry_cannot_be_deleted(self):
        user, thing = UserFactory(), ScopedThing.objects.create(name="payslip")
        _view(user, thing).get_object()

        with pytest.raises(AppendOnlyError, match="cannot be deleted"):
            AccessLog.objects.get().delete()

    def test_can_be_deleted_is_false(self):
        user, thing = UserFactory(), ScopedThing.objects.create(name="payslip")
        _view(user, thing).get_object()
        assert AccessLog.objects.get().can_be_deleted() is False

    def test_an_entry_reads_as_who_read_what(self):
        user, thing = UserFactory(email="ada@example.test"), ScopedThing.objects.create(name="x")
        _view(user, thing).get_object()
        assert str(AccessLog.objects.get()).startswith("ada@example.test read ")

    def test_membership_admin_is_superuser_only(self):
        from django.contrib.admin.sites import AdminSite

        from peopleos.apps.accounts.admin import EntityMembershipAdmin
        from peopleos.apps.accounts.factories import SuperUserFactory
        from peopleos.apps.accounts.models import EntityMembership

        admin = EntityMembershipAdmin(EntityMembership, AdminSite())
        for user, expected in ((SuperUserFactory(), True), (UserFactory(), False)):
            request = RequestFactory().get("/admin/")
            request.user = user
            assert admin.has_module_permission(request) is expected

    def test_the_admin_offers_no_add_change_or_delete(self):
        from django.contrib.admin.sites import AdminSite

        from peopleos.apps.accounts.admin import AccessLogAdmin
        from peopleos.apps.accounts.factories import SuperUserFactory

        request = RequestFactory().get("/admin/")
        request.user = SuperUserFactory()
        admin = AccessLogAdmin(AccessLog, AdminSite())

        assert admin.has_module_permission(request) is True
        assert admin.has_add_permission(request) is False
        assert admin.has_change_permission(request) is False
        assert admin.has_delete_permission(request) is False


class TestAccessLogView:
    def _entry(self, thing=None):
        thing = thing or ScopedThing.objects.create(name="payslip")
        _view(UserFactory(), thing).get_object()
        return thing

    def test_it_can_be_narrowed_to_one_record(self, client):
        wanted = self._entry()
        self._entry(ScopedThing.objects.create(name="another"))
        client.force_login(UserFactory(role=roles.HR))

        response = client.get(
            reverse("accounts.AccessLogListView"),
            {"type": "libsupport.scopedthing", "id": str(wanted.pk)},
        )
        assert [e.object_id for e in response.context["entries"]] == [wanted.pk]
        assert response.context["filtered"] is True

    def test_an_unknown_record_type_yields_nothing_rather_than_everything(self, client):
        self._entry()
        client.force_login(UserFactory(role=roles.HR))

        response = client.get(
            reverse("accounts.AccessLogListView"),
            {"type": "nosuch.model", "id": str(uuid.uuid4())},
        )
        assert list(response.context["entries"]) == []

    def test_a_malformed_id_yields_nothing_rather_than_an_error(self, client):
        self._entry()
        client.force_login(UserFactory(role=roles.HR))

        response = client.get(
            reverse("accounts.AccessLogListView"),
            {"type": "libsupport.scopedthing", "id": "not-a-uuid"},
        )
        assert response.status_code == 200
        assert list(response.context["entries"]) == []

    def test_the_query_count_does_not_grow_with_the_number_of_entries(self, client):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        client.force_login(UserFactory(role=roles.HR))
        self._entry()
        with CaptureQueriesContext(connection) as small:
            client.get(reverse("accounts.AccessLogListView"))

        for _ in range(15):
            self._entry()
        with CaptureQueriesContext(connection) as large:
            client.get(reverse("accounts.AccessLogListView"))

        assert len(large) == len(small)
