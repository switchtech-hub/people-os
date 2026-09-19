"""Walking probation through the actual screens.

The rules have their own tests in ``test_probation.py`` and the access controls
in ``view_security_tests.py``. What is pinned here is that somebody can get from
"this person is on probation" to a decision with a letter against it without the
system letting them skip a step on the way.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.documents.factories import DocumentTypeFactory
from peopleos.apps.documents.models import Document
from peopleos.apps.lifecycle import probation as probation_rules
from peopleos.apps.lifecycle.choices import ProbationOutcome
from peopleos.apps.lifecycle.models import Probation, ProbationDecision, ProbationStandard
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

START = dt.date(2026, 3, 2)
ENDS = dt.date(2026, 9, 2)

#: A real PDF header, because the vault checks what a file actually is rather
#: than what it is called.
PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"


def _hr(client):
    user = UserFactory(role=roles.HR)
    PersonFactory(user=user)
    client.force_login(user)
    return user


def _employment(**kwargs):
    kwargs.setdefault("start_date", START)
    kwargs.setdefault("end_date", None)
    kwargs.setdefault("probation_end_date", ENDS)
    return EmploymentFactory(person=PersonFactory(), **kwargs)


def _probation(*, allows_extension=False):
    return probation_rules.start_probation(
        employment=_employment(),
        ends_on=ENDS,
        standards=["Close the month-end within five working days"],
        contract_allows_extension=allows_extension,
    )


class TestStartingOne:
    def test_the_form_offers_the_date_already_agreed(self, client):
        """Rather than a blank box, which is how a probation end date gets
        retyped as something other than what the contract says."""
        _hr(client)
        employment = _employment()

        response = client.get(reverse("lifecycle.StartProbationView", args=[employment.pk]))

        assert response.context["form"].initial["ends_on"] == ENDS

    def test_one_standard_per_line(self, client):
        _hr(client)
        employment = _employment()

        client.post(
            reverse("lifecycle.StartProbationView", args=[employment.pk]),
            {
                "ends_on": "2026-09-02",
                "standards": "Close the month-end within five working days\nRun the payroll file unaided",
            },
        )

        probation = Probation.objects.get(employment=employment)
        assert [s.description for s in probation.standards.all()] == [
            "Close the month-end within five working days",
            "Run the payroll file unaided",
        ]

    def test_blank_lines_are_dropped_rather_than_recorded(self, client):
        _hr(client)
        employment = _employment()

        client.post(
            reverse("lifecycle.StartProbationView", args=[employment.pk]),
            {"ends_on": "2026-09-02", "standards": "Close the month-end\n\n   \nRun the payroll file\n"},
        )

        probation = Probation.objects.get(employment=employment)
        assert [s.description for s in probation.standards.all()] == ["Close the month-end", "Run the payroll file"]

    def test_a_box_with_nothing_in_it_is_refused(self, client):
        """A probation with no standards cannot be decided, so it is not one."""
        _hr(client)
        employment = _employment()

        response = client.post(
            reverse("lifecycle.StartProbationView", args=[employment.pk]),
            {"ends_on": "2026-09-02", "standards": "   \n  "},
        )

        assert response.status_code == 200
        assert not Probation.objects.filter(employment=employment).exists()

    def test_the_service_refusing_is_a_message_and_not_a_500(self, client):
        """A probation ending before the employment starts comes back as an
        error on the form."""
        _hr(client)
        employment = _employment()

        response = client.post(
            reverse("lifecycle.StartProbationView", args=[employment.pk]),
            {"ends_on": "2026-02-01", "standards": "Close the month-end"},
        )

        assert response.status_code == 200
        assert "after the employment starts" in response.content.decode()

    def test_the_extension_box_is_off_unless_somebody_ticks_it(self, client):
        _hr(client)
        employment = _employment()

        client.post(
            reverse("lifecycle.StartProbationView", args=[employment.pk]),
            {"ends_on": "2026-09-02", "standards": "Close the month-end"},
        )

        assert Probation.objects.get(employment=employment).contract_allows_extension is False


class TestAddingAStandardLater:
    def test_it_lands_with_today_against_it(self, client):
        _hr(client)
        probation = _probation()

        client.post(reverse("lifecycle.AddStandardView", args=[probation.pk]), {"description": "Cover the front desk"})

        added = ProbationStandard.objects.get(description="Cover the front desk")
        assert added.probation == probation

    def test_and_is_refused_once_the_probation_has_been_decided(self, client):
        user = _hr(client)
        probation = _probation()
        probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=user.person, reason="Met all of it."
        )

        response = client.post(
            reverse("lifecycle.AddStandardView", args=[probation.pk]), {"description": "Cover the front desk"}
        )

        assert response.status_code == 200
        assert not ProbationStandard.objects.filter(description="Cover the front desk").exists()

    def test_the_page_does_not_flag_the_ones_recorded_together(self, client):
        _hr(client)
        probation = _probation()

        response = client.get(reverse("lifecycle.ProbationDetailView", args=[probation.pk]))

        assert "added later than the rest" not in response.content.decode()

    def test_the_page_marks_the_late_one_as_late(self, client):
        _hr(client)
        probation = _probation()
        probation_rules.record_standard(probation=probation, description="Cover the front desk", on=dt.date(2026, 6, 1))

        response = client.get(reverse("lifecycle.ProbationDetailView", args=[probation.pk]))

        assert "added later than the rest" in response.content.decode()


class TestRecordingTheDecision:
    def test_a_confirmation_goes_through(self, client):
        user = _hr(client)
        probation = _probation()

        response = client.post(
            reverse("lifecycle.RecordDecisionView", args=[probation.pk]),
            {"outcome": ProbationOutcome.CONFIRMED, "reason": "Met all of it."},
        )

        assert response.status_code == 302
        decision = ProbationDecision.objects.get(probation=probation)
        assert decision.outcome == ProbationOutcome.CONFIRMED
        assert decision.decided_by == user.person

    def test_without_a_reason_it_does_not(self, client):
        _hr(client)
        probation = _probation()

        response = client.post(
            reverse("lifecycle.RecordDecisionView", args=[probation.pk]),
            {"outcome": ProbationOutcome.CONFIRMED, "reason": ""},
        )

        assert response.status_code == 200
        assert not ProbationDecision.objects.exists()

    def test_an_extension_is_not_even_a_valid_answer_where_the_contract_is_silent(self, client):
        """The form does not offer it, so posting it anyway is an invalid
        choice rather than a refusal further in."""
        _hr(client)
        probation = _probation(allows_extension=False)

        response = client.post(
            reverse("lifecycle.RecordDecisionView", args=[probation.pk]),
            {"outcome": ProbationOutcome.EXTENDED, "reason": "Needs longer.", "extended_to": "2026-12-02"},
        )

        assert response.status_code == 200
        assert not ProbationDecision.objects.exists()

    def test_and_the_page_says_why_it_is_not_there(self, client):
        _hr(client)
        probation = _probation(allows_extension=False)

        response = client.get(reverse("lifecycle.ProbationDetailView", args=[probation.pk]))

        assert "does not provide for an extension" in response.content.decode()

    def test_a_lawful_extension_goes_through_and_moves_the_date(self, client):
        _hr(client)
        probation = _probation(allows_extension=True)

        client.post(
            reverse("lifecycle.RecordDecisionView", args=[probation.pk]),
            {
                "outcome": ProbationOutcome.EXTENDED,
                "reason": "Two months lost to the system migration.",
                "extended_to": "2026-12-02",
            },
        )

        probation.refresh_from_db()
        assert probation.ends_on == dt.date(2026, 12, 2)

    def test_an_extension_with_a_date_that_does_not_extend_comes_back_as_a_message(self, client):
        _hr(client)
        probation = _probation(allows_extension=True)

        response = client.post(
            reverse("lifecycle.RecordDecisionView", args=[probation.pk]),
            {"outcome": ProbationOutcome.EXTENDED, "reason": "Needs longer.", "extended_to": "2026-08-01"},
        )

        assert response.status_code == 200
        assert "has to run past" in response.content.decode()


class TestFilingTheLetter:
    def _decide(self, client):
        user = _hr(client)
        probation = _probation()
        decision = probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=user.person, reason="Met all of it."
        )
        return probation, decision

    def test_the_decision_page_says_it_has_not_been_issued(self, client):
        probation, _decision = self._decide(client)

        response = client.get(reverse("lifecycle.ProbationDetailView", args=[probation.pk]))

        assert "has not been issued" in response.content.decode()

    def test_filing_it_puts_the_letter_in_the_vault_and_against_the_decision(self, client):
        """Through the ordinary upload service, so it gets the same checks, the
        same checksum and the same access rules as every other document."""
        probation, decision = self._decide(client)
        kind = DocumentTypeFactory(name="Confirmation letter")

        response = client.post(
            reverse("lifecycle.AttachLetterView", args=[probation.pk, decision.pk]),
            {
                "document_type": str(kind.pk),
                "file": SimpleUploadedFile("confirmation.pdf", PDF, content_type="application/pdf"),
            },
        )

        assert response.status_code == 302
        decision.refresh_from_db()
        assert decision.is_issued() is True
        assert Document.objects.get(pk=decision.letter_id).person == probation.employment.person

    def test_the_letter_is_dated_from_the_decision_when_nobody_says_otherwise(self, client):
        probation, decision = self._decide(client)
        kind = DocumentTypeFactory(name="Confirmation letter")

        client.post(
            reverse("lifecycle.AttachLetterView", args=[probation.pk, decision.pk]),
            {
                "document_type": str(kind.pk),
                "file": SimpleUploadedFile("confirmation.pdf", PDF, content_type="application/pdf"),
            },
        )

        decision.refresh_from_db()
        assert decision.letter.issued_on == decision.decided_on

    def test_something_that_is_not_a_pdf_is_refused_whatever_it_is_called(self, client):
        probation, decision = self._decide(client)
        kind = DocumentTypeFactory(name="Confirmation letter")

        response = client.post(
            reverse("lifecycle.AttachLetterView", args=[probation.pk, decision.pk]),
            {
                "document_type": str(kind.pk),
                "file": SimpleUploadedFile("confirmation.pdf", b"<html>not a pdf", content_type="application/pdf"),
            },
        )

        assert response.status_code == 200
        decision.refresh_from_db()
        assert decision.is_issued() is False

    def test_a_second_letter_comes_back_as_a_message(self, client):
        probation, decision = self._decide(client)
        kind = DocumentTypeFactory(name="Confirmation letter")
        payload = {
            "document_type": str(kind.pk),
            "file": SimpleUploadedFile("confirmation.pdf", PDF, content_type="application/pdf"),
        }
        client.post(reverse("lifecycle.AttachLetterView", args=[probation.pk, decision.pk]), payload)

        response = client.post(
            reverse("lifecycle.AttachLetterView", args=[probation.pk, decision.pk]),
            {
                "document_type": str(kind.pk),
                "file": SimpleUploadedFile("again.pdf", PDF, content_type="application/pdf"),
            },
        )

        assert response.status_code == 200
        assert "already filed" in response.content.decode()


class TestTheProbationPage:
    def test_overdue_leads_and_says_how_long(self, client):
        _hr(client)
        _probation()

        response = client.get(reverse("lifecycle.ProbationListView"))

        assert [row["probation"].ends_on for row in response.context["overdue"]] == [ENDS]
        assert response.context["overdue"][0]["days"] > 0

    def test_a_decided_one_leaves_the_overdue_list(self, client):
        user = _hr(client)
        probation = _probation()
        probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=user.person, reason="Met all of it."
        )

        response = client.get(reverse("lifecycle.ProbationListView"))

        assert response.context["overdue"] == []

    def test_but_appears_under_decided_and_not_issued(self, client):
        user = _hr(client)
        probation = _probation()
        probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=user.person, reason="Met all of it."
        )

        response = client.get(reverse("lifecycle.ProbationListView"))

        assert len(response.context["unissued"]) == 1
        assert "Decided, letter not filed" in response.content.decode()

    def test_and_disappears_entirely_once_the_letter_is_filed(self, client):
        user = _hr(client)
        probation = _probation()
        decision = probation_rules.decide(
            probation=probation, outcome=ProbationOutcome.CONFIRMED, by=user.person, reason="Met all of it."
        )
        kind = DocumentTypeFactory(name="Confirmation letter")
        client.post(
            reverse("lifecycle.AttachLetterView", args=[probation.pk, decision.pk]),
            {
                "document_type": str(kind.pk),
                "file": SimpleUploadedFile("confirmation.pdf", PDF, content_type="application/pdf"),
            },
        )

        response = client.get(reverse("lifecycle.ProbationListView"))

        assert response.context["overdue"] == []
        assert list(response.context["unissued"]) == []

    def test_an_empty_page_says_so(self, client):
        _hr(client)

        response = client.get(reverse("lifecycle.ProbationListView"))

        assert "Nobody is on probation" in response.content.decode()

    def test_the_person_page_links_to_the_record_once_there_is_one(self, client):
        _hr(client)
        probation = _probation()

        response = client.get(reverse("people.PersonDetailView", args=[probation.employment.person_id]))

        assert reverse("lifecycle.ProbationDetailView", args=[probation.pk]) in response.content.decode()

    def test_and_offers_to_record_one_when_there_is_not(self, client):
        _hr(client)
        employment = _employment()

        response = client.get(reverse("people.PersonDetailView", args=[employment.person_id]))

        assert reverse("lifecycle.StartProbationView", args=[employment.pk]) in response.content.decode()
