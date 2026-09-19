"""Working the register through the actual screens.

The rules have their own tests in ``test_assets.py`` and the access controls in
``view_security_tests.py``. What is pinned here is that somebody can register a
laptop, give it out, take it back and write it off without the system letting
them skip the part that makes the register worth keeping.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.assets import services
from peopleos.apps.assets.choices import AssetCategory, Condition, WriteOffReason
from peopleos.apps.assets.factories import AssetFactory
from peopleos.apps.assets.models import Asset, AssetIssue
from peopleos.apps.core.factories import EntityFactory
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

ISSUED = dt.date(2026, 3, 2)
RETURNED = dt.date(2026, 9, 30)


def _hr(client):
    user = UserFactory(role=roles.HR)
    PersonFactory(user=user)
    client.force_login(user)
    return user


def _person_of(entity):
    person = PersonFactory()
    EmploymentFactory(person=person, employer=entity, start_date=dt.date(2026, 1, 12), end_date=None)
    return person


class TestRegisteringOne:
    def test_it_lands_on_the_register(self, client):
        _hr(client)
        entity = EntityFactory(is_legal_employer=True)

        response = client.post(
            reverse("assets.AssetCreateView"),
            {
                "entity": str(entity.pk),
                "category": AssetCategory.LAPTOP,
                "description": "MacBook Pro 14",
                "identifier": "TAG-00042",
                "condition_when_registered": Condition.NEW,
            },
        )

        assert response.status_code == 302
        assert Asset.objects.get(identifier="TAG-00042").description == "MacBook Pro 14"

    def test_a_duplicate_tag_comes_back_as_a_message(self, client):
        _hr(client)
        entity = EntityFactory(is_legal_employer=True)
        AssetFactory(entity=entity, identifier="TAG-00042")

        response = client.post(
            reverse("assets.AssetCreateView"),
            {
                "entity": str(entity.pk),
                "category": AssetCategory.LAPTOP,
                "description": "Another one",
                "identifier": "TAG-00042",
                "condition_when_registered": Condition.NEW,
            },
        )

        assert response.status_code == 200
        assert Asset.objects.filter(identifier="TAG-00042").count() == 1


class TestIssuingAndReturning:
    def test_the_whole_round_trip(self, client):
        user = _hr(client)
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        person = _person_of(entity)

        client.post(
            reverse("assets.IssueAssetView", args=[asset.pk]),
            {"person": str(person.pk), "issued_on": "2026-03-02", "condition": Condition.NEW, "note": ""},
        )
        held = AssetIssue.objects.get()
        assert held.person == person
        assert held.issued_by == user.person

        client.post(
            reverse("assets.ReturnAssetView", args=[asset.pk]),
            {"returned_on": "2026-09-30", "condition": Condition.POOR, "note": "Screen hinge loose."},
        )
        held.refresh_from_db()
        assert held.returned_on == RETURNED
        assert held.condition_at_return == Condition.POOR
        assert held.received_by == user.person

    def test_the_form_defaults_to_today_rather_than_a_blank_box(self, client):
        """Most issues and returns happen the day they are recorded, and a
        blank date is how a laptop ends up issued in 1970."""
        _hr(client)
        asset = AssetFactory(entity=EntityFactory(is_legal_employer=True))

        response = client.get(reverse("assets.IssueAssetView", args=[asset.pk]))

        assert response.context["form"].initial["issued_on"] is not None

    def test_issuing_across_an_entity_without_a_reason_comes_back_as_a_message(self, client):
        _hr(client)
        owner = EntityFactory(name="Owner Ltd", is_legal_employer=True)
        asset = AssetFactory(entity=owner)
        outsider = _person_of(EntityFactory(name="Other Ltd", is_legal_employer=True))

        response = client.post(
            reverse("assets.IssueAssetView", args=[asset.pk]),
            {"person": str(outsider.pk), "issued_on": "2026-03-02", "condition": Condition.GOOD},
        )

        assert response.status_code == 200
        assert "say why so it is on the record" in response.content.decode()
        assert not AssetIssue.objects.exists()

    def test_and_goes_through_with_one(self, client):
        _hr(client)
        owner = EntityFactory(name="Owner Ltd", is_legal_employer=True)
        asset = AssetFactory(entity=owner)
        outsider = _person_of(EntityFactory(name="Other Ltd", is_legal_employer=True))

        client.post(
            reverse("assets.IssueAssetView", args=[asset.pk]),
            {
                "person": str(outsider.pk),
                "issued_on": "2026-03-02",
                "condition": Condition.GOOD,
                "cross_entity_reason": "Shared service.",
            },
        )

        assert AssetIssue.objects.get().cross_entity_reason == "Shared service."
        assert "crosses an entity" in client.get(reverse("assets.AssetListView")).content.decode()

    def test_issuing_something_already_out_comes_back_as_a_message(self, client):
        _hr(client)
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        services.issue(asset=asset, person=_person_of(entity), condition=Condition.GOOD, on=ISSUED)

        response = client.post(
            reverse("assets.IssueAssetView", args=[asset.pk]),
            {"person": str(_person_of(entity).pk), "issued_on": "2026-03-02", "condition": Condition.GOOD},
        )

        assert response.status_code == 200
        assert "already out" in response.content.decode()
        assert AssetIssue.objects.count() == 1

    def test_taking_back_something_nobody_has_says_so(self, client):
        _hr(client)
        asset = AssetFactory(entity=EntityFactory(is_legal_employer=True))

        response = client.post(
            reverse("assets.ReturnAssetView", args=[asset.pk]),
            {"returned_on": "2026-09-30", "condition": Condition.GOOD},
        )

        assert response.status_code == 200
        assert "nothing to take back" in response.content.decode()

    def test_a_return_dated_before_the_issue_comes_back_as_a_message(self, client):
        _hr(client)
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        services.issue(asset=asset, person=_person_of(entity), condition=Condition.GOOD, on=ISSUED)

        response = client.post(
            reverse("assets.ReturnAssetView", args=[asset.pk]),
            {"returned_on": "2026-01-01", "condition": Condition.GOOD},
        )

        assert response.status_code == 200
        assert "before it went out" in response.content.decode()


class TestWritingOff:
    def test_it_stays_on_the_register_and_says_what_happened(self, client):
        _hr(client)
        asset = AssetFactory(entity=EntityFactory(is_legal_employer=True), description="MacBook Pro 14")

        client.post(
            reverse("assets.WriteOffAssetView", args=[asset.pk]),
            {"written_off_on": "2026-09-30", "reason": WriteOffReason.STOLEN, "note": "Taken from the car."},
        )

        asset.refresh_from_db()
        assert asset.is_written_off is True
        body = client.get(reverse("assets.AssetListView")).content.decode()
        assert "MacBook Pro 14" in body
        assert "Stolen" in body or "stolen" in body

    def test_writing_one_off_twice_comes_back_as_a_message(self, client):
        _hr(client)
        asset = AssetFactory(entity=EntityFactory(is_legal_employer=True))
        services.write_off(asset=asset, reason=WriteOffReason.LOST, on=RETURNED)

        response = client.post(
            reverse("assets.WriteOffAssetView", args=[asset.pk]),
            {"written_off_on": "2026-09-30", "reason": WriteOffReason.STOLEN},
        )

        assert response.status_code == 200
        assert "already written off" in response.content.decode()


class TestTheRegisterPages:
    def test_an_empty_register_says_so(self, client):
        _hr(client)

        assert "Nothing on the register yet" in client.get(reverse("assets.AssetListView")).content.decode()

    def test_the_list_says_who_has_what(self, client):
        _hr(client)
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        person = _person_of(entity)
        services.issue(asset=asset, person=person, condition=Condition.GOOD, on=ISSUED)

        body = client.get(reverse("assets.AssetListView")).content.decode()

        assert person.display_name in body

    def test_and_says_when_something_is_on_the_shelf(self, client):
        _hr(client)
        AssetFactory(entity=EntityFactory(is_legal_employer=True))

        assert "on the shelf" in client.get(reverse("assets.AssetListView")).content.decode()

    def test_the_detail_page_shows_everywhere_it_has_been(self, client):
        _hr(client)
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        first = _person_of(entity)
        held = services.issue(asset=asset, person=first, condition=Condition.NEW, on=ISSUED)
        services.take_back(issue=held, condition=Condition.FAIR, on=RETURNED)
        second = _person_of(entity)
        services.issue(asset=asset, person=second, condition=Condition.FAIR, on=dt.date(2026, 10, 5))

        response = client.get(reverse("assets.AssetDetailView", args=[asset.pk]))

        body = response.content.decode()
        assert len(response.context["issues"]) == 2
        assert first.display_name in body
        assert second.display_name in body
        assert "still out" in body

    def test_a_never_issued_asset_says_so(self, client):
        _hr(client)
        asset = AssetFactory(entity=EntityFactory(is_legal_employer=True))

        assert "Never issued" in client.get(reverse("assets.AssetDetailView", args=[asset.pk])).content.decode()

    def test_a_written_off_asset_offers_no_actions(self, client):
        _hr(client)
        asset = AssetFactory(entity=EntityFactory(is_legal_employer=True))
        services.write_off(asset=asset, reason=WriteOffReason.BEYOND_REPAIR, on=RETURNED)

        body = client.get(reverse("assets.AssetDetailView", args=[asset.pk])).content.decode()

        assert reverse("assets.IssueAssetView", args=[asset.pk]) not in body
        assert reverse("assets.WriteOffAssetView", args=[asset.pk]) not in body
