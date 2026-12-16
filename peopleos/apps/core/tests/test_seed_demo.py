"""The demo seed.

It is a developer convenience, but it is also the thing a reviewer runs before
deciding whether the system does the right thing - so it has to produce the
shape the walkthrough in docs/09 describes, and it has to refuse to run
anywhere real.
"""

import datetime as dt
import secrets

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

import pytest

from peopleos.apps.accounts.models import AccessLog, User
from peopleos.apps.accounts.roles import EXECUTIVE_DIRECTOR, FINANCE, HR, TEAM_LEAD
from peopleos.apps.assets.models import AssetIssue
from peopleos.apps.documents.models import Document, DocumentType
from peopleos.apps.lifecycle.choices import ItemAction, LifecycleEvent
from peopleos.apps.lifecycle.models import TaskTemplate
from peopleos.apps.people.models import Assignment, Employment, Person, ProfileChangeRequest
from peopleos.apps.people.services import data_quality_exceptions

# Generated rather than written down, so that nothing in this repository is
# shaped like a credential. What matters to these tests is only that the
# command accepts one.
PASSWORD = f"pw-{secrets.token_urlsafe(12)}"

pytestmark = pytest.mark.django_db


@override_settings(DEBUG=False)
def test_it_refuses_to_run_when_debug_is_off():
    """The accounts it creates share one password.

    On anything but a developer's machine that is not a seed script, it is a
    way in.
    """
    with pytest.raises(CommandError, match="ALLOW_DEMO_SEED"):
        call_command("seed_demo", "--password", PASSWORD)

    assert Person.objects.count() == 0


@override_settings(DEBUG=False)
def test_staging_can_seed_but_only_by_saying_so_out_loud(monkeypatch):
    """Staging holding no data cannot be tested by anybody, so this is not a
    flat refusal - but it takes a named variable somebody set on purpose, which
    stays visible in the environment listing afterwards.
    """
    monkeypatch.setenv("ALLOW_DEMO_SEED", "1")

    call_command("seed_demo", "--password", PASSWORD)

    assert Person.objects.count() == 16


class TestWhatItBuilds:
    @pytest.fixture(autouse=True)
    def _debug_on(self, settings):
        settings.DEBUG = True

    def test_it_creates_a_register_with_a_reporting_chain(self):
        call_command("seed_demo", "--password", PASSWORD)

        assert Person.objects.count() == 16
        assert Employment.objects.count() == 16
        # One person is split across two entities, one is assigned nowhere.
        assert Assignment.objects.count() == 16

    def test_every_role_has_somebody_to_sign_in_as(self):
        call_command("seed_demo", "--password", PASSWORD)

        for email, role in [
            ("director@demo.test", EXECUTIVE_DIRECTOR),
            ("hr@demo.test", HR),
            ("finance@demo.test", FINANCE),
            ("lead@demo.test", TEAM_LEAD),
        ]:
            assert User.objects.get(email=email).role == role

        # The account that proves the refusals work holds nothing at all.
        assert User.objects.get(email="norole@demo.test").role is None

    def test_the_people_who_sign_in_are_attached_to_their_own_records(self):
        """Otherwise 'my record' has nothing to show."""
        call_command("seed_demo", "--password", PASSWORD)

        for email in ["director@demo.test", "hr@demo.test", "lead@demo.test", "employee@demo.test"]:
            user = User.objects.get(email=email)
            assert Person.objects.filter(user=user).exists(), email

    def test_somebody_is_split_across_two_entities(self):
        """The case the prototype could not model and the importer could not import."""
        call_command("seed_demo", "--password", PASSWORD)

        person = Person.objects.get(legal_name="Ifeoma Nwosu")
        current = person.assignments.current()
        assert current.count() == 2
        assert sum(a.allocation_percentage for a in current) == 100
        assert {a.entity.code for a in current} == {"CISD", "SW"}

    def test_the_faults_the_walkthrough_promises_are_actually_there(self):
        """docs/09 tells a reviewer what they will see. It has to be true."""
        call_command("seed_demo", "--password", PASSWORD)

        kinds = {e["kind"] for e in data_quality_exceptions()}
        assert {"no_reporting_line", "cross_entity_reporting", "wide_span_of_control", "unassigned"} <= kinds

    def test_there_is_a_change_request_waiting_to_be_decided(self):
        call_command("seed_demo", "--password", PASSWORD)

        assert ProfileChangeRequest.objects.filter(status="PENDING").count() == 2

    def test_running_it_twice_with_reset_leaves_one_register_not_two(self):
        call_command("seed_demo", "--password", PASSWORD)
        call_command("seed_demo", "--reset", "--password", PASSWORD)

        assert Person.objects.count() == 16
        assert User.objects.filter(email__endswith="@demo.test").count() == 8

    def test_it_says_what_to_do_when_the_entities_are_not_there(self):
        """An empty database gives a clear instruction, not a KeyError.

        The entities arrive in a data migration, so this is what a developer
        sees if they seed before they migrate.
        """
        from peopleos.apps.core.models import Entity

        Entity.objects.all().delete()

        with pytest.raises(CommandError, match="Run migrate first"):
            call_command("seed_demo", "--password", PASSWORD)

    def test_reset_works_after_somebody_has_actually_used_the_system(self):
        """This has now failed twice, for two different reasons.

        Every model inheriting ProjectBaseModel points at the user who created
        or last changed it with a PROTECT foreign key, so a demo account cannot
        be deleted while any row it ever touched still refers to it. The access
        log blocked it first; Invitation blocked it again the moment Step 2.7
        introduced one.

        So this does not test one table. It uses the system the way a reviewer
        would - reads a record, writes one, and creates an account - and then
        resets. Anything added later that records who did something will fail
        here rather than in front of whoever is trying to run the walkthrough a
        second time.
        """
        from django.test import Client

        from peopleos.apps.accounts.models import Invitation

        call_command("seed_demo", "--password", PASSWORD)
        person = Person.objects.get(legal_name="Amara Eze")
        hr = User.objects.get(email="hr@demo.test")
        client = Client(SERVER_NAME="localhost")
        client.force_login(hr)

        # Read one record: writes an access log entry.
        assert client.get(f"/people/{person.pk}/").status_code == 200
        # Change one: writes created_user and modified_user on a fresh row.
        assert (
            client.post(
                f"/people/{person.pk}/bank/",
                {"bank_name": "Demo Bank", "account_name": "Amara Eze", "account_number": "0123456789"},
            ).status_code
            == 302
        )
        # Create an account: writes an Invitation that protects its creator.
        unassigned = Person.objects.get(legal_name="Yakubu Musa")
        assert (
            client.post(
                f"/people/{unassigned.pk}/login/",
                {"email": "yakubu.musa@example.test", "role": "EMPLOYEE"},
            ).status_code
            == 302
        )

        assert AccessLog.objects.exists()
        assert Invitation.objects.exists()

        call_command("seed_demo", "--reset", "--password", PASSWORD)

        assert Person.objects.count() == 16
        assert Invitation.objects.count() == 0


class TestEveryRoleCanBeTested:
    """A role nobody can exercise is a role nobody reviews."""

    @pytest.fixture(autouse=True)
    def _debug_on(self, settings):
        settings.DEBUG = True

    def test_somebody_who_reports_to_the_team_lead_has_a_login(self):
        """Without one the team lead's approval queue is permanently empty and
        the single thing that role exists to do cannot be reached."""
        from peopleos.apps.people.models import Assignment

        call_command("seed_demo", "--password", PASSWORD)
        lead = Person.objects.get(legal_name="Tunde Falana")
        reports = Person.objects.filter(pk__in=Assignment.objects.current().filter(reports_to=lead).values("person_id"))

        assert reports.exclude(user=None).exists()

    def test_and_holds_no_more_than_an_ordinary_employee(self):
        call_command("seed_demo", "--password", PASSWORD)
        user = User.objects.get(email="reports.to.lead@demo.test")

        assert user.role == "EMPLOYEE"


class TestTheConfigurationAReviewNeeds:
    """A review needs something to drive. An empty template list means the
    reviewer spends the session creating configuration rather than finding out
    whether the thing works."""

    @pytest.fixture(autouse=True)
    def _debug_on(self, settings):
        settings.DEBUG = True

    @pytest.fixture(autouse=True)
    def _seeded(self, _debug_on):
        call_command("seed_demo", "--password", PASSWORD)

    def test_there_is_a_joining_checklist_and_a_leaving_one(self):
        assert TaskTemplate.objects.for_event(LifecycleEvent.JOINING).count() == 1
        assert TaskTemplate.objects.for_event(LifecycleEvent.LEAVING).count() == 1

    def test_both_are_named_as_drafts(self):
        """They are placeholders for an answer nobody has given. A template
        that does not say so gets taken for the policy."""
        assert all("draft" in name.lower() for name in TaskTemplate.objects.values_list("name", flat=True))

    def test_the_leaving_list_carries_the_two_steps_that_cannot_be_ticked_by_hand(self):
        """The ones the Stage 5 review turns on. Both block completion."""
        leaving = TaskTemplate.objects.get(event=LifecycleEvent.LEAVING)
        blocking = leaving.items.filter(blocks_completion=True)

        assert {item.action for item in blocking} == {ItemAction.REVOKE_ACCESS, ItemAction.RETURN_ASSETS}

    def test_the_joining_list_points_at_a_document_and_at_the_invitation_flow(self):
        joining = TaskTemplate.objects.get(event=LifecycleEvent.JOINING)

        assert joining.items.filter(document_type__name="Signed contract").exists()
        assert joining.items.filter(action=ItemAction.ISSUE_LOGIN).exists()

    def test_no_retention_period_is_invented(self):
        """How long a file is kept after somebody leaves is a legal question
        nobody has answered, and a number here would be read as the answer."""
        assert not DocumentType.objects.exclude(retention_years=None).exists()

    def test_no_leave_type_is_invented_either(self):
        """Entitlement is the nine questions still with HR. The final
        settlement showing nothing is honest; showing a plausible number is
        not."""
        from peopleos.apps.leave.models import LeaveType

        assert LeaveType.objects.count() == 0

    def test_two_assets_are_out_so_a_leaver_actually_blocks(self):
        """An empty asset register lets the leaving checklist close without
        ever demonstrating the thing it exists to demonstrate."""
        assert AssetIssue.objects.outstanding().count() == 2

    def test_seeding_again_after_a_reset_does_not_duplicate_the_configuration(self):
        """The configuration survives a reset, so the second seed has to find
        it rather than making a second copy."""
        call_command("seed_demo", "--password", PASSWORD, "--reset")

        assert TaskTemplate.objects.count() == 2
        assert DocumentType.objects.count() == 3


class TestResetSurvivesAReview:
    """A reset that only removes what the seeder made works exactly once.

    The second run trips over a document somebody filed, a laptop somebody
    issued or a checklist somebody started, and leaves a half-cleared database
    and a stack trace.
    """

    @pytest.fixture(autouse=True)
    def _debug_on(self, settings):
        settings.DEBUG = True

    def test_a_review_can_be_run_and_then_cleared(self):
        from peopleos.apps.assets import services as asset_services
        from peopleos.apps.assets.choices import Condition
        from peopleos.apps.documents.factories import DocumentFactory
        from peopleos.apps.lifecycle import offboarding, probation
        from peopleos.apps.lifecycle import services as lifecycle_services

        call_command("seed_demo", "--password", PASSWORD)
        leaver = Employment.objects.filter(person__legal_name="Amara Eze").first()

        # Everything a reviewer does on the way through.
        DocumentFactory(person=leaver.person, document_type=DocumentType.objects.first())
        probation.start_probation(
            employment=leaver, ends_on=leaver.probation_end_date, standards=["Close the month-end"]
        )
        # A reviewer makes their own leaver: nobody in the demo has left, and
        # ending an employment is half of what the review is checking.
        from peopleos.apps.people import services as people_services

        going = Employment.objects.filter(person__legal_name="Fatima Yusuf").first()
        people_services.end_employment(employment=going, end_date=going.start_date + dt.timedelta(days=900))
        offboarding.start_offboarding(employment=going, template=TaskTemplate.objects.get(event=LifecycleEvent.LEAVING))
        lifecycle_services.start_checklist(
            person=leaver.person,
            template=TaskTemplate.objects.get(event=LifecycleEvent.JOINING),
            event_date=leaver.start_date,
        )
        held = AssetIssue.objects.outstanding().first()
        asset_services.take_back(issue=held, condition=Condition.FAIR)

        call_command("seed_demo", "--password", PASSWORD, "--reset")

        assert Person.objects.count() == 16
        assert Document.objects.count() == 0
        assert AssetIssue.objects.outstanding().count() == 2

    def test_reset_clears_compliance_records_that_refer_to_people(self):
        """§5.1: BreachNote, Breach, Acknowledgement, SubjectAccessRequest and
        ObligationInstance.owner all hold PROTECT FKs to Person."""
        from peopleos.apps.compliance.factories import (
            BreachFactory,
            ObligationInstanceFactory,
            PolicyVersionFactory,
            SubjectAccessRequestFactory,
        )
        from peopleos.apps.compliance.models import (
            Acknowledgement,
            BreachNote,
            SubjectAccessRequest,
        )

        call_command("seed_demo", "--password", PASSWORD)
        person = Person.objects.get(legal_name="Amara Eze")

        sar = SubjectAccessRequestFactory(person=person)
        breach = BreachFactory()
        BreachNote.objects.create(breach=breach, noted_at=breach.discovered_at, noted_by=person, note="Noted.")
        breach.closed_by = person
        breach.closed_at = breach.discovered_at
        breach.action_taken = "Revoked the share."
        breach.save(update_fields=["closed_by", "closed_at", "action_taken"])
        pv = PolicyVersionFactory()
        Acknowledgement.objects.create(
            person=person, policy_version=pv, acknowledged_at=breach.discovered_at
        )
        ObligationInstanceFactory(
            entity=Employment.objects.first().employer, owner=person
        )

        call_command("seed_demo", "--password", PASSWORD, "--reset")
        call_command("seed_demo", "--password", PASSWORD, "--reset")

        assert Person.objects.count() == 16
        assert not BreachNote.objects.exists()
        assert not Acknowledgement.objects.exists()
        assert not SubjectAccessRequest.objects.filter(pk=sar.pk).exists()

    def test_and_the_configuration_a_reviewer_corrected_is_kept(self):
        """Document types and task templates are HR's, not the seeder's.
        Somebody who spent the session fixing them should not lose that."""
        call_command("seed_demo", "--password", PASSWORD)
        DocumentType.objects.create(name="Something HR added", is_active=True)

        call_command("seed_demo", "--password", PASSWORD, "--reset")

        assert DocumentType.objects.filter(name="Something HR added").exists()
