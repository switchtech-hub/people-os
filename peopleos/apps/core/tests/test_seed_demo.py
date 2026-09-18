"""The demo seed.

It is a developer convenience, but it is also the thing a reviewer runs before
deciding whether the system does the right thing - so it has to produce the
shape the walkthrough in docs/09 describes, and it has to refuse to run
anywhere real.
"""

import secrets

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

import pytest

from peopleos.apps.accounts.models import AccessLog, User
from peopleos.apps.accounts.roles import EXECUTIVE_DIRECTOR, FINANCE, HR, TEAM_LEAD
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
        assert User.objects.filter(email__endswith="@demo.test").count() == 7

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
