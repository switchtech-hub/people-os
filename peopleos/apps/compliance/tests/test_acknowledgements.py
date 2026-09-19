"""Acknowledgements.

This is the step the fair-hearing defence rests on, so what is pinned here is
mostly about the record saying exactly what it can support and nothing more: the
version and not the policy, and somebody's own act kept separate from a note
that they made it elsewhere.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction

import pytest

from peopleos.apps.compliance import services
from peopleos.apps.compliance.choices import AcknowledgementSource
from peopleos.apps.compliance.factories import PolicyFactory
from peopleos.apps.compliance.models import Acknowledgement
from peopleos.apps.people.choices import ContractType
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory
from peopleos.lib.models import ImmutableFieldError

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
MARCH = dt.date(2026, 3, 2)
SEPTEMBER = dt.date(2026, 9, 1)


def _upload():
    return SimpleUploadedFile("handbook.pdf", PDF, content_type="application/pdf")


def _publish(policy, label, on, **kwargs):
    return services.publish_version(policy=policy, version=label, upload=_upload(), effective_from=on, **kwargs)


def _employed(contract_type=ContractType.FULL_TIME):
    person = PersonFactory()
    EmploymentFactory(person=person, contract_type=contract_type, start_date=dt.date(2026, 1, 5), end_date=None)
    return person


class TestAnAcknowledgementNamesAVersion:
    def test_it_records_the_version_and_not_the_policy(self):
        """Somebody who agreed to the March wording has not agreed to
        September's, and a record that cannot tell them apart is worth nothing
        in the hearing it exists for."""
        policy = PolicyFactory(name="Disciplinary procedure")
        march = _publish(policy, "1.0", MARCH)
        person = _employed()

        record = services.acknowledge(person=person, policy_version=march)

        assert record.policy_version == march
        assert record.policy_version.policy == policy

    def test_a_new_version_puts_them_back_on_the_outstanding_list(self):
        policy = PolicyFactory(name="Disciplinary procedure")
        march = _publish(policy, "1.0", MARCH)
        person = _employed()
        services.acknowledge(person=person, policy_version=march)
        assert services.outstanding_for(person, on=dt.date(2026, 5, 1)) == []

        _publish(policy, "2.0", SEPTEMBER)

        assert [v.label for v in services.outstanding_for(person, on=SEPTEMBER)] == ["2.0"]

    def test_and_the_old_acknowledgement_is_still_there(self):
        """It says what was true in March, which is the question a hearing about
        March asks."""
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)
        person = _employed()
        services.acknowledge(person=person, policy_version=march)
        _publish(policy, "2.0", SEPTEMBER)

        assert Acknowledgement.objects.filter(person=person, policy_version=march).exists()

    def test_acknowledging_the_same_version_twice_is_refused(self):
        """A double-click is not two records of the same act."""
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)
        person = _employed()
        services.acknowledge(person=person, policy_version=march)

        with pytest.raises(ValidationError) as refusal:
            services.acknowledge(person=person, policy_version=march)

        assert refusal.value.code == "already_acknowledged"

    def test_and_the_database_says_so_too(self):
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)
        person = _employed()
        services.acknowledge(person=person, policy_version=march)

        with pytest.raises(IntegrityError), transaction.atomic():
            Acknowledgement.objects.create(person=person, policy_version=march, acknowledged_at=dt.datetime.now(dt.UTC))


class TestWhatIsOutstanding:
    def test_a_policy_with_nothing_published_asks_nothing_of_anybody(self):
        PolicyFactory(name="Travel")

        assert services.outstanding_for(_employed()) == []

    def test_only_the_version_in_force_is_asked_for(self):
        """Not every version ever published. Nobody owes an acknowledgement of
        a wording that has been superseded."""
        policy = PolicyFactory()
        _publish(policy, "1.0", MARCH)
        _publish(policy, "2.0", SEPTEMBER)

        outstanding = services.outstanding_for(_employed(), on=dt.date(2026, 10, 1))

        assert [v.label for v in outstanding] == ["2.0"]

    def test_a_retired_policy_asks_nothing(self):
        policy = PolicyFactory(name="Old travel policy")
        _publish(policy, "1.0", MARCH)
        policy.is_active = False
        policy.save()

        assert services.outstanding_for(_employed(), on=dt.date(2026, 5, 1)) == []

    def test_a_policy_naming_contract_types_asks_only_those(self):
        policy = PolicyFactory(name="Driving policy", applies_to=[ContractType.FULL_TIME])
        _publish(policy, "1.0", MARCH)
        full_time = _employed(ContractType.FULL_TIME)
        intern = _employed(ContractType.INTERN)

        assert len(services.outstanding_for(full_time, on=dt.date(2026, 5, 1))) == 1
        assert services.outstanding_for(intern, on=dt.date(2026, 5, 1)) == []

    def test_a_policy_naming_nobody_asks_everybody(self):
        """Empty means everybody, which is the reading that leaves nobody
        quietly exempt while Phibi's answer is outstanding."""
        policy = PolicyFactory(name="Code of conduct", applies_to=[])
        _publish(policy, "1.0", MARCH)

        assert len(services.outstanding_for(_employed(ContractType.INTERN), on=dt.date(2026, 5, 1))) == 1

    def test_somebody_who_has_left_is_asked_for_nothing(self):
        policy = PolicyFactory()
        _publish(policy, "1.0", MARCH)
        person = PersonFactory()
        EmploymentFactory(person=person, start_date=dt.date(2026, 1, 5), end_date=dt.date(2026, 2, 28))

        assert services.outstanding_for(person, on=dt.date(2026, 5, 1)) == []

    def test_who_must_acknowledge_is_one_named_function(self):
        """Phibi's answer lands here and nowhere else."""
        policy = PolicyFactory(applies_to=[ContractType.FULL_TIME])
        full_time = _employed(ContractType.FULL_TIME)
        _employed(ContractType.NYSC)

        assert list(services.who_must_acknowledge(policy)) == [full_time]


class TestRecordingOneOnSomebodysBehalf:
    def test_it_is_stored_as_a_different_fact(self):
        """A paper copy signed at an induction is real, and refusing to record
        it would only mean the evidence lives in a drawer. It is not the same
        fact as somebody ticking a box themselves."""
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)
        person, hr = _employed(), PersonFactory()

        record = services.record_on_behalf(
            person=person,
            policy_version=march,
            recorded_by=hr,
            evidence="Signed paper copy in her file, dated 3 March.",
        )

        assert record.source == AcknowledgementSource.ON_BEHALF
        assert record.recorded_by == hr
        assert record.was_recorded_by_somebody_else is True

    def test_one_made_by_the_person_themselves_is_marked_as_such(self):
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)

        record = services.acknowledge(person=_employed(), policy_version=march)

        assert record.source == AcknowledgementSource.SELF
        assert record.recorded_by is None
        assert record.was_recorded_by_somebody_else is False

    def test_it_cannot_be_recorded_without_saying_what_it_rests_on(self):
        """An entry on somebody's behalf with nothing behind it is somebody's
        memory written down as a fact."""
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)

        with pytest.raises(ValidationError) as refusal:
            services.record_on_behalf(
                person=_employed(), policy_version=march, recorded_by=PersonFactory(), evidence="   "
            )

        assert refusal.value.code == "no_evidence"

    def test_the_model_refuses_it_too(self):
        """The layer a data migration or a shell would go round."""
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)
        record = Acknowledgement(
            person=_employed(),
            policy_version=march,
            acknowledged_at=dt.datetime.now(dt.UTC),
            source=AcknowledgementSource.ON_BEHALF,
        )

        with pytest.raises(ValidationError, match="what the record rests on"):
            record.clean()

    def test_it_still_counts_as_acknowledged(self):
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)
        person = _employed()

        services.record_on_behalf(
            person=person, policy_version=march, recorded_by=PersonFactory(), evidence="Paper copy."
        )

        assert services.outstanding_for(person, on=dt.date(2026, 5, 1)) == []

    def test_and_cannot_be_entered_twice(self):
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)
        person = _employed()
        services.acknowledge(person=person, policy_version=march)

        with pytest.raises(ValidationError) as refusal:
            services.record_on_behalf(
                person=person, policy_version=march, recorded_by=PersonFactory(), evidence="Paper copy."
            )

        assert refusal.value.code == "already_acknowledged"


class TestNothingIsEditedOrRemoved:
    def test_an_acknowledgement_cannot_be_edited(self):
        """Somebody who acknowledged and later disputes it is precisely when
        the row matters."""
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)
        services.acknowledge(person=_employed(), policy_version=march)
        record = Acknowledgement.objects.get()
        record.source = AcknowledgementSource.ON_BEHALF

        with pytest.raises(ImmutableFieldError):
            record.save()

    def test_nor_its_date(self):
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)
        services.acknowledge(person=_employed(), policy_version=march)
        record = Acknowledgement.objects.get()
        record.acknowledged_at = dt.datetime(2020, 1, 1, tzinfo=dt.UTC)

        with pytest.raises(ImmutableFieldError):
            record.save()

    def test_nor_deleted(self):
        policy = PolicyFactory()
        march = _publish(policy, "1.0", MARCH)
        record = services.acknowledge(person=_employed(), policy_version=march)

        assert record.can_be_deleted() is False

    def test_it_reads_without_naming_anybody(self):
        """This reaches logs, and who has acknowledged which policy is not a
        log line's business."""
        policy = PolicyFactory(name="Disciplinary procedure")
        march = _publish(policy, "1.0", MARCH)
        person = _employed()
        record = services.acknowledge(person=person, policy_version=march, on=dt.datetime(2026, 3, 4, tzinfo=dt.UTC))

        assert str(record) == "acknowledged 2026-03-04"
        assert person.legal_name not in str(record)


class TestTheReport:
    def test_it_names_who_is_outstanding_rather_than_counting_them(self):
        """A count tells somebody there is a problem and not who to speak to."""
        policy = PolicyFactory(name="Code of conduct")
        march = _publish(policy, "1.0", MARCH)
        done, not_done = _employed(), _employed()
        services.acknowledge(person=done, policy_version=march)

        rows = services.acknowledgement_rows(on=dt.date(2026, 5, 1))

        assert rows[0]["acknowledged"] == 1
        assert [p.pk for p in rows[0]["outstanding"]] == [not_done.pk]

    def test_a_policy_everybody_has_done_shows_as_complete(self):
        policy = PolicyFactory(name="Code of conduct")
        march = _publish(policy, "1.0", MARCH)
        services.acknowledge(person=_employed(), policy_version=march)

        rows = services.acknowledgement_rows(on=dt.date(2026, 5, 1))

        assert rows[0]["outstanding"] == []
        assert rows[0]["owed"] == 1

    def test_a_policy_naming_contract_types_only_counts_those(self):
        policy = PolicyFactory(name="Driving policy", applies_to=[ContractType.FULL_TIME])
        _publish(policy, "1.0", MARCH)
        _employed(ContractType.FULL_TIME)
        _employed(ContractType.INTERN)

        rows = services.acknowledgement_rows(on=dt.date(2026, 5, 1))

        assert rows[0]["owed"] == 1

    def test_somebody_who_has_left_is_not_counted_as_outstanding(self):
        policy = PolicyFactory(name="Code of conduct")
        _publish(policy, "1.0", MARCH)
        gone = PersonFactory()
        EmploymentFactory(person=gone, start_date=dt.date(2026, 1, 5), end_date=dt.date(2026, 2, 28))

        rows = services.acknowledgement_rows(on=dt.date(2026, 5, 1))

        assert rows == []

    def test_with_nothing_in_force_there_is_nothing_to_report(self):
        PolicyFactory(name="Travel")
        _employed()

        assert services.acknowledgement_rows(on=dt.date(2026, 5, 1)) == []

    def test_the_query_count_does_not_grow_with_people_or_policies(self, django_assert_num_queries):
        """The obvious implementation asks per person per policy, which is two
        hundred queries for sixteen people and twelve policies.

        The count itself is not the point and is asserted here only because
        pytest-django has no way to say "the same as last time" - what matters
        is that it is the same for two policies and two people as for eight and
        twelve."""
        for n in range(2):
            _publish(PolicyFactory(name=f"Policy {n}"), "1.0", MARCH)
        for _ in range(2):
            _employed()

        with django_assert_num_queries(4):
            services.acknowledgement_rows(on=dt.date(2026, 5, 1))

        for n in range(2, 10):
            _publish(PolicyFactory(name=f"Policy {n}"), "1.0", MARCH)
        for _ in range(10):
            _employed()

        with django_assert_num_queries(4):
            services.acknowledgement_rows(on=dt.date(2026, 5, 1))


class TestWhoCanSeeAnAcknowledgement:
    def test_an_anonymous_visitor_sees_none(self):
        from django.contrib.auth.models import AnonymousUser

        policy = PolicyFactory()
        services.acknowledge(person=_employed(), policy_version=_publish(policy, "1.0", MARCH))

        assert Acknowledgement.objects.visible_to(AnonymousUser()).count() == 0

    def test_an_inactive_account_sees_none(self):
        from peopleos.apps.accounts.factories import UserFactory

        policy = PolicyFactory()
        services.acknowledge(person=_employed(), policy_version=_publish(policy, "1.0", MARCH))

        assert Acknowledgement.objects.visible_to(UserFactory(is_active=False)).count() == 0

    def test_a_superuser_sees_everything(self):
        from peopleos.apps.accounts.factories import SuperUserFactory

        policy = PolicyFactory()
        services.acknowledge(person=_employed(), policy_version=_publish(policy, "1.0", MARCH))

        assert Acknowledgement.objects.visible_to(SuperUserFactory()).count() == 1

    def test_one_made_by_the_person_themselves_passes_the_model_check(self):
        policy = PolicyFactory()
        record = services.acknowledge(person=_employed(), policy_version=_publish(policy, "1.0", MARCH))

        record.clean()  # does not raise

        assert record.evidence == ""
