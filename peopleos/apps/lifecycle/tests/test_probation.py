"""Probation: the standards, the decision, and the silence.

This is the module with a court ruling behind it, so most of what is pinned here
is a refusal rather than a feature. Three things in particular:

* a probation that reaches its end with nothing recorded stays a failure and
  never quietly becomes an outcome;
* extension is unavailable, not merely discouraged, where the contract is silent;
* what somebody was told they would be assessed against is kept as written, with
  the day it was written down.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.exceptions import ValidationError

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.documents.factories import DocumentFactory, DocumentTypeFactory
from peopleos.apps.lifecycle import probation as probation_rules
from peopleos.apps.lifecycle.choices import ProbationOutcome
from peopleos.apps.lifecycle.models import Probation, ProbationDecision
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory
from peopleos.lib.models import ImmutableFieldError

pytestmark = pytest.mark.django_db

START = dt.date(2026, 3, 2)
ENDS = dt.date(2026, 9, 2)
STANDARDS = ["Close the month-end within five working days", "Run the payroll file unaided by month three"]


def _employment(**kwargs):
    kwargs.setdefault("start_date", START)
    kwargs.setdefault("end_date", None)
    kwargs.setdefault("probation_end_date", ENDS)
    return EmploymentFactory(person=PersonFactory(), **kwargs)


def _probation(*, allows_extension=False, on=START, **kwargs):
    return probation_rules.start_probation(
        employment=_employment(**kwargs),
        ends_on=ENDS,
        standards=STANDARDS,
        contract_allows_extension=allows_extension,
        on=on,
    )


class TestStandardsAreRecordedAtTheStart:
    def test_a_probation_cannot_be_started_without_them(self):
        """A probation started now with the standards written down in month two
        is the arrangement the court takes apart: what was written afterwards
        was not what the person was told."""
        with pytest.raises(ValidationError) as refusal:
            probation_rules.start_probation(employment=_employment(), ends_on=ENDS, standards=[])

        assert refusal.value.code == "no_standards"

    def test_nor_with_whitespace_standing_in_for_them(self):
        with pytest.raises(ValidationError) as refusal:
            probation_rules.start_probation(employment=_employment(), ends_on=ENDS, standards=["   ", ""])

        assert refusal.value.code == "no_standards"

    def test_they_are_kept_as_written(self):
        probation = _probation()

        assert [s.description for s in probation.standards.all()] == STANDARDS

    def test_each_one_carries_the_day_it_was_written_down(self):
        probation = _probation(on=dt.date(2026, 3, 4))

        assert {s.recorded_on for s in probation.standards.all()} == {dt.date(2026, 3, 4)}

    def test_a_standard_cannot_be_edited_afterwards(self):
        """Not "should not". A standard that can be rewritten in August is not
        evidence of what somebody was told in February."""
        probation = _probation()
        standard = probation.standards.first()
        standard.description = "Something else entirely"

        with pytest.raises(ImmutableFieldError):
            standard.save()

    def test_nor_deleted(self):
        probation = _probation()

        assert probation.standards.first().can_be_deleted() is False

    def test_one_can_be_added_later_and_is_marked_as_late(self):
        """Allowed, because something genuinely new comes up in month two and
        pretending otherwise pushes it into a conversation with no record at
        all. What it cannot do is arrive quietly."""
        probation = _probation()

        added = probation_rules.record_standard(
            probation=probation, description="Cover the front desk on Fridays", on=dt.date(2026, 6, 1)
        )

        assert added.recorded_on == dt.date(2026, 6, 1)
        assert added.was_added_after(START) is True

    def test_one_recorded_with_the_others_is_not(self):
        probation = _probation()
        first = probation.standards.first()

        assert first.was_added_after(first.recorded_on) is False

    def test_a_probation_written_up_after_somebody_joined_does_not_flag_every_standard(self):
        """The baseline is the day the first standards were recorded, not the
        day the person started. Otherwise a probation written up a fortnight
        late flags all of them, and the badge stops meaning anything."""
        probation = _probation(on=dt.date(2026, 3, 16))
        baseline = min(s.recorded_on for s in probation.standards.all())

        assert all(not s.was_added_after(baseline) for s in probation.standards.all())

    def test_and_none_can_be_added_once_it_has_been_decided(self):
        """A standard added after the decision was not one they were assessed
        against."""
        probation = _probation()
        probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )

        with pytest.raises(ValidationError) as refusal:
            probation_rules.record_standard(probation=probation, description="One more thing")

        assert refusal.value.code == "already_decided"

    def test_an_empty_one_is_refused(self):
        with pytest.raises(ValidationError) as refusal:
            probation_rules.record_standard(probation=_probation(), description="   ")

        assert refusal.value.code == "no_standard"

    def test_a_probation_ending_before_the_employment_starts_is_refused(self):
        with pytest.raises(ValidationError) as refusal:
            probation_rules.start_probation(employment=_employment(), ends_on=dt.date(2026, 2, 1), standards=STANDARDS)

        assert refusal.value.code == "ends_too_early"

    def test_one_employment_carries_one_probation(self):
        employment = _employment()
        probation_rules.start_probation(employment=employment, ends_on=ENDS, standards=STANDARDS)

        with pytest.raises(ValidationError) as refusal:
            probation_rules.start_probation(employment=employment, ends_on=ENDS, standards=STANDARDS)

        assert refusal.value.code == "already_started"


class TestADecisionNeedsAReasonAndAnAuthor:
    def test_a_decision_without_a_reason_is_refused(self):
        with pytest.raises(ValidationError) as refusal:
            probation_rules.decide(
                probation=_probation(), outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="  "
            )

        assert refusal.value.code == "no_reason"

    def test_a_decision_without_an_author_is_refused(self):
        """A user with no staff record is nobody, for this purpose. The record
        has to say who decided."""
        with pytest.raises(ValidationError) as refusal:
            probation_rules.decide(
                probation=_probation(), outcome=ProbationOutcome.CONFIRMED, by=None, reason="Met all of it."
            )

        assert refusal.value.code == "no_author"

    def test_a_confirmation_closes_the_probation(self):
        probation = _probation()

        probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )

        probation.refresh_from_db()
        assert probation.closed_at is not None

    def test_so_does_a_non_confirmation(self):
        probation = _probation()

        probation_rules.decide(
            probation=probation,
            outcome=ProbationOutcome.NOT_CONFIRMED,
            by=PersonFactory(),
            reason="Month-end never closed on time.",
        )

        probation.refresh_from_db()
        assert probation.closed_at is not None

    def test_a_decided_probation_cannot_be_decided_again(self):
        probation = _probation()
        probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )

        with pytest.raises(ValidationError) as refusal:
            probation_rules.decide(
                probation=probation,
                outcome=ProbationOutcome.NOT_CONFIRMED,
                by=PersonFactory(),
                reason="Changed my mind.",
            )

        assert refusal.value.code == "already_decided"

    def test_a_decision_cannot_be_edited_afterwards(self):
        """Read back from the database first, which is how anything that would
        actually rewrite one gets hold of it."""
        probation = _probation()
        probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )
        decision = ProbationDecision.objects.get(probation=probation)
        decision.outcome = ProbationOutcome.NOT_CONFIRMED

        with pytest.raises(ImmutableFieldError):
            decision.save()

    def test_nor_deleted(self):
        probation = _probation()
        decision = probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )

        assert decision.can_be_deleted() is False
        assert probation.can_be_deleted() is False

    def test_the_decision_records_who_and_when(self):
        decider = PersonFactory()
        probation = _probation()

        decision = probation_rules.decide(
            probation=probation,
            outcome=ProbationOutcome.CONFIRMED,
            by=decider,
            reason="Met all of it.",
            on=dt.date(2026, 8, 28),
        )

        assert decision.decided_by == decider
        assert decision.decided_on == dt.date(2026, 8, 28)


class TestExtensionNeedsAContractualBasis:
    def test_it_is_refused_outright_where_the_contract_is_silent(self):
        """Unilateral extension of a probation has been held unlawful. The
        system says so rather than offering it as a third button."""
        probation = _probation(allows_extension=False)

        with pytest.raises(ValidationError) as refusal:
            probation_rules.decide(
                probation=probation,
                outcome=ProbationOutcome.EXTENDED,
                by=PersonFactory(),
                reason="Needs longer.",
                extended_to=dt.date(2026, 12, 2),
            )

        assert refusal.value.code == "no_contractual_basis"

    def test_and_is_not_offered_at_all_on_the_form(self):
        """Absent, not disabled. A greyed out third button still teaches
        somebody that extending is a thing the Group does."""
        from peopleos.apps.lifecycle.forms import DecisionForm

        form = DecisionForm(probation=_probation(allows_extension=False))

        assert [value for value, _label in form.fields["outcome"].choices] == [
            ProbationOutcome.CONFIRMED,
            ProbationOutcome.NOT_CONFIRMED,
        ]
        assert "extended_to" not in form.fields

    def test_it_is_offered_where_the_contract_provides_for_one(self):
        from peopleos.apps.lifecycle.forms import DecisionForm

        form = DecisionForm(probation=_probation(allows_extension=True))

        assert ProbationOutcome.EXTENDED in [value for value, _label in form.fields["outcome"].choices]

    def test_an_extension_with_no_new_date_is_refused(self):
        with pytest.raises(ValidationError) as refusal:
            probation_rules.decide(
                probation=_probation(allows_extension=True),
                outcome=ProbationOutcome.EXTENDED,
                by=PersonFactory(),
                reason="Needs longer.",
            )

        assert refusal.value.code == "no_new_date"

    def test_an_extension_that_does_not_extend_is_refused(self):
        with pytest.raises(ValidationError) as refusal:
            probation_rules.decide(
                probation=_probation(allows_extension=True),
                outcome=ProbationOutcome.EXTENDED,
                by=PersonFactory(),
                reason="Needs longer.",
                extended_to=dt.date(2026, 8, 1),
            )

        assert refusal.value.code == "not_an_extension_at_all"

    def test_a_confirmation_carrying_a_new_date_is_refused(self):
        """Only an extension moves the date. A confirmation that quietly did so
        would be an extension wearing the wrong label."""
        with pytest.raises(ValidationError) as refusal:
            probation_rules.decide(
                probation=_probation(allows_extension=True),
                outcome=ProbationOutcome.CONFIRMED,
                by=PersonFactory(),
                reason="Met all of it.",
                extended_to=dt.date(2026, 12, 2),
            )

        assert refusal.value.code == "not_an_extension"

    def test_a_lawful_extension_moves_the_date_and_leaves_it_open(self):
        probation = _probation(allows_extension=True)

        probation_rules.decide(
            probation=probation,
            outcome=ProbationOutcome.EXTENDED,
            by=PersonFactory(),
            reason="Two months lost to the system migration.",
            extended_to=dt.date(2026, 12, 2),
        )

        probation.refresh_from_db()
        assert probation.ends_on == dt.date(2026, 12, 2)
        assert probation.closed_at is None

    def test_and_the_original_date_is_still_what_was_agreed_at_the_start(self):
        """The employment keeps what the person was originally told. Otherwise
        an extension rewrites history rather than adding to it."""
        probation = _probation(allows_extension=True)

        probation_rules.decide(
            probation=probation,
            outcome=ProbationOutcome.EXTENDED,
            by=PersonFactory(),
            reason="Two months lost to the system migration.",
            extended_to=dt.date(2026, 12, 2),
        )

        assert probation.employment.probation_end_date == ENDS

    def test_an_extension_can_be_followed_by_a_decision(self):
        probation = _probation(allows_extension=True)
        probation_rules.decide(
            probation=probation,
            outcome=ProbationOutcome.EXTENDED,
            by=PersonFactory(),
            reason="Two months lost to the system migration.",
            extended_to=dt.date(2026, 12, 2),
        )

        probation_rules.decide(
            probation=probation,
            outcome=ProbationOutcome.CONFIRMED,
            by=PersonFactory(),
            reason="Met it in the extra time.",
        )

        probation.refresh_from_db()
        assert probation.closed_at is not None
        assert probation.decisions.count() == 2


class TestSilence:
    """ADR-0012. The one function that answers what silence means, and the
    consequences that would change when the answer arrives."""

    def test_silence_means_nothing_yet(self):
        """Not confirmed, not extended. Confirming by silence gives somebody
        rights nobody decided to give them; extending by silence is the exact
        thing the court held unlawful."""
        probation = _probation()

        assert probation_rules.outcome_of_silence(probation, on=dt.date(2026, 9, 3)) is None

    def test_a_probation_past_its_end_with_no_decision_is_overdue(self):
        probation = _probation()

        assert probation_rules.is_overdue(probation, on=dt.date(2026, 9, 3)) is True

    def test_one_still_running_is_not(self):
        probation = _probation()

        assert probation_rules.is_overdue(probation, on=dt.date(2026, 8, 1)) is False

    def test_a_decided_one_is_not_overdue_however_late_the_decision_was(self):
        probation = _probation()
        probation_rules.decide(
            probation=probation,
            outcome=ProbationOutcome.CONFIRMED,
            by=PersonFactory(),
            reason="Met all of it.",
            on=dt.date(2026, 9, 20),
        )
        probation.refresh_from_db()

        assert probation_rules.is_overdue(probation, on=dt.date(2026, 10, 1)) is False

    def test_an_extended_one_is_measured_against_the_new_date(self):
        probation = _probation(allows_extension=True)
        probation_rules.decide(
            probation=probation,
            outcome=ProbationOutcome.EXTENDED,
            by=PersonFactory(),
            reason="Two months lost to the system migration.",
            extended_to=dt.date(2026, 12, 2),
        )
        probation.refresh_from_db()

        assert probation_rules.is_overdue(probation, on=dt.date(2026, 9, 3)) is False

    def test_it_says_how_long_it_has_been_sitting_there(self):
        """ "Overdue" reads the same at two days and at two hundred, and they are
        not the same problem."""
        probation = _probation()

        assert probation_rules.days_overdue(probation, on=dt.date(2026, 9, 12)) == 10

    def test_and_says_nothing_about_one_that_is_not_late(self):
        probation = _probation()

        assert probation_rules.days_overdue(probation, on=dt.date(2026, 8, 1)) == 0

    def test_it_never_ages_off_the_overdue_list(self):
        """One nobody decided in March is still undecided in September. A page
        that stops showing it has made the problem invisible."""
        _probation()

        assert Probation.objects.overdue(on=dt.date(2027, 9, 3)).count() == 1


class TestTheLetter:
    def test_a_decision_starts_unissued(self):
        """Deciding and telling somebody are two events. Treating them as one
        is how somebody finds out in March about a decision made in January."""
        probation = _probation()

        decision = probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )

        assert decision.is_issued() is False

    def test_filing_the_letter_issues_it(self):
        probation = _probation()
        decision = probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )
        letter = DocumentFactory(
            person=probation.employment.person, document_type=DocumentTypeFactory(name="Confirmation letter")
        )

        probation_rules.attach_letter(decision=decision, document=letter)

        decision.refresh_from_db()
        assert decision.is_issued() is True

    def test_somebody_elses_letter_is_refused(self):
        probation = _probation()
        decision = probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )
        letter = DocumentFactory(person=PersonFactory(), document_type=DocumentTypeFactory(name="Confirmation letter"))

        with pytest.raises(ValidationError) as refusal:
            probation_rules.attach_letter(decision=decision, document=letter)

        assert refusal.value.code == "wrong_person"

    def test_a_second_letter_is_refused_rather_than_replacing_the_first(self):
        probation = _probation()
        decision = probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )
        kind = DocumentTypeFactory(name="Confirmation letter")
        probation_rules.attach_letter(
            decision=decision, document=DocumentFactory(person=probation.employment.person, document_type=kind)
        )

        with pytest.raises(ValidationError) as refusal:
            probation_rules.attach_letter(
                decision=decision, document=DocumentFactory(person=probation.employment.person, document_type=kind)
            )

        assert refusal.value.code == "already_filed"

    def test_an_unissued_decision_shows_up_as_its_own_failure(self):
        """Its own list rather than a column. By every other measure it looks
        finished: the probation is closed."""
        probation = _probation()
        probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )

        assert probation_rules.awaiting_a_letter().count() == 1

    def test_an_issued_one_does_not(self):
        probation = _probation()
        decision = probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )
        probation_rules.attach_letter(
            decision=decision,
            document=DocumentFactory(
                person=probation.employment.person, document_type=DocumentTypeFactory(name="Confirmation letter")
            ),
        )

        assert probation_rules.awaiting_a_letter().count() == 0

    def test_an_extension_is_not_waiting_on_a_confirmation_letter(self):
        """It is not a final decision, so it does not belong on that list."""
        probation = _probation(allows_extension=True)
        probation_rules.decide(
            probation=probation,
            outcome=ProbationOutcome.EXTENDED,
            by=PersonFactory(),
            reason="Two months lost to the system migration.",
            extended_to=dt.date(2026, 12, 2),
        )

        assert probation_rules.awaiting_a_letter().count() == 0

    def test_the_final_decision_is_the_one_that_closed_it(self):
        probation = _probation(allows_extension=True)
        probation_rules.decide(
            probation=probation,
            outcome=ProbationOutcome.EXTENDED,
            by=PersonFactory(),
            reason="Two months lost to the system migration.",
            extended_to=dt.date(2026, 12, 2),
        )
        probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met it in the end."
        )

        assert probation_rules.final_decision(probation).outcome == ProbationOutcome.CONFIRMED

    def test_and_there_is_none_while_it_is_still_running(self):
        assert probation_rules.final_decision(_probation()) is None


class TestTheAlertEngineKnowsAboutDecisions:
    def test_an_undecided_probation_still_warns_after_its_date(self):
        from peopleos.apps.documents.alerts import probation_ends_due

        _probation()

        assert len(probation_ends_due(dt.date(2026, 9, 20))) == 1

    def test_a_decided_one_stops(self):
        from peopleos.apps.documents.alerts import probation_ends_due

        probation = _probation()
        probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )

        assert probation_ends_due(dt.date(2026, 9, 20)) == []

    def test_an_extended_one_warns_against_the_new_date(self):
        from peopleos.apps.documents.alerts import probation_ends_due

        probation = _probation(allows_extension=True)
        probation_rules.decide(
            probation=probation,
            outcome=ProbationOutcome.EXTENDED,
            by=PersonFactory(),
            reason="Two months lost to the system migration.",
            extended_to=dt.date(2026, 12, 2),
        )

        deadlines = probation_ends_due(dt.date(2026, 9, 20))
        assert [d.expires_on for d in deadlines] == [dt.date(2026, 12, 2)]

    def test_a_hire_recorded_before_any_of_this_still_warns(self):
        """Every employment entered before Step 5.3 has a probation end date and
        no probation record. Nobody falls out of the net by having been entered
        early."""
        from peopleos.apps.documents.alerts import probation_ends_due

        _employment()

        deadlines = probation_ends_due(dt.date(2026, 9, 20))
        assert [d.expires_on for d in deadlines] == [ENDS]


class TestWhoCanSeeAProbation:
    def test_an_anonymous_visitor_sees_none(self):
        from django.contrib.auth.models import AnonymousUser

        _probation()

        assert Probation.objects.visible_to(AnonymousUser()).count() == 0

    def test_an_inactive_account_sees_none(self):
        _probation()

        assert Probation.objects.visible_to(UserFactory(is_active=False)).count() == 0

    def test_a_superuser_sees_everything(self):
        from peopleos.apps.accounts.factories import SuperUserFactory

        _probation()

        assert Probation.objects.visible_to(SuperUserFactory()).count() == 1

    def test_hr_sees_it(self):
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        _probation()

        assert Probation.objects.visible_to(user).count() == 1


class TestHowTheseReadInALogLine:
    def test_a_probation_names_no_person(self):
        """This reaches logs, and "probation for Ada" says more than a log line
        should."""
        probation = _probation()

        assert str(probation) == "probation to 2026-09-02"
        assert probation.employment.person.legal_name not in str(probation)

    def test_a_standard_reads_as_what_it_says(self):
        probation = _probation()

        assert str(probation.standards.first()) == STANDARDS[0]

    def test_a_decision_reads_as_its_outcome(self):
        probation = _probation()
        decision = probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=PersonFactory(), reason="Met all of it."
        )

        assert str(decision) == "confirmed in post"
