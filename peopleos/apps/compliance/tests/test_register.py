"""The statutory obligation register.

Two things carry the weight here. The deadline arithmetic, because "within seven
working days" is not seven days and getting it wrong costs a penalty that
compounds. And the per-entity split, because CISD, GX and Switch each file
separately and a register that reported at group level would say "done" the
moment one of them had.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse

import pytest

from peopleos.apps.compliance import deadlines, register
from peopleos.apps.compliance.choices import Cadence, DeadlineRule, FilingStatus
from peopleos.apps.compliance.factories import ObligationInstanceFactory, StatutoryObligationFactory
from peopleos.apps.compliance.models import ObligationInstance, StatutoryObligation
from peopleos.apps.core.factories import EntityFactory
from peopleos.apps.leave.factories import PublicHolidayFactory
from peopleos.lib.models import ImmutableFieldError

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"


def _receipt(name="receipt.pdf", data=PDF):
    return SimpleUploadedFile(name, data, content_type="application/pdf")


class TestTheDeadlinesAreFactsOfLaw:
    def test_paye_is_due_by_the_tenth_of_the_following_month(self):
        due = deadlines.due_date(
            rule=DeadlineRule.DAY_OF_NEXT_MONTH, value=10, month=None, period_end=dt.date(2026, 8, 31)
        )

        assert due == dt.date(2026, 9, 10)

    def test_nsitf_is_due_before_the_sixteenth(self):
        due = deadlines.due_date(
            rule=DeadlineRule.DAY_OF_NEXT_MONTH, value=15, month=None, period_end=dt.date(2026, 8, 31)
        )

        assert due == dt.date(2026, 9, 15)

    def test_a_december_period_rolls_into_the_next_year(self):
        due = deadlines.due_date(
            rule=DeadlineRule.DAY_OF_NEXT_MONTH, value=10, month=None, period_end=dt.date(2026, 12, 31)
        )

        assert due == dt.date(2027, 1, 10)

    def test_nhf_is_due_one_calendar_month_after_the_period(self):
        due = deadlines.due_date(rule=DeadlineRule.MONTHS_AFTER, value=1, month=None, period_end=dt.date(2026, 8, 31))

        assert due == dt.date(2026, 9, 30)

    def test_and_a_month_after_the_thirty_first_of_january_is_the_end_of_february(self):
        """31 January plus one month is 28 February, not 3 March. A deadline
        that drifts into the next month because the month it started in was
        longer is a deadline nobody can rely on."""
        due = deadlines.due_date(rule=DeadlineRule.MONTHS_AFTER, value=1, month=None, period_end=dt.date(2026, 1, 31))

        assert due == dt.date(2026, 2, 28)

    def test_pension_is_seven_working_days_and_not_seven_days(self):
        """31 August 2026 is a Monday. Seven working days lands on 9 September,
        not 7 September, because two weekend days fall in between."""
        due = deadlines.due_date(
            rule=DeadlineRule.WORKING_DAYS_AFTER, value=7, month=None, period_end=dt.date(2026, 8, 31)
        )

        assert due == dt.date(2026, 9, 9)

    def test_and_a_public_holiday_pushes_it_further(self):
        """The calendar built in Stage 4 already knows the gazetted days. This
        asks it rather than counting."""
        PublicHolidayFactory(date=dt.date(2026, 9, 3), name="A gazetted day")

        due = deadlines.due_date(
            rule=DeadlineRule.WORKING_DAYS_AFTER, value=7, month=None, period_end=dt.date(2026, 8, 31)
        )

        assert due == dt.date(2026, 9, 10)

    def test_itf_is_due_by_the_first_of_april_the_following_year(self):
        due = deadlines.due_date(
            rule=DeadlineRule.FIXED_DATE_NEXT_YEAR, value=1, month=4, period_end=dt.date(2026, 12, 31)
        )

        assert due == dt.date(2027, 4, 1)

    def test_the_ndpc_return_is_due_by_the_thirty_first_of_march(self):
        due = deadlines.due_date(
            rule=DeadlineRule.FIXED_DATE_NEXT_YEAR, value=31, month=3, period_end=dt.date(2026, 12, 31)
        )

        assert due == dt.date(2027, 3, 31)

    def test_a_fixed_date_with_no_month_is_refused_rather_than_guessed(self):
        with pytest.raises(ValidationError) as refusal:
            deadlines.due_date(
                rule=DeadlineRule.FIXED_DATE_NEXT_YEAR, value=1, month=None, period_end=dt.date(2026, 12, 31)
            )

        assert refusal.value.code == "no_month"

    def test_an_unknown_rule_is_refused(self):
        with pytest.raises(ValidationError) as refusal:
            deadlines.due_date(rule="SOMETHING_ELSE", value=1, month=None, period_end=dt.date(2026, 12, 31))

        assert refusal.value.code == "unknown_rule"

    def test_a_monthly_period_is_a_calendar_month(self):
        assert deadlines.period_for(Cadence.MONTHLY, dt.date(2026, 8, 17)) == (
            dt.date(2026, 8, 1),
            dt.date(2026, 8, 31),
        )

    def test_an_annual_period_is_a_calendar_year(self):
        assert deadlines.period_for(Cadence.ANNUAL, dt.date(2026, 8, 17)) == (
            dt.date(2026, 1, 1),
            dt.date(2026, 12, 31),
        )

    def test_the_month_after_december_is_january_of_the_next_year(self):
        assert deadlines.next_period_after(Cadence.MONTHLY, dt.date(2026, 12, 1)) == (
            dt.date(2027, 1, 1),
            dt.date(2027, 1, 31),
        )

    def test_the_year_after_is_the_next_one(self):
        assert deadlines.next_period_after(Cadence.ANNUAL, dt.date(2026, 1, 1)) == (
            dt.date(2027, 1, 1),
            dt.date(2027, 12, 31),
        )


class TestThreeOfEverything:
    def test_one_filing_is_generated_for_each_legal_employer(self):
        """CISD, GX and Switch each file separately."""
        StatutoryObligation.objects.all().delete()
        StatutoryObligationFactory(name="PAYE remittance")

        made = register.generate(on=dt.date(2026, 8, 17), ahead=1)

        assert len(made) == register.filers().count()
        assert {i.entity.code for i in made} == set(register.filers().values_list("code", flat=True))

    def test_the_group_itself_files_nothing_because_it_employs_nobody(self):
        StatutoryObligation.objects.all().delete()
        StatutoryObligationFactory(name="PAYE remittance")

        register.generate(on=dt.date(2026, 8, 17), ahead=1)

        assert not ObligationInstance.objects.filter(entity__code="GRP").exists()

    def test_a_filing_belongs_to_exactly_one_entity(self):
        instance = ObligationInstanceFactory()

        assert instance.entity is not None

    def test_two_entities_cannot_share_one_row(self):
        obligation = StatutoryObligationFactory(name="PAYE remittance")
        entity = EntityFactory(is_legal_employer=True)
        ObligationInstanceFactory(obligation=obligation, entity=entity, period_start=dt.date(2026, 8, 1))

        with pytest.raises(IntegrityError), transaction.atomic():
            ObligationInstanceFactory(obligation=obligation, entity=entity, period_start=dt.date(2026, 8, 1))

    def test_generating_twice_creates_nothing_twice(self):
        """It ends up on a scheduler and gets run by hand as well when somebody
        is not sure the scheduler ran, which is what actually happens."""
        register.generate(on=dt.date(2026, 8, 17), ahead=2)
        before = ObligationInstance.objects.count()

        register.generate(on=dt.date(2026, 8, 17), ahead=2)

        assert ObligationInstance.objects.count() == before

    def test_it_generates_the_periods_ahead_that_were_asked_for(self):
        StatutoryObligation.objects.all().delete()
        StatutoryObligationFactory(name="PAYE remittance", cadence=Cadence.MONTHLY)

        register.generate(on=dt.date(2026, 8, 17), ahead=3)

        starts = sorted(set(ObligationInstance.objects.values_list("period_start", flat=True)))
        assert starts == [dt.date(2026, 8, 1), dt.date(2026, 9, 1), dt.date(2026, 10, 1)]

    def test_the_due_date_is_worked_out_rather_than_stored_by_hand(self):
        StatutoryObligation.objects.all().delete()
        StatutoryObligationFactory(name="Pension contribution", rule=DeadlineRule.WORKING_DAYS_AFTER, rule_value=7)

        made = register.generate(on=dt.date(2026, 8, 17), ahead=1)

        assert made[0].due_on == dt.date(2026, 9, 9)

    def test_a_retired_obligation_generates_nothing(self):
        StatutoryObligation.objects.all().update(is_active=False)

        assert register.generate(on=dt.date(2026, 8, 17), ahead=1) == []


class TestRecordingAFiling:
    def _due(self, **kwargs):
        return ObligationInstanceFactory(**kwargs)

    def test_it_records_when_and_what_reference(self):
        instance = self._due()

        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8), reference="FIRS/2026/0912")

        instance.refresh_from_db()
        assert instance.status == FilingStatus.FILED
        assert instance.filed_on == dt.date(2026, 9, 8)
        assert instance.reference == "FIRS/2026/0912"

    def test_without_a_receipt_it_is_visibly_unevidenced(self):
        """A filing marked done with nothing attached is a claim. Recording it
        on the day still matters, because the deadline that counts is the filing
        one - making somebody find a scanner first is how the 10th gets missed."""
        instance = self._due()

        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8))

        instance.refresh_from_db()
        assert instance.status == FilingStatus.FILED
        assert instance.is_evidenced is False

    def test_a_receipt_at_the_time_evidences_it_straight_away(self):
        instance = self._due()

        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8), receipt=_receipt())

        instance.refresh_from_db()
        assert instance.is_evidenced is True
        assert len(instance.receipt_checksum) == 64

    def test_a_receipt_can_be_filed_afterwards(self):
        instance = self._due()
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8))

        register.attach_receipt(instance=instance, receipt=_receipt())

        instance.refresh_from_db()
        assert instance.is_evidenced is True

    def test_but_not_before_the_filing_is_recorded(self):
        with pytest.raises(ValidationError) as refusal:
            register.attach_receipt(instance=self._due(), receipt=_receipt())

        assert refusal.value.code == "not_filed"

    def test_and_not_twice(self):
        instance = self._due()
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8), receipt=_receipt())

        with pytest.raises(ValidationError) as refusal:
            register.attach_receipt(instance=instance, receipt=_receipt())

        assert refusal.value.code == "already_evidenced"

    def test_recording_one_twice_is_refused(self):
        instance = self._due()
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8))

        with pytest.raises(ValidationError) as refusal:
            register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 9))

        assert refusal.value.code == "already_filed"

    def test_a_filing_dated_before_the_period_ended_is_refused(self):
        """Nobody files August's PAYE in July. A date like that is a typo, and
        the register is the wrong place to find out."""
        instance = self._due()

        with pytest.raises(ValidationError) as refusal:
            register.record_filing(instance=instance, filed_on=dt.date(2026, 8, 3))

        assert refusal.value.code == "before_the_period_ended"

    def test_something_that_is_not_a_pdf_is_refused_whatever_it_is_called(self):
        instance = self._due()

        with pytest.raises(ValidationError):
            register.record_filing(
                instance=instance, filed_on=dt.date(2026, 9, 8), receipt=_receipt(data=b"<html>nope")
            )

    def test_a_filing_cannot_be_reassigned_to_another_entity_or_period(self):
        ObligationInstanceFactory()
        instance = ObligationInstance.objects.get()
        instance.period_start = dt.date(2026, 7, 1)

        with pytest.raises(ImmutableFieldError):
            instance.save()

    def test_nor_deleted(self):
        assert ObligationInstanceFactory().can_be_deleted() is False

    def test_filed_with_no_date_is_refused_by_the_model(self):
        instance = ObligationInstanceFactory()
        instance.status = FilingStatus.FILED

        with pytest.raises(ValidationError, match="when it was filed"):
            instance.clean()


class TestOverdueNeverAgesOff:
    def test_a_filing_past_its_date_is_overdue(self):
        ObligationInstanceFactory(due_on=dt.date(2026, 9, 10))

        assert ObligationInstance.objects.overdue(on=dt.date(2026, 9, 11)).count() == 1

    def test_one_still_to_come_is_not(self):
        ObligationInstanceFactory(due_on=dt.date(2026, 9, 10))

        assert ObligationInstance.objects.overdue(on=dt.date(2026, 9, 1)).count() == 0

    def test_it_is_still_there_a_year_later(self):
        """One nobody filed in March is still unfiled in September, and a page
        that stops showing it has hidden the problem."""
        ObligationInstanceFactory(due_on=dt.date(2026, 9, 10))

        assert ObligationInstance.objects.overdue(on=dt.date(2027, 9, 10)).count() == 1

    def test_a_filed_one_drops_off(self):
        instance = ObligationInstanceFactory(due_on=dt.date(2026, 9, 10))
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 12))

        assert ObligationInstance.objects.overdue(on=dt.date(2026, 9, 20)).count() == 0

    def test_it_says_how_late_it_is(self):
        instance = ObligationInstanceFactory(due_on=dt.date(2026, 9, 10))

        assert instance.days_overdue(on=dt.date(2026, 9, 20)) == 10
        assert instance.days_overdue(on=dt.date(2026, 9, 1)) == 0

    def test_the_register_groups_what_is_late_what_is_coming_and_what_lacks_a_receipt(self):
        ObligationInstanceFactory(due_on=dt.date(2026, 9, 10))
        ObligationInstanceFactory(period_start=dt.date(2026, 10, 1), due_on=dt.date(2026, 11, 10))
        filed = ObligationInstanceFactory(period_start=dt.date(2026, 9, 1), due_on=dt.date(2026, 10, 10))
        register.record_filing(instance=filed, filed_on=dt.date(2026, 10, 2))

        rows = register.register_rows(on=dt.date(2026, 10, 15))

        assert [r["filing"].due_on for r in rows["overdue"]] == [dt.date(2026, 9, 10)]
        assert len(rows["coming"]) == 1
        assert len(rows["unevidenced"]) == 1


class TestTheAlertEngine:
    def test_a_filing_due_warns_through_the_engine_that_already_exists(self):
        from peopleos.apps.documents.alerts import statutory_filings_due

        ObligationInstanceFactory(due_on=dt.date(2026, 9, 10))

        assert len(statutory_filings_due(dt.date(2026, 9, 1))) == 1

    def test_the_warning_is_about_the_company_and_not_a_person(self):
        """The first deadline in the system that is not about somebody."""
        from peopleos.apps.documents.alerts import statutory_filings_due

        entity = EntityFactory(name="Switch Technologies", is_legal_employer=True)
        ObligationInstanceFactory(entity=entity, due_on=dt.date(2026, 9, 10))

        assert statutory_filings_due(dt.date(2026, 9, 1))[0].about == "Switch Technologies"

    def test_a_filed_one_stops_warning(self):
        from peopleos.apps.documents.alerts import statutory_filings_due

        instance = ObligationInstanceFactory(due_on=dt.date(2026, 9, 10))
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8))

        assert statutory_filings_due(dt.date(2026, 9, 9)) == []

    def test_a_late_one_goes_on_warning(self):
        from peopleos.apps.documents.alerts import statutory_filings_due

        ObligationInstanceFactory(due_on=dt.date(2026, 9, 10))

        assert len(statutory_filings_due(dt.date(2026, 12, 1))) == 1

    def test_the_label_names_the_filing_and_the_period(self):
        from peopleos.apps.documents.alerts import statutory_filings_due

        StatutoryObligation.objects.all().delete()
        obligation = StatutoryObligationFactory(name="PAYE remittance")
        ObligationInstanceFactory(obligation=obligation, period_start=dt.date(2026, 8, 1))

        assert statutory_filings_due(dt.date(2026, 9, 1))[0].label == "PAYE remittance for August 2026"


class TestTheSeededObligations:
    def test_all_six_are_there(self):
        assert StatutoryObligation.objects.count() == 6

    def test_nobody_is_named_as_the_owner_of_anything(self):
        """Who files each of these, per entity, is a fact about the Group that
        nobody has stated. A name invented here would be read as an answer."""
        register.generate(on=dt.date(2026, 8, 17), ahead=1)

        assert not ObligationInstance.objects.exclude(owner=None).exists()

    def test_an_obligation_reads_as_its_name(self):
        assert str(StatutoryObligationFactory(name="PAYE remittance")) == "PAYE remittance"

    def test_a_filing_reads_as_the_filing_the_period_and_the_entity(self):
        from peopleos.apps.core.models import Entity

        # The three employers arrive in a data migration, so this uses one
        # rather than making a fourth with a code that already exists.
        entity = Entity.objects.get(code="CISD")
        obligation = StatutoryObligationFactory(name="PAYE remittance")
        instance = ObligationInstanceFactory(obligation=obligation, entity=entity, period_start=dt.date(2026, 8, 1))

        assert str(instance) == "PAYE remittance 2026-08 (CISD)"

    def test_an_obligation_cannot_be_deleted(self):
        assert StatutoryObligationFactory().can_be_deleted() is False


class TestThroughTheScreensAndTheCommand:
    def _hr(self, client):
        from peopleos.apps.accounts import roles
        from peopleos.apps.accounts.factories import UserFactory
        from peopleos.apps.people.factories import PersonFactory

        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)
        return user

    def test_the_command_creates_the_register_and_says_what_it_made(self, capsys):
        from django.core.management import call_command

        call_command("generate_register", "--ahead", "1")

        out = capsys.readouterr().out
        assert "Created" in out
        assert ObligationInstance.objects.exists()

    def test_and_running_it_again_says_there_was_nothing_to_do(self, capsys):
        from django.core.management import call_command

        call_command("generate_register", "--ahead", "1")
        capsys.readouterr()

        call_command("generate_register", "--ahead", "1")

        assert "already up to date" in capsys.readouterr().out

    def test_the_page_leads_with_what_is_overdue(self, client):
        self._hr(client)
        ObligationInstanceFactory(due_on=dt.date(2020, 9, 10), period_start=dt.date(2020, 8, 1))

        response = client.get(reverse("compliance.StatutoryRegisterView"))

        body = response.content.decode()
        assert len(response.context["overdue"]) == 1
        assert "Overdue" in body
        assert "days late" in body

    def test_and_says_nobody_is_recorded_as_the_owner(self, client):
        """Which is true, and better than a name somebody invented."""
        self._hr(client)
        ObligationInstanceFactory(due_on=dt.date(2020, 9, 10), period_start=dt.date(2020, 8, 1))

        assert "nobody recorded" in client.get(reverse("compliance.StatutoryRegisterView")).content.decode()

    def test_recording_a_filing_through_the_form(self, client):
        self._hr(client)
        instance = ObligationInstanceFactory()

        response = client.post(
            reverse("compliance.RecordFilingView", args=[instance.pk]),
            {"filed_on": "2026-09-08", "reference": "FIRS/2026/0912", "note": ""},
        )

        assert response.status_code == 302
        instance.refresh_from_db()
        assert instance.status == FilingStatus.FILED
        assert instance.is_evidenced is False

    def test_and_it_then_shows_under_filed_with_no_receipt(self, client):
        self._hr(client)
        instance = ObligationInstanceFactory()
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8))

        body = client.get(reverse("compliance.StatutoryRegisterView")).content.decode()

        assert "Filed, no receipt" in body

    def test_attaching_the_receipt_clears_it(self, client):
        self._hr(client)
        instance = ObligationInstanceFactory()
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8))

        client.post(reverse("compliance.AttachReceiptView", args=[instance.pk]), {"receipt": _receipt()})

        response = client.get(reverse("compliance.StatutoryRegisterView"))
        assert response.context["unevidenced"] == []

    def test_a_filing_dated_before_the_period_ended_comes_back_as_a_message(self, client):
        self._hr(client)
        instance = ObligationInstanceFactory()

        response = client.post(
            reverse("compliance.RecordFilingView", args=[instance.pk]),
            {"filed_on": "2026-08-03", "reference": "", "note": ""},
        )

        assert response.status_code == 200
        assert "before the period it covers has ended" in response.content.decode()

    def test_attaching_a_second_receipt_comes_back_as_a_message(self, client):
        self._hr(client)
        instance = ObligationInstanceFactory()
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8), receipt=_receipt())

        response = client.post(reverse("compliance.AttachReceiptView", args=[instance.pk]), {"receipt": _receipt()})

        assert response.status_code == 200
        assert "already filed against that" in response.content.decode()

    def test_an_empty_register_tells_somebody_what_to_do(self, client):
        self._hr(client)

        assert "Nothing generated yet" in client.get(reverse("compliance.StatutoryRegisterView")).content.decode()


class TestTheEdgesOfTheDateArithmetic:
    def test_a_december_period_ends_on_the_thirty_first(self):
        """The only month whose end cannot be found by looking at the first of
        the next one in the same year."""
        assert deadlines.period_for(Cadence.MONTHLY, dt.date(2026, 12, 9)) == (
            dt.date(2026, 12, 1),
            dt.date(2026, 12, 31),
        )

    def test_a_february_period_ends_on_the_twenty_eighth(self):
        assert deadlines.period_for(Cadence.MONTHLY, dt.date(2026, 2, 9))[1] == dt.date(2026, 2, 28)

    def test_and_on_the_twenty_ninth_in_a_leap_year(self):
        assert deadlines.period_for(Cadence.MONTHLY, dt.date(2028, 2, 9))[1] == dt.date(2028, 2, 29)

    def test_recording_a_filing_with_no_receipt_through_the_form_is_allowed(self):
        """The form's file field is optional, and the branch that skips
        validation when nothing was uploaded is the ordinary case."""
        from peopleos.apps.compliance.forms import RecordFilingForm

        form = RecordFilingForm(data={"filed_on": "2026-09-08", "reference": "", "note": ""})

        assert form.is_valid(), form.errors
        assert form.cleaned_data["receipt"] is None

    def test_a_filing_marked_filed_with_a_date_passes_the_model_check(self):
        instance = ObligationInstanceFactory()
        instance.status = FilingStatus.FILED
        instance.filed_on = dt.date(2026, 9, 8)

        instance.clean()  # does not raise

        assert instance.filed_on == dt.date(2026, 9, 8)

    def test_a_receipt_uploaded_with_the_filing_is_validated_by_the_form_too(self):
        """Not only by the service. A form is one way in; both check."""
        from peopleos.apps.compliance.forms import RecordFilingForm

        form = RecordFilingForm(
            data={"filed_on": "2026-09-08", "reference": "", "note": ""},
            files={"receipt": SimpleUploadedFile("x.pdf", b"<html>nope", content_type="application/pdf")},
        )

        assert not form.is_valid()
        assert "receipt" in form.errors

    def test_and_a_real_one_passes(self):
        from peopleos.apps.compliance.forms import RecordFilingForm

        form = RecordFilingForm(
            data={"filed_on": "2026-09-08", "reference": "", "note": ""}, files={"receipt": _receipt()}
        )

        assert form.is_valid(), form.errors
