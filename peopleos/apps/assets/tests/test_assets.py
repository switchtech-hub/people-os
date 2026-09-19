"""The asset register.

Most of what is pinned here is about the register staying true rather than about
it being convenient. A register that can say two people have the same laptop, or
that a laptop came back without saying what state it came back in, is a register
that gets quietly ignored - and then somebody leaves with a machine nobody
chases.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

import pytest

from peopleos.apps.assets import services
from peopleos.apps.assets.choices import Condition, WriteOffReason
from peopleos.apps.assets.factories import AssetFactory, AssetIssueFactory
from peopleos.apps.assets.models import Asset, AssetIssue
from peopleos.apps.core.factories import EntityFactory
from peopleos.apps.people.factories import AssignmentFactory, EmploymentFactory, PersonFactory
from peopleos.lib.models import ImmutableFieldError

pytestmark = pytest.mark.django_db

ISSUED = dt.date(2026, 3, 2)
RETURNED = dt.date(2026, 9, 30)


def _person_of(entity):
    """Somebody who actually works for this entity."""
    person = PersonFactory()
    EmploymentFactory(person=person, employer=entity, start_date=dt.date(2026, 1, 12), end_date=None)
    return person


class TestOneHolderAtATime:
    def test_an_asset_can_be_issued(self):
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        person = _person_of(entity)

        held = services.issue(asset=asset, person=person, condition=Condition.GOOD, on=ISSUED)

        assert held.person == person
        assert asset.current_issue() == held

    def test_it_cannot_go_out_twice(self):
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        services.issue(asset=asset, person=_person_of(entity), condition=Condition.GOOD, on=ISSUED)

        with pytest.raises(ValidationError) as refusal:
            services.issue(asset=asset, person=_person_of(entity), condition=Condition.GOOD, on=ISSUED)

        assert refusal.value.code == "already_issued"

    def test_and_the_database_says_so_too(self):
        """Not the service alone. A race between two HR screens must not be the
        thing that decides who has the laptop."""
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        AssetIssueFactory(asset=asset, person=_person_of(entity), issued_on=ISSUED)

        with pytest.raises(IntegrityError), transaction.atomic():
            AssetIssueFactory(asset=asset, person=_person_of(entity), issued_on=ISSUED)

    def test_it_can_go_out_again_once_it_is_back(self):
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        first = services.issue(asset=asset, person=_person_of(entity), condition=Condition.GOOD, on=ISSUED)
        services.take_back(issue=first, condition=Condition.FAIR, on=RETURNED)

        second = services.issue(
            asset=asset, person=_person_of(entity), condition=Condition.FAIR, on=dt.date(2026, 10, 5)
        )

        assert asset.issues.count() == 2
        assert asset.current_issue() == second

    def test_the_history_is_kept(self):
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        gone = _person_of(entity)
        first = services.issue(asset=asset, person=gone, condition=Condition.NEW, on=ISSUED)
        services.take_back(issue=first, condition=Condition.GOOD, on=RETURNED)

        assert [i.person for i in asset.issues.all()] == [gone]
        assert asset.issues.get().can_be_deleted() is False

    def test_the_issue_half_cannot_be_rewritten_afterwards(self):
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        services.issue(asset=asset, person=_person_of(entity), condition=Condition.NEW, on=ISSUED)
        held = AssetIssue.objects.get()
        held.condition_at_issue = Condition.BROKEN

        with pytest.raises(ImmutableFieldError):
            held.save()


class TestConditionAtBothEnds:
    def test_the_condition_it_went_out_in_is_recorded(self):
        entity = EntityFactory(is_legal_employer=True)
        held = services.issue(
            asset=AssetFactory(entity=entity), person=_person_of(entity), condition=Condition.NEW, on=ISSUED
        )

        assert held.condition_at_issue == Condition.NEW

    def test_and_the_condition_it_came_back_in(self):
        entity = EntityFactory(is_legal_employer=True)
        held = services.issue(
            asset=AssetFactory(entity=entity), person=_person_of(entity), condition=Condition.NEW, on=ISSUED
        )

        services.take_back(issue=held, condition=Condition.BROKEN, on=RETURNED)

        held.refresh_from_db()
        assert held.condition_at_return == Condition.BROKEN

    def test_a_return_with_no_condition_is_refused(self):
        """Whether it came back broken is the only question anybody asks
        afterwards."""
        entity = EntityFactory(is_legal_employer=True)
        held = services.issue(
            asset=AssetFactory(entity=entity), person=_person_of(entity), condition=Condition.NEW, on=ISSUED
        )

        with pytest.raises(ValidationError) as refusal:
            services.take_back(issue=held, condition="", on=RETURNED)

        assert refusal.value.code == "no_condition"

    def test_the_model_refuses_it_too(self):
        """The layer a data migration or a shell would go round."""
        entity = EntityFactory(is_legal_employer=True)
        held = AssetIssueFactory(asset=AssetFactory(entity=entity), person=_person_of(entity), issued_on=ISSUED)
        held.returned_on = RETURNED

        with pytest.raises(ValidationError, match="condition"):
            held.clean()

    def test_returning_it_twice_is_refused(self):
        entity = EntityFactory(is_legal_employer=True)
        held = services.issue(
            asset=AssetFactory(entity=entity), person=_person_of(entity), condition=Condition.NEW, on=ISSUED
        )
        services.take_back(issue=held, condition=Condition.GOOD, on=RETURNED)

        with pytest.raises(ValidationError) as refusal:
            services.take_back(issue=held, condition=Condition.POOR, on=RETURNED)

        assert refusal.value.code == "already_returned"

    def test_it_cannot_come_back_before_it_went_out(self):
        entity = EntityFactory(is_legal_employer=True)
        held = services.issue(
            asset=AssetFactory(entity=entity), person=_person_of(entity), condition=Condition.NEW, on=ISSUED
        )

        with pytest.raises(ValidationError) as refusal:
            services.take_back(issue=held, condition=Condition.GOOD, on=dt.date(2026, 1, 1))

        assert refusal.value.code == "returned_too_early"

    def test_and_the_model_says_so_as_well(self):
        entity = EntityFactory(is_legal_employer=True)
        held = AssetIssueFactory(asset=AssetFactory(entity=entity), person=_person_of(entity), issued_on=ISSUED)
        held.returned_on = dt.date(2026, 1, 1)
        held.condition_at_return = Condition.GOOD

        with pytest.raises(ValidationError, match="before it went out"):
            held.clean()

    def test_the_last_known_condition_is_the_last_time_anybody_looked(self):
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity, condition_when_registered=Condition.NEW)
        held = services.issue(asset=asset, person=_person_of(entity), condition=Condition.NEW, on=ISSUED)
        services.take_back(issue=held, condition=Condition.POOR, on=RETURNED)

        assert asset.last_known_condition() == Condition.POOR

    def test_and_falls_back_to_registration_where_nobody_ever_has(self):
        asset = AssetFactory(condition_when_registered=Condition.NEW)

        assert asset.last_known_condition() == Condition.NEW

    def test_a_laptop_still_out_does_not_change_the_last_known_condition(self):
        """It is out. Nobody has looked at it since it went."""
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity, condition_when_registered=Condition.NEW)
        services.issue(asset=asset, person=_person_of(entity), condition=Condition.NEW, on=ISSUED)

        assert asset.last_known_condition() == Condition.NEW


class TestCrossingAnEntity:
    def test_issuing_within_the_entity_needs_no_explanation(self):
        entity = EntityFactory(is_legal_employer=True)

        held = services.issue(
            asset=AssetFactory(entity=entity), person=_person_of(entity), condition=Condition.GOOD, on=ISSUED
        )

        assert held.cross_entity_reason == ""

    def test_issuing_across_one_without_a_reason_is_refused(self):
        """Not silently. The register is built around people split across
        entities, so this is recorded rather than prevented - but it is never
        invisible."""
        owner = EntityFactory(name="Owner Ltd", is_legal_employer=True)
        other = EntityFactory(name="Other Ltd", is_legal_employer=True)

        with pytest.raises(ValidationError) as refusal:
            services.issue(
                asset=AssetFactory(entity=owner), person=_person_of(other), condition=Condition.GOOD, on=ISSUED
            )

        assert refusal.value.code == "crosses_an_entity"

    def test_and_goes_through_with_one(self):
        owner = EntityFactory(name="Owner Ltd", is_legal_employer=True)
        other = EntityFactory(name="Other Ltd", is_legal_employer=True)

        held = services.issue(
            asset=AssetFactory(entity=owner),
            person=_person_of(other),
            condition=Condition.GOOD,
            on=ISSUED,
            cross_entity_reason="Shared service; does the Switch books from the CISD office.",
        )

        assert "Shared service" in held.cross_entity_reason

    def test_somebody_assigned_to_the_entity_is_not_crossing_one(self):
        """Employed by CISD, assigned to Switch. They work for both by any test
        that matters to an equipment cupboard."""
        owner = EntityFactory(name="Other Ltd", is_legal_employer=True)
        employer = EntityFactory(name="Owner Ltd", is_legal_employer=True)
        person = _person_of(employer)
        AssignmentFactory(person=person, entity=owner)

        held = services.issue(asset=AssetFactory(entity=owner), person=person, condition=Condition.GOOD, on=ISSUED)

        assert held.cross_entity_reason == ""

    def test_whitespace_is_not_a_reason(self):
        owner = EntityFactory(name="Owner Ltd", is_legal_employer=True)
        other = EntityFactory(name="Other Ltd", is_legal_employer=True)

        with pytest.raises(ValidationError) as refusal:
            services.issue(
                asset=AssetFactory(entity=owner),
                person=_person_of(other),
                condition=Condition.GOOD,
                on=ISSUED,
                cross_entity_reason="   ",
            )

        assert refusal.value.code == "crosses_an_entity"


class TestNothingIsDeleted:
    def test_a_written_off_asset_is_marked_and_stays(self):
        """A laptop that was stolen is not an absence in the register."""
        asset = AssetFactory()

        services.write_off(asset=asset, reason=WriteOffReason.STOLEN, note="Taken from the car.", on=RETURNED)

        asset.refresh_from_db()
        assert Asset.objects.filter(pk=asset.pk).exists()
        assert asset.is_written_off is True
        assert asset.write_off_reason == WriteOffReason.STOLEN

    def test_an_asset_cannot_be_deleted(self):
        assert AssetFactory().can_be_deleted() is False

    def test_a_write_off_with_no_reason_is_refused(self):
        with pytest.raises(ValidationError) as refusal:
            services.write_off(asset=AssetFactory(), reason="", on=RETURNED)

        assert refusal.value.code == "no_reason"

    def test_the_model_refuses_it_too(self):
        asset = AssetFactory()
        asset.written_off_on = RETURNED

        with pytest.raises(ValidationError, match="what happened to it"):
            asset.clean()

    def test_writing_one_off_twice_is_refused(self):
        asset = AssetFactory()
        services.write_off(asset=asset, reason=WriteOffReason.LOST, on=RETURNED)

        with pytest.raises(ValidationError) as refusal:
            services.write_off(asset=asset, reason=WriteOffReason.STOLEN, on=RETURNED)

        assert refusal.value.code == "already_written_off"

    def test_writing_off_something_somebody_still_has_closes_their_issue(self):
        """Otherwise they go on owing a laptop that no longer exists, and the
        leaving checklist blocks on it forever."""
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        person = _person_of(entity)
        services.issue(asset=asset, person=person, condition=Condition.GOOD, on=ISSUED)

        services.write_off(asset=asset, reason=WriteOffReason.STOLEN, on=RETURNED)

        assert services.outstanding_for(person) == []
        assert asset.issues.get().returned_on == RETURNED

    def test_a_written_off_asset_cannot_be_issued(self):
        entity = EntityFactory(is_legal_employer=True)
        asset = AssetFactory(entity=entity)
        services.write_off(asset=asset, reason=WriteOffReason.BEYOND_REPAIR, on=RETURNED)

        with pytest.raises(ValidationError) as refusal:
            services.issue(asset=asset, person=_person_of(entity), condition=Condition.GOOD, on=RETURNED)

        assert refusal.value.code == "written_off"

    def test_an_identifier_cannot_be_reused(self):
        """Two rows with the same serial is the register losing track of which
        machine is which."""
        AssetFactory(identifier="TAG-00001")

        with pytest.raises(IntegrityError), transaction.atomic():
            AssetFactory(identifier="TAG-00001")

    def test_and_cannot_be_changed_once_registered(self):
        """Read back from the database first, which is how anything that would
        actually rewrite one gets hold of it."""
        AssetFactory(identifier="TAG-00001")
        asset = Asset.objects.get(identifier="TAG-00001")
        asset.identifier = "TAG-99999"

        with pytest.raises(ImmutableFieldError):
            asset.save()


class TestReadingTheRegister:
    def test_what_one_person_is_holding(self):
        entity = EntityFactory(is_legal_employer=True)
        person = _person_of(entity)
        services.issue(asset=AssetFactory(entity=entity), person=person, condition=Condition.GOOD, on=ISSUED)
        returned = services.issue(asset=AssetFactory(entity=entity), person=person, condition=Condition.GOOD, on=ISSUED)
        services.take_back(issue=returned, condition=Condition.GOOD, on=RETURNED)

        assert len(services.outstanding_for(person)) == 1

    def test_somebody_else_s_laptop_is_not_theirs(self):
        entity = EntityFactory(is_legal_employer=True)
        person = _person_of(entity)
        services.issue(
            asset=AssetFactory(entity=entity), person=_person_of(entity), condition=Condition.GOOD, on=ISSUED
        )

        assert services.outstanding_for(person) == []

    def test_an_asset_reads_without_naming_who_has_it(self):
        """It reaches logs, and who is carrying what is not a log line's
        business."""
        asset = AssetFactory(description="MacBook Pro 14", identifier="TAG-00042")

        assert str(asset) == "MacBook Pro 14 (TAG-00042)"

    def test_an_issue_reads_without_naming_anybody_either(self):
        entity = EntityFactory(is_legal_employer=True)
        held = services.issue(
            asset=AssetFactory(entity=entity), person=_person_of(entity), condition=Condition.GOOD, on=ISSUED
        )

        assert str(held) == "issued 2026-03-02"

    def test_days_held_counts_to_the_return_or_to_today(self):
        entity = EntityFactory(is_legal_employer=True)
        held = services.issue(
            asset=AssetFactory(entity=entity), person=_person_of(entity), condition=Condition.GOOD, on=ISSUED
        )

        assert held.days_held(on=dt.date(2026, 3, 12)) == 10
        services.take_back(issue=held, condition=Condition.GOOD, on=dt.date(2026, 3, 5))
        assert held.days_held(on=dt.date(2026, 3, 12)) == 3

    def test_the_live_register_leaves_out_what_has_been_written_off(self):
        AssetFactory()
        services.write_off(asset=AssetFactory(), reason=WriteOffReason.LOST, on=RETURNED)

        assert Asset.objects.live().count() == 1

    def test_issued_finds_what_is_out(self):
        entity = EntityFactory(is_legal_employer=True)
        out = AssetFactory(entity=entity)
        AssetFactory(entity=entity)
        person = _person_of(entity)
        services.issue(asset=out, person=person, condition=Condition.GOOD, on=ISSUED)

        assert list(Asset.objects.issued()) == [out]
        assert list(Asset.objects.held_by(person)) == [out]


class TestTheEntityQuestionIsAskedAboutTheRightDay:
    def test_a_leaver_still_holding_a_laptop_did_not_cross_an_entity(self):
        """Asked of today, every asset a leaver still has would look as though
        it was issued across a boundary - putting a spurious explanation on the
        record of exactly the people the register exists to chase."""
        entity = EntityFactory(is_legal_employer=True)
        person = PersonFactory()
        EmploymentFactory(person=person, employer=entity, start_date=dt.date(2026, 1, 12), end_date=RETURNED)

        assert services.crosses_an_entity(AssetFactory(entity=entity), person, on=ISSUED) is False

    def test_and_after_they_have_gone_it_does(self):
        """Which is right: issuing something to somebody who has left really is
        crossing a boundary, and should be said out loud."""
        entity = EntityFactory(is_legal_employer=True)
        person = PersonFactory()
        EmploymentFactory(person=person, employer=entity, start_date=dt.date(2026, 1, 12), end_date=RETURNED)

        assert services.crosses_an_entity(AssetFactory(entity=entity), person, on=dt.date(2026, 12, 1)) is True

    def test_an_employment_that_had_not_started_yet_does_not_count(self):
        entity = EntityFactory(is_legal_employer=True)
        person = PersonFactory()
        EmploymentFactory(person=person, employer=entity, start_date=dt.date(2026, 6, 1), end_date=None)

        assert services.crosses_an_entity(AssetFactory(entity=entity), person, on=ISSUED) is True

    def test_a_properly_returned_issue_passes_the_model_check(self):
        entity = EntityFactory(is_legal_employer=True)
        held = AssetIssueFactory(asset=AssetFactory(entity=entity), person=_person_of(entity), issued_on=ISSUED)
        held.returned_on = RETURNED
        held.condition_at_return = Condition.FAIR

        held.clean()  # does not raise

        assert held.is_outstanding is False
