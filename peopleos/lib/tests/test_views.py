"""Shared view infrastructure: health check, entity scoping, sensitive-read logging."""

import uuid

from django.contrib.auth.models import AnonymousUser
from django.http import Http404
from django.test import RequestFactory
from django.views.generic import DetailView, ListView

import pytest

from peopleos.lib.tests.support.models import ScopedThing
from peopleos.lib.views import EntityScopedMixin, HealthCheckView, SensitiveReadLogMixin

pytestmark = pytest.mark.django_db

ENTITY_A = uuid.UUID("11111111-1111-1111-1111-111111111111")
ENTITY_B = uuid.UUID("22222222-2222-2222-2222-222222222222")


class ScopedListView(EntityScopedMixin, ListView):
    model = ScopedThing
    entity_lookup = "entity"


class ScopedDetailView(EntityScopedMixin, DetailView):
    model = ScopedThing
    entity_lookup = "entity"


class LoggedDetailView(SensitiveReadLogMixin, DetailView):
    model = ScopedThing


def _request(user):
    request = RequestFactory().get("/")
    request.user = user
    return request


def _view(view_class, user, **kwargs):
    view = view_class(**kwargs)
    view.request = _request(user)
    view.kwargs = kwargs
    return view


class TestHealthCheck:
    def test_reports_ok_when_the_database_answers(self):
        response = HealthCheckView.as_view()(RequestFactory().get("/health/"))
        assert response.status_code == 200
        assert b'"status": "ok"' in response.content


class TestEntityScoping:
    @pytest.fixture
    def things(self):
        return (
            ScopedThing.objects.create(entity=ENTITY_A, name="mine"),
            ScopedThing.objects.create(entity=ENTITY_B, name="theirs"),
        )

    def test_fails_closed_for_a_user_with_no_entities(self, things, user):
        # Stage 0: accessible_entity_ids() is empty, so a scoped view shows nothing.
        # A security control should be wrong in this direction.
        view = _view(ScopedListView, user)
        assert view.get_queryset().count() == 0

    def test_fails_closed_for_an_anonymous_user(self, things):
        view = _view(ScopedListView, AnonymousUser())
        assert view.get_queryset().count() == 0

    def test_shows_only_the_users_own_entity(self, things, user, monkeypatch):
        monkeypatch.setattr(type(user), "accessible_entity_ids", lambda self: frozenset({ENTITY_A}))
        view = _view(ScopedListView, user)

        assert [t.name for t in view.get_queryset()] == ["mine"]

    def test_get_object_denies_another_entity_with_404_not_403(self, things, user, monkeypatch):
        mine, theirs = things
        monkeypatch.setattr(type(user), "accessible_entity_ids", lambda self: frozenset({ENTITY_A}))
        view = _view(ScopedDetailView, user, pk=theirs.pk)

        # 404, not 403: a 403 would confirm the record exists.
        with pytest.raises(Http404):
            view.get_object()

    def test_get_object_allows_the_users_own_entity(self, things, user, monkeypatch):
        mine, _ = things
        monkeypatch.setattr(type(user), "accessible_entity_ids", lambda self: frozenset({ENTITY_A}))
        view = _view(ScopedDetailView, user, pk=mine.pk)

        assert view.get_object() == mine

    def test_a_supplied_queryset_is_still_scoped(self, things, user, monkeypatch):
        _, theirs = things
        monkeypatch.setattr(type(user), "accessible_entity_ids", lambda self: frozenset({ENTITY_A}))
        view = _view(ScopedDetailView, user, pk=theirs.pk)

        # Scoping only get_queryset() would let this through.
        with pytest.raises(Http404):
            view.get_object(queryset=ScopedThing.objects.all())


class TestSensitiveReadLogging:
    def test_reading_a_record_emits_one_log_line_with_ids_only(self, user, caplog):
        thing = ScopedThing.objects.create(entity=ENTITY_A, name="payslip")
        view = _view(LoggedDetailView, user, pk=thing.pk)

        with caplog.at_level("INFO", logger="peopleos.lib.views"):
            assert view.get_object() == thing

        records = [r for r in caplog.records if "sensitive read" in r.getMessage()]
        assert len(records) == 1
        message = records[0].getMessage()
        assert str(thing.pk) in message
        assert "payslip" not in message  # ids, never content
