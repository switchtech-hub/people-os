"""Who may reach the vault, and what they get when they may not.

The download view is the most dangerous thing in the codebase so far. Until now
the worst outcome of a scoping mistake was somebody seeing a salary; from here it
is somebody downloading a colleague's passport. Every test below exists because
the alternative is a way in.
"""

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.accounts.models import AccessLog, ReadOutcome
from peopleos.apps.documents.factories import DocumentFactory
from peopleos.apps.people.factories import AssignmentFactory, PersonFactory

pytestmark = pytest.mark.django_db


def _list_url(person):
    return reverse("documents.PersonDocumentListView", kwargs={"pk": person.pk})


def _upload_url(person):
    return reverse("documents.DocumentUploadView", kwargs={"pk": person.pk})


def _download_url(document):
    return reverse("documents.DocumentDownloadView", kwargs={"pk": document.pk})


class TestPersonDocumentListView:
    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(_list_url(PersonFactory()))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_hr_may_see_anybodys(self, client):
        client.force_login(UserFactory(role=roles.HR))

        assert client.get(_list_url(PersonFactory())).status_code == 200

    def test_an_employee_sees_their_own(self, client):
        user = UserFactory(role=roles.EMPLOYEE)
        person = PersonFactory(user=user)
        client.force_login(user)

        assert client.get(_list_url(person)).status_code == 200

    def test_an_employee_asking_for_somebody_elses_gets_not_found(self, client):
        """404, not 403. A 403 would confirm the person is on the register."""
        client.force_login(UserFactory(role=roles.EMPLOYEE))

        assert client.get(_list_url(PersonFactory())).status_code == 404

    def test_a_team_lead_is_refused_outright(self, client):
        """Their scope reaches their reports, so 404 would not have stopped
        them. The permission is what does: a team lead has no business in a
        report's disciplinary file, and holds nothing over documents at all.
        """
        lead = UserFactory(role=roles.TEAM_LEAD)
        report = PersonFactory()
        AssignmentFactory(person=report, reports_to=PersonFactory(user=lead))
        client.force_login(lead)

        assert client.get(_list_url(report)).status_code == 403

    def test_finance_can_see_their_own(self, client):
        finance = UserFactory(role=roles.FINANCE)
        person = PersonFactory(user=finance)
        client.force_login(finance)

        assert client.get(_list_url(person)).status_code == 200

    def test_finance_cannot_see_a_strangers(self, client):
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.get(_list_url(PersonFactory())).status_code == 404

    def test_a_user_with_no_role_is_refused(self, client):
        client.force_login(UserFactory(can_access=False))

        assert client.get(_list_url(PersonFactory())).status_code == 403


class TestDocumentUploadView:
    def test_hr_may_file_one(self, client):
        client.force_login(UserFactory(role=roles.HR))

        assert client.get(_upload_url(PersonFactory())).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_nobody_else_may(self, client, role):
        """Including an employee on their own record. Filing is HR's act, and a
        vault anybody can add to is a vault nobody can rely on."""
        client.force_login(UserFactory(role=role))

        assert client.get(_upload_url(PersonFactory())).status_code == 403

    def test_an_employee_cannot_file_against_their_own_record_either(self, client):
        user = UserFactory(role=roles.EMPLOYEE)
        person = PersonFactory(user=user)
        client.force_login(user)

        assert client.get(_upload_url(person)).status_code == 403

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        assert client.get(_upload_url(PersonFactory())).status_code == 302


class TestSupersededDocumentRedirect:
    def test_hr_may_start_a_replacement(self, client):
        person = PersonFactory()
        document = DocumentFactory(person=person)
        client.force_login(UserFactory(role=roles.HR))

        response = client.get(
            reverse(
                "documents.SupersededDocumentRedirect",
                kwargs={"pk": person.pk, "document_pk": document.pk},
            )
        )

        assert response.status_code == 302
        assert f"supersedes={document.pk}" in response["Location"]

    def test_an_employee_may_not(self, client):
        person = PersonFactory()
        document = DocumentFactory(person=person)
        client.force_login(UserFactory(role=roles.EMPLOYEE))

        url = reverse("documents.SupersededDocumentRedirect", kwargs={"pk": person.pk, "document_pk": document.pk})
        assert client.get(url).status_code == 403

    def test_a_document_belonging_to_somebody_else_is_not_found(self, client):
        """The person is in scope; the document is not theirs. Without checking
        the pair, any document id would be replaceable through any person page.
        """
        client.force_login(UserFactory(role=roles.HR))
        url = reverse(
            "documents.SupersededDocumentRedirect",
            kwargs={"pk": PersonFactory().pk, "document_pk": DocumentFactory().pk},
        )

        assert client.get(url).status_code == 404


class TestDocumentDownloadView:
    def test_hr_gets_the_file(self, client):
        client.force_login(UserFactory(role=roles.HR))

        response = client.get(_download_url(DocumentFactory()))

        assert response.status_code == 200

    def test_an_employee_gets_their_own(self, client):
        user = UserFactory(role=roles.EMPLOYEE)
        document = DocumentFactory(person=PersonFactory(user=user))
        client.force_login(user)

        assert client.get(_download_url(document)).status_code == 200

    def test_somebody_elses_document_is_not_found_rather_than_refused(self, client):
        """The acceptance criterion, and the reason the rule exists: a 403 here
        would confirm that a document exists about that person. For a
        disciplinary file, that confirmation is the disclosure."""
        client.force_login(UserFactory(role=roles.EMPLOYEE))

        assert client.get(_download_url(DocumentFactory())).status_code == 404

    def test_a_document_that_does_not_exist_answers_identically(self, client):
        """Indistinguishable, on purpose. If the two answers differed, the
        difference would be a way to enumerate the vault."""
        import uuid

        client.force_login(UserFactory(role=roles.EMPLOYEE))
        real = client.get(_download_url(DocumentFactory())).status_code
        imaginary = client.get(reverse("documents.DocumentDownloadView", kwargs={"pk": uuid.uuid4()})).status_code

        assert real == imaginary == 404

    def test_a_team_lead_cannot_download_a_reports_document(self, client):
        lead = UserFactory(role=roles.TEAM_LEAD)
        report = PersonFactory()
        AssignmentFactory(person=report, reports_to=PersonFactory(user=lead))
        client.force_login(lead)

        assert client.get(_download_url(DocumentFactory(person=report))).status_code == 403

    def test_finance_can_download_their_own(self, client):
        finance = UserFactory(role=roles.FINANCE)
        person = PersonFactory(user=finance)
        doc = DocumentFactory(person=person)
        client.force_login(finance)

        assert client.get(_download_url(doc)).status_code == 200

    def test_finance_cannot_download_a_strangers(self, client):
        client.force_login(UserFactory(role=roles.FINANCE))

        assert client.get(_download_url(DocumentFactory())).status_code == 404

    def test_the_executive_director_cannot_either(self, client):
        """The ED's Person scope is group-wide, so view_document would let them
        reach every file in the vault. They see expiry alerts, not the files
        themselves. If that is wrong it is one line, but it should be decided
        rather than arrived at."""
        client.force_login(UserFactory(role=roles.EXECUTIVE_DIRECTOR))

        assert client.get(_download_url(DocumentFactory())).status_code == 403

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(_download_url(DocumentFactory()))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]


class TestEveryAttemptLeavesATrace:
    def test_a_successful_download_writes_exactly_one_row(self, client):
        user = UserFactory(role=roles.HR)
        document = DocumentFactory()
        client.force_login(user)

        client.get(_download_url(document))

        entries = AccessLog.objects.filter(object_id=document.pk)
        assert entries.count() == 1
        assert entries.get().outcome == ReadOutcome.GRANTED
        assert entries.get().user == user

    def test_a_refused_download_writes_one_too(self, client):
        """Somebody working through document identifiers to see which ones
        answer is the clearest signal of an insider problem this system can
        produce, and it is invisible if only successes are kept."""
        user = UserFactory(role=roles.EMPLOYEE)
        document = DocumentFactory()
        client.force_login(user)

        assert client.get(_download_url(document)).status_code == 404

        entry = AccessLog.objects.get(object_id=document.pk)
        assert entry.outcome == ReadOutcome.DENIED
        assert entry.user == user

    def test_an_attempt_on_an_id_that_does_not_exist_is_recorded(self, client):
        """Enumeration does not become invisible by guessing badly."""
        import uuid

        missing = uuid.uuid4()
        client.force_login(UserFactory(role=roles.EMPLOYEE))

        client.get(reverse("documents.DocumentDownloadView", kwargs={"pk": missing}))

        assert AccessLog.objects.filter(object_id=missing, outcome=ReadOutcome.DENIED).count() == 1

    def test_a_refusal_on_permission_is_not_silently_lost(self, client):
        """A role with no document permission never reaches the lookup, so there
        is nothing recorded here - the 403 is the record. Stated as a test so
        the absence is deliberate rather than an oversight somebody finds later.
        """
        client.force_login(UserFactory(role=roles.TEAM_LEAD))
        document = DocumentFactory()

        assert client.get(_download_url(document)).status_code == 403
        assert AccessLog.objects.filter(object_id=document.pk).count() == 0


class TestUpcomingExpiryView:
    URL = "documents.UpcomingExpiryView"

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        assert client.get(reverse(self.URL)).status_code == 302

    @pytest.mark.parametrize("role", [roles.HR, roles.EXECUTIVE_DIRECTOR])
    def test_hr_and_the_executive_director_may_see_it(self, client, role):
        client.force_login(UserFactory(role=role))

        assert client.get(reverse(self.URL)).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE])
    def test_nobody_else_may(self, client, role):
        """An employee holds view_document for their own file. This page lists
        everybody's deadlines by name, which is a different question and needs a
        different permission."""
        client.force_login(UserFactory(role=role))

        assert client.get(reverse(self.URL)).status_code == 403

    def test_a_user_with_no_role_at_all_is_refused(self, client):
        client.force_login(UserFactory(can_access=False))

        assert client.get(reverse(self.URL)).status_code == 403
