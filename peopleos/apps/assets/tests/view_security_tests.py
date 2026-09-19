"""Who may read the register, and who may move things on it.

Two controls throughout. The permission says whether this kind of user touches
the register at all; ``Asset.objects.visible_to`` says which assets - and it
scopes by the entity that **owns** the asset, not by who is carrying it. An
asset belongs to the company that bought it, and somebody who may not see that
company has no business reading its equipment list.

404 and not 403 for an asset out of scope: a 403 would confirm it exists.
"""

import datetime as dt
from unittest import mock

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.assets import services
from peopleos.apps.assets.choices import Condition, WriteOffReason
from peopleos.apps.assets.factories import AssetFactory
from peopleos.apps.assets.models import Asset, AssetIssue
from peopleos.apps.core.factories import EntityFactory
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory
from peopleos.apps.people.models import Person

pytestmark = pytest.mark.django_db

ISSUED = dt.date(2026, 3, 2)


def _hr(client):
    user = UserFactory(role=roles.HR)
    PersonFactory(user=user)
    client.force_login(user)
    return user


def _person_of(entity):
    person = PersonFactory()
    EmploymentFactory(person=person, employer=entity, start_date=dt.date(2026, 1, 12), end_date=None)
    return person


class TestReadingTheRegister:
    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse("assets.AssetListView"))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_an_employee_may_not_read_it(self, client):
        """An equipment list is a list of what everybody has. 403: the wrong
        kind of access, and the page itself is no secret."""
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        client.force_login(person.user)

        assert client.get(reverse("assets.AssetListView")).status_code == 403

    def test_a_team_lead_may(self, client):
        """So that a manager chasing a laptop does not have to ask HR. Which
        assets they see is scope."""
        person = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(person.user)

        assert client.get(reverse("assets.AssetListView")).status_code == 200

    def test_but_may_not_issue_one(self, client):
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        person = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(person.user)

        assert client.get(reverse("assets.IssueAssetView", args=[asset.pk])).status_code == 403

    def test_nor_take_one_back(self, client):
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        person = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(person.user)

        assert client.get(reverse("assets.ReturnAssetView", args=[asset.pk])).status_code == 403

    def test_nor_write_one_off(self, client):
        asset = AssetFactory()
        person = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        client.force_login(person.user)

        assert client.get(reverse("assets.WriteOffAssetView", args=[asset.pk])).status_code == 403

    def test_hr_may_do_all_of_it(self, client):
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        _hr(client)

        assert client.get(reverse("assets.AssetDetailView", args=[asset.pk])).status_code == 200
        assert client.get(reverse("assets.IssueAssetView", args=[asset.pk])).status_code == 200
        assert client.get(reverse("assets.WriteOffAssetView", args=[asset.pk])).status_code == 200
        assert client.get(reverse("assets.AssetCreateView")).status_code == 200


class TestScopeIsTheOwningEntity:
    def test_an_asset_of_an_entity_out_of_scope_is_not_listed(self, client):
        AssetFactory()
        user = _hr(client)

        with mock.patch.object(type(user), "accessible_entity_ids", return_value=frozenset()):
            response = client.get(reverse("assets.AssetListView"))

        assert response.context["rows"] == []

    def test_and_opening_it_is_404_rather_than_403(self, client):
        """403 would confirm it exists."""
        asset = AssetFactory()
        user = _hr(client)

        with mock.patch.object(type(user), "accessible_entity_ids", return_value=frozenset()):
            response = client.get(reverse("assets.AssetDetailView", args=[asset.pk]))

        assert response.status_code == 404

    def test_and_it_cannot_be_issued(self, client):
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        person = _person_of(entity)
        user = _hr(client)

        with mock.patch.object(type(user), "accessible_entity_ids", return_value=frozenset()):
            response = client.post(
                reverse("assets.IssueAssetView", args=[asset.pk]),
                {"person": str(person.pk), "issued_on": "2026-03-02", "condition": Condition.GOOD},
            )

        assert response.status_code == 404
        assert not AssetIssue.objects.exists()

    def test_nor_written_off(self, client):
        asset = AssetFactory()
        user = _hr(client)

        with mock.patch.object(type(user), "accessible_entity_ids", return_value=frozenset()):
            response = client.post(
                reverse("assets.WriteOffAssetView", args=[asset.pk]),
                {"written_off_on": "2026-09-30", "reason": WriteOffReason.LOST},
            )

        assert response.status_code == 404
        asset.refresh_from_db()
        assert asset.is_written_off is False

    def test_somebody_out_of_scope_is_never_offered_as_a_holder(self, client):
        """Scoped in the queryset, not just validated. Somebody out of scope
        should not appear in the dropdown to begin with."""
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        _person_of(entity)
        _hr(client)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.get(reverse("assets.IssueAssetView", args=[asset.pk]))

        assert list(response.context["form"].fields["person"].queryset) == []

    def test_a_person_out_of_scope_has_no_asset_page(self, client):
        entity = EntityFactory(is_legal_employer=True)
        person = _person_of(entity)
        _hr(client)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.get(reverse("assets.PersonAssetsView", args=[person.pk]))

        assert response.status_code == 404

    def test_and_an_asset_out_of_scope_is_left_off_a_person_they_can_see(self, client):
        """The page is scoped by the person, because that is the question being
        asked. Each asset is still only listed if its own entity is visible."""
        entity = EntityFactory(is_legal_employer=True)
        person = _person_of(entity)
        services.issue(asset=AssetFactory(entity=entity), person=person, condition=Condition.GOOD, on=ISSUED)
        user = _hr(client)

        with mock.patch.object(type(user), "accessible_entity_ids", return_value=frozenset()):
            response = client.get(reverse("assets.PersonAssetsView", args=[person.pk]))

        assert response.status_code == 200
        assert response.context["outstanding"] == []

    def test_an_inactive_account_sees_nothing(self):
        AssetFactory()

        assert Asset.objects.visible_to(UserFactory(is_active=False)).count() == 0

    def test_an_anonymous_one_sees_nothing_either(self):
        from django.contrib.auth.models import AnonymousUser

        AssetFactory()

        assert Asset.objects.visible_to(AnonymousUser()).count() == 0

    def test_a_superuser_sees_everything(self):
        from peopleos.apps.accounts.factories import SuperUserFactory

        AssetFactory()

        assert Asset.objects.visible_to(SuperUserFactory()).count() == 1
