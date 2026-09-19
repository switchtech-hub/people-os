"""The retention schedule.

Two things matter here and they pull in opposite directions.

**Nothing in this step acts.** Several tests exist only to prove that: the page
can project what a period would destroy years from now, and destroys nothing.

**Nothing escapes it.** A model added in a later stage that holds personal data
and is not on the schedule is personal data nobody is counting, so a test walks
the whole codebase and fails when one appears.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.exceptions import ValidationError

import pytest

from peopleos.apps.compliance import retention
from peopleos.apps.compliance.choices import LawfulBasis, RecordType
from peopleos.apps.compliance.models import RetentionRule
from peopleos.apps.documents.choices import RetentionBasis
from peopleos.apps.documents.factories import DocumentTypeFactory
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory
from peopleos.lib.models import ImmutableFieldError

pytestmark = pytest.mark.django_db

TODAY = dt.date(2026, 9, 19)


def _left_on(day: dt.date):
    person = PersonFactory()
    EmploymentFactory(person=person, start_date=dt.date(day.year - 3, 1, 5), end_date=day)
    return person


class TestNothingEscapesTheSchedule:
    def test_every_model_holding_personal_data_is_on_it(self):
        """The test that stops a later stage adding a table nobody is counting.

        A model with a link to a person or an account holds personal data. When
        Stage 7 adds Case and CaseEvent, this fails until somebody has said what
        kind of record they are and therefore how long they are kept.
        """
        unmapped = [
            model._meta.label
            for model in retention.models_holding_personal_data()
            if model._meta.label not in retention.RECORD_TYPE_OF
        ]

        assert unmapped == [], (
            f"These models hold personal data and are not on the retention schedule: "
            f"{', '.join(unmapped)}. Add them to RECORD_TYPE_OF."
        )

    def test_the_mapping_names_no_model_that_does_not_exist(self):
        """The other direction. A stale entry is a record type somebody thinks
        is covered and is not."""
        from django.apps import apps

        real = {model._meta.label for model in apps.get_models()}
        stale = [label for label in retention.RECORD_TYPE_OF if label not in real]

        assert stale == []

    def test_audit_columns_do_not_make_every_table_personal_data(self):
        """``created_user`` is on every row in the system and says who typed it,
        not whose data it is. Counting it would make the schedule a list of
        every table in the codebase and tell nobody anything."""
        from peopleos.apps.compliance.models import Policy

        assert Policy not in retention.models_holding_personal_data()

    def test_every_record_type_has_a_row(self):
        assert RetentionRule.objects.count() == len(RecordType.choices)

    def test_and_every_one_of_them_is_listed_even_when_unanswered(self):
        """A gap that is invisible is one nobody fills."""
        assert len(retention.schedule()) == len(RecordType.choices)


class TestThereIsNoDefaultPeriod:
    def test_every_rule_starts_with_nobody_having_said(self):
        """Six years and seven years are both ordinary for employment records,
        and a file destroyed a year early is evidence the Group no longer has in
        a dispute it did not know was coming."""
        assert not RetentionRule.objects.exclude(years=None).exists()

    def test_an_unanswered_rule_says_so(self):
        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)

        assert rule.is_answered is False

    def test_and_appears_on_the_working_list(self):
        assert RecordType.LEAVE in [row["record_type"] for row in retention.unanswered()]

    def test_one_that_has_been_answered_does_not(self):
        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)
        rule.basis = RetentionBasis.AFTER_EXIT
        rule.years = 6
        rule.save()

        assert rule.is_answered is True
        assert RecordType.LEAVE not in [row["record_type"] for row in retention.unanswered()]

    def test_a_number_of_years_with_no_starting_point_is_not_a_rule(self):
        """Seven years after issue and seven years after somebody leaves are
        different dates, sometimes by decades."""
        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)
        rule.years = 6

        with pytest.raises(ValidationError, match="when the clock starts"):
            rule.clean()

    def test_a_starting_point_with_no_number_is_allowed_because_it_is_half_an_answer(self):
        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)
        rule.basis = RetentionBasis.AFTER_EXIT

        rule.clean()  # does not raise

        assert rule.is_answered is False

    def test_document_types_with_no_period_are_surfaced(self):
        """They carry their own fields from Step 3.1 and are still empty."""
        DocumentTypeFactory(name="Signed contract", retention_years=None)

        assert [t.name for t in retention.document_types_without_a_period()] == ["Signed contract"]

    def test_and_one_that_has_a_period_is_not(self):
        DocumentTypeFactory(name="Signed contract", retention_years=7, retention_basis=RetentionBasis.AFTER_EXIT)

        assert retention.document_types_without_a_period() == []

    def test_a_rule_cannot_be_reassigned_to_another_record_type(self):
        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)
        rule.record_type = RecordType.DOCUMENT

        with pytest.raises(ImmutableFieldError):
            rule.save()

    def test_nor_deleted(self):
        """The schedule is the list of what the Group holds. Removing a row does
        not stop it holding the thing."""
        assert RetentionRule.objects.get(record_type=RecordType.LEAVE).can_be_deleted() is False

    def test_a_rule_reads_as_the_kind_of_record(self):
        assert str(RetentionRule.objects.get(record_type=RecordType.LEAVE)) == "leave requests and balances"


class TestTheProjectionErasesNothing:
    def _answered(self, years: int):
        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)
        rule.basis = RetentionBasis.AFTER_EXIT
        rule.years = years
        rule.lawful_basis = LawfulBasis.LEGAL_OBLIGATION
        rule.save()
        return rule

    def test_somebody_who_left_long_enough_ago_shows_as_out_of_retention(self):
        self._answered(6)
        gone = _left_on(dt.date(2019, 3, 2))

        rows = retention.erasable_on(TODAY)

        assert [p.pk for p in rows[0]["people"]] == [gone.pk]

    def test_and_nothing_of_theirs_is_touched(self):
        """The whole point of the step. Writing down a period is reversible and
        acting on it is not, so they do not arrive together."""
        from peopleos.apps.people.models import Employment, Person

        self._answered(6)
        gone = _left_on(dt.date(2019, 3, 2))

        retention.erasable_on(TODAY)

        assert Person.objects.filter(pk=gone.pk).exists()
        assert Employment.objects.filter(person=gone).exists()

    def test_somebody_who_left_recently_does_not(self):
        self._answered(6)
        _left_on(dt.date(2024, 3, 2))

        assert retention.erasable_on(TODAY) == []

    def test_but_would_by_a_date_in_the_future(self):
        """Being able to ask about a future date is the point: a period should
        be seen before it is acted on."""
        self._answered(6)
        _left_on(dt.date(2024, 3, 2))

        assert len(retention.erasable_on(dt.date(2031, 9, 19))) == 1

    def test_somebody_still_employed_is_never_out_of_retention(self):
        self._answered(6)
        person = PersonFactory()
        EmploymentFactory(person=person, start_date=dt.date(2015, 1, 5), end_date=None)

        assert retention.erasable_on(TODAY) == []

    def test_somebody_who_left_and_came_back_has_not_left(self):
        """The worst error this module could make. A rehire whose first stint
        ended in 2019 is not out of retention because of it."""
        self._answered(6)
        person = PersonFactory()
        EmploymentFactory(person=person, start_date=dt.date(2016, 1, 5), end_date=dt.date(2019, 3, 2))
        EmploymentFactory(person=person, start_date=dt.date(2021, 1, 5), end_date=None)

        assert retention.erasable_on(TODAY) == []

    def test_somebody_who_left_twice_is_measured_from_the_later_leaving(self):
        self._answered(6)
        person = PersonFactory()
        EmploymentFactory(person=person, start_date=dt.date(2016, 1, 5), end_date=dt.date(2018, 3, 2))
        EmploymentFactory(person=person, start_date=dt.date(2021, 1, 5), end_date=dt.date(2024, 3, 2))

        assert retention.erasable_on(TODAY) == []
        assert len(retention.erasable_on(dt.date(2031, 9, 19))) == 1

    def test_somebody_who_was_never_employed_is_not_counted(self):
        """A person record with no employment has no leaving date to measure
        from, and guessing one would be the worst kind of wrong."""
        self._answered(6)
        PersonFactory()

        assert retention.erasable_on(TODAY) == []

    def test_a_rule_nobody_has_answered_projects_nothing(self):
        _left_on(dt.date(2010, 3, 2))

        assert retention.erasable_on(TODAY) == []

    def test_a_rule_whose_clock_starts_elsewhere_is_not_projected_here(self):
        """After-issue and after-expiry hang off a date on the record itself,
        and belong with the record types that have one."""
        rule = RetentionRule.objects.get(record_type=RecordType.DOCUMENT)
        rule.basis = RetentionBasis.AFTER_ISSUE
        rule.years = 6
        rule.save()
        _left_on(dt.date(2010, 3, 2))

        assert retention.erasable_on(TODAY) == []

    def test_the_projection_answers_for_today_and_for_a_horizon(self):
        self._answered(6)
        _left_on(dt.date(2024, 3, 2))

        projected = retention.projection(on=TODAY, horizon_years=8)

        assert projected["erasable_today"] == []
        assert len(projected["erasable_at_horizon"]) == 1
        assert projected["horizon"] == dt.date(2034, 9, 19)

    def test_a_leap_day_does_not_break_the_arithmetic(self):
        self._answered(1)
        _left_on(dt.date(2023, 1, 5))

        rows = retention.erasable_on(dt.date(2028, 2, 29))

        assert len(rows) == 1


class TestThroughTheScreens:
    def _hr(self, client):
        from peopleos.apps.accounts import roles
        from peopleos.apps.accounts.factories import UserFactory
        from peopleos.apps.people.factories import PersonFactory

        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)
        return user

    def test_the_page_says_it_erases_nothing(self, client):
        """Somebody opening a page headed "retention" needs to know within one
        sentence whether looking at it is dangerous."""
        from django.urls import reverse

        self._hr(client)

        body = client.get(reverse("compliance.RetentionScheduleView")).content.decode()

        assert "Nothing on this page erases anything" in body

    def test_it_leads_with_what_nobody_has_answered(self, client):
        from django.urls import reverse

        self._hr(client)

        response = client.get(reverse("compliance.RetentionScheduleView"))

        assert len(response.context["unanswered"]) == len(RecordType.choices)
        assert "nobody has said" in response.content.decode()

    def test_recording_an_answer_takes_it_off_that_list(self, client):
        from django.urls import reverse

        self._hr(client)
        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)

        client.post(
            reverse("compliance.RetentionRuleUpdateView", args=[rule.pk]),
            {
                "purpose": "To administer leave and show entitlement was given.",
                "lawful_basis": LawfulBasis.LEGAL_OBLIGATION,
                "basis": RetentionBasis.AFTER_EXIT,
                "years": "6",
                "authority": "Labour Act",
            },
        )

        response = client.get(reverse("compliance.RetentionScheduleView"))
        assert RecordType.LEAVE not in [row["record_type"] for row in response.context["unanswered"]]

    def test_a_period_with_no_starting_point_comes_back_as_a_message(self, client):
        from django.urls import reverse

        self._hr(client)
        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)

        response = client.post(
            reverse("compliance.RetentionRuleUpdateView", args=[rule.pk]),
            {"purpose": "", "lawful_basis": "", "basis": "", "years": "6", "authority": ""},
        )

        assert response.status_code == 200
        assert "when the clock starts" in response.content.decode()
        rule.refresh_from_db()
        assert rule.years is None

    def test_the_page_shows_who_a_recorded_period_would_reach(self, client):
        from django.urls import reverse

        self._hr(client)
        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)
        rule.basis = RetentionBasis.AFTER_EXIT
        rule.years = 6
        rule.save()
        gone = _left_on(dt.date(2015, 3, 2))

        body = client.get(reverse("compliance.RetentionScheduleView")).content.decode()

        assert gone.display_name in body
        assert "already out of retention" in body

    def test_and_says_so_plainly_when_no_period_reaches_anybody(self, client):
        from django.urls import reverse

        self._hr(client)

        assert "no period has been recorded" in client.get(reverse("compliance.RetentionScheduleView")).content.decode()

    def test_document_types_with_no_period_are_named_on_the_page(self, client):
        from django.urls import reverse

        self._hr(client)
        DocumentTypeFactory(name="Signed contract", retention_years=None)

        assert "Signed contract" in client.get(reverse("compliance.RetentionScheduleView")).content.decode()
