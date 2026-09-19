"""Assets and the leaving checklist.

This is why the register exists. The only moment anybody reliably thinks about a
laptop is when somebody is leaving, so a register kept separately from
offboarding is a register that is wrong - and a leaving checklist that can be
completed with the laptop still out is a checklist that has made the problem
invisible.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.assets import services as asset_services
from peopleos.apps.assets.choices import Condition, WriteOffReason
from peopleos.apps.assets.factories import AssetFactory
from peopleos.apps.core.factories import EntityFactory
from peopleos.apps.lifecycle import offboarding, services
from peopleos.apps.lifecycle.choices import ItemAction, ItemStatus, LifecycleEvent
from peopleos.apps.lifecycle.factories import TaskTemplateFactory, TaskTemplateItemFactory
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

START = dt.date(2026, 1, 12)
LAST_DAY = dt.date(2026, 9, 30)


def _hr(client):
    user = UserFactory(role=roles.HR)
    PersonFactory(user=user)
    client.force_login(user)
    return user


def _leaver_with_a_laptop(*, description="MacBook Pro 14", give_it=True):
    entity = EntityFactory(is_legal_employer=True)
    person = PersonFactory()
    employment = EmploymentFactory(person=person, employer=entity, start_date=START, end_date=LAST_DAY)
    asset = AssetFactory(entity=entity, description=description)
    if give_it:
        asset_services.issue(asset=asset, person=person, condition=Condition.GOOD, on=START)
    return employment, asset


def _leaving_checklist(employment):
    template = TaskTemplateFactory(name="Leaving", event=LifecycleEvent.LEAVING)
    TaskTemplateItemFactory(
        template=template, title="Get the equipment back", action=ItemAction.RETURN_ASSETS, blocks_completion=True
    )
    return offboarding.start_offboarding(employment=employment, template=template)


class TestOutstandingAssetsBlockTheChecklist:
    def test_the_step_cannot_be_ticked_while_the_laptop_is_out(self):
        employment, _asset = _leaver_with_a_laptop()
        checklist = _leaving_checklist(employment)

        with pytest.raises(ValidationError) as refusal:
            services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert refusal.value.code == "assets_outstanding"

    def test_and_the_refusal_names_the_laptop(self):
        """ "Two assets outstanding" sends somebody to another screen to find out
        which. The whole reason the register sits inside offboarding is that the
        laptop is only ever thought about on the way out."""
        employment, asset = _leaver_with_a_laptop(description="MacBook Pro 14")
        checklist = _leaving_checklist(employment)

        waiting = services.evidence_missing(checklist.items.get())

        assert asset.description in waiting.message
        assert asset.identifier in waiting.message

    def test_it_closes_once_everything_is_back(self):
        employment, asset = _leaver_with_a_laptop()
        checklist = _leaving_checklist(employment)
        asset_services.take_back(issue=asset.current_issue(), condition=Condition.FAIR, on=LAST_DAY)

        services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert checklist.items.get().status == ItemStatus.DONE

    def test_a_leaver_holding_nothing_is_not_blocked(self):
        employment, _asset = _leaver_with_a_laptop(give_it=False)
        checklist = _leaving_checklist(employment)

        services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert checklist.items.get().status == ItemStatus.DONE

    def test_the_whole_checklist_stays_open_while_it_is_out(self):
        """A blocking step. The checklist does not close with the laptop
        still gone."""
        employment, _asset = _leaver_with_a_laptop()
        checklist = _leaving_checklist(employment)

        checklist.refresh_from_db()
        assert checklist.completed_at is None
        assert services.blocking_items(checklist).count() == 1

    def test_a_laptop_written_off_stops_blocking(self):
        """Otherwise the leaver goes on owing a machine that no longer exists
        and the checklist blocks forever."""
        employment, asset = _leaver_with_a_laptop()
        checklist = _leaving_checklist(employment)
        asset_services.write_off(asset=asset, reason=WriteOffReason.STOLEN, on=LAST_DAY)

        services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert checklist.items.get().status == ItemStatus.DONE

    def test_somebody_elses_laptop_does_not_block_this_leaver(self):
        employment, _asset = _leaver_with_a_laptop(give_it=False)
        other_employment, _other = _leaver_with_a_laptop()
        checklist = _leaving_checklist(employment)

        services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert checklist.items.get().status == ItemStatus.DONE
        assert other_employment is not None

    def test_the_step_links_to_what_they_are_holding(self):
        employment, _asset = _leaver_with_a_laptop()
        checklist = _leaving_checklist(employment)

        waiting = services.evidence_missing(checklist.items.get())

        assert waiting.url == reverse("assets.PersonAssetsView", args=[employment.person_id])


class TestThePersonAssetsPage:
    def test_it_lists_what_they_still_have(self, client):
        _hr(client)
        employment, asset = _leaver_with_a_laptop()

        response = client.get(reverse("assets.PersonAssetsView", args=[employment.person_id]))

        assert [held.asset for held in response.context["outstanding"]] == [asset]

    def test_and_what_they_gave_back(self, client):
        _hr(client)
        employment, asset = _leaver_with_a_laptop()
        asset_services.take_back(issue=asset.current_issue(), condition=Condition.FAIR, on=LAST_DAY)

        response = client.get(reverse("assets.PersonAssetsView", args=[employment.person_id]))

        assert response.context["outstanding"] == []
        assert [held.asset for held in response.context["history"]] == [asset]

    def test_somebody_holding_nothing_says_so(self, client):
        _hr(client)
        employment, _asset = _leaver_with_a_laptop(give_it=False)

        response = client.get(reverse("assets.PersonAssetsView", args=[employment.person_id]))

        assert "Nothing outstanding" in response.content.decode()
