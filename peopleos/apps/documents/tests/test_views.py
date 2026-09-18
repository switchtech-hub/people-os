"""What the "coming up" page shows."""

import datetime as dt

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.documents import alerts
from peopleos.apps.documents.factories import DocumentFactory, DocumentTypeFactory
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

URL = "documents.UpcomingExpiryView"


def _three_kinds(today):
    """One of each, so the page has something of every sort to order."""
    permit_holder = PersonFactory(legal_name="Ada Example")
    EmploymentFactory(person=permit_holder, end_date=None, probation_end_date=None)
    DocumentFactory(
        person=permit_holder,
        expires_on=today + dt.timedelta(days=40),
        document_type=DocumentTypeFactory(name="Work permit", expires=True),
    )

    EmploymentFactory(
        person=PersonFactory(legal_name="Bola Example"),
        end_date=today + dt.timedelta(days=10),
        probation_end_date=None,
    )
    EmploymentFactory(
        person=PersonFactory(legal_name="Chidi Example"),
        end_date=None,
        probation_end_date=today + dt.timedelta(days=70),
    )


class TestWhatIsListed:
    def test_all_three_kinds_appear_together_in_date_order(self):
        """One page, not three. Somebody planning the month should not have to
        remember that contract ends live somewhere else."""
        today = dt.date(2026, 6, 1)
        _three_kinds(today)

        listed = alerts.upcoming(today=today)

        assert [d.person.display_name for d in listed] == ["Bola Example", "Ada Example", "Chidi Example"]
        assert [d.expires_on for d in listed] == [
            dt.date(2026, 6, 11),
            dt.date(2026, 7, 11),
            dt.date(2026, 8, 10),
        ]

    def test_nothing_beyond_the_horizon(self):
        today = dt.date(2026, 6, 1)
        EmploymentFactory(person=PersonFactory(), end_date=today + dt.timedelta(days=91))

        assert alerts.upcoming(today=today) == []

    def test_something_exactly_on_the_horizon_is_included(self):
        today = dt.date(2026, 6, 1)
        EmploymentFactory(person=PersonFactory(), end_date=today + dt.timedelta(days=90))

        assert len(alerts.upcoming(today=today)) == 1

    def test_the_page_renders_them(self, client):
        _three_kinds(dt.date.today())
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse(URL)).content.decode()

        assert "Work permit" in body
        assert "Probation decision due" in body
        assert "Fixed-term contract" in body

    def test_an_empty_list_says_so_rather_than_showing_a_bare_table(self, client):
        client.force_login(UserFactory(role=roles.HR))

        assert "Nothing due." in client.get(reverse(URL)).content.decode()


class TestItDoesNotGrowAQueryPerRow:
    def test_the_query_count_does_not_grow_with_the_number_of_people(self, client, django_assert_num_queries):
        """Three sources, a fixed number of queries. The acceptance criterion,
        and the thing that quietly stops being true the first time somebody adds
        an attribute lookup inside the loop."""
        today = dt.date.today()
        for index in range(3):
            person = PersonFactory(legal_name=f"Person {index}")
            EmploymentFactory(person=person, end_date=today + dt.timedelta(days=20))
            DocumentFactory(
                person=person,
                expires_on=today + dt.timedelta(days=30),
                document_type=DocumentTypeFactory(expires=True),
            )
        client.force_login(UserFactory(role=roles.HR))
        baseline = _count_queries(client)

        for index in range(3, 15):
            person = PersonFactory(legal_name=f"Person {index}")
            EmploymentFactory(person=person, end_date=today + dt.timedelta(days=20))
            DocumentFactory(
                person=person,
                expires_on=today + dt.timedelta(days=30),
                document_type=DocumentTypeFactory(expires=True),
            )

        assert _count_queries(client) == baseline


def _count_queries(client, url: str | None = None) -> int:
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as captured:
        assert client.get(url or reverse(URL)).status_code == 200
    return len(captured)


class TestItCanBeFound:
    def test_the_menu_offers_it_to_hr(self, client):
        """A page nobody can find is not a feature."""
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("core.HomeView")).content.decode()

        assert f'href="{reverse(URL)}"' in body

    def test_the_menu_does_not_offer_it_to_somebody_who_would_be_refused(self, client):
        """Offering a link that answers 403 teaches people to distrust the menu."""
        client.force_login(UserFactory(role=roles.EMPLOYEE))

        body = client.get(reverse("core.HomeView")).content.decode()

        assert f'href="{reverse(URL)}"' not in body


class TestTheVault:
    """Filing, replacing and fetching, through the views."""

    def _hr(self, client):
        user = UserFactory(role=roles.HR)
        client.force_login(user)
        return user

    def _pdf(self, name="contract.pdf"):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from peopleos.apps.documents.factories import PDF_BYTES

        return SimpleUploadedFile(name, PDF_BYTES, content_type="application/pdf")

    def test_hr_files_a_document_and_it_appears_on_the_list(self, client):
        person = PersonFactory()
        document_type = DocumentTypeFactory(name="Employment contract")
        self._hr(client)

        response = client.post(
            reverse("documents.DocumentUploadView", kwargs={"pk": person.pk}),
            {"document_type": document_type.pk, "issued_on": "", "expires_on": "", "note": "", "file": self._pdf()},
        )

        assert response.status_code == 302
        body = client.get(reverse("documents.PersonDocumentListView", kwargs={"pk": person.pk})).content.decode()
        assert "Employment contract" in body
        assert "current" in body

    def test_a_bad_file_is_refused_by_the_view_as_well(self, client):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from peopleos.apps.documents.models import Document

        person = PersonFactory()
        self._hr(client)

        response = client.post(
            reverse("documents.DocumentUploadView", kwargs={"pk": person.pk}),
            {
                "document_type": DocumentTypeFactory().pk,
                "file": SimpleUploadedFile("x.pdf", b"<html>", content_type="application/pdf"),
            },
        )

        assert response.status_code == 200
        assert Document.objects.count() == 0

    def test_replacing_keeps_the_old_version_and_its_history(self, client):
        """The acceptance criterion. "This is the contract now" and "this was the
        contract in March" are both questions somebody will ask."""
        from peopleos.apps.accounts.models import AccessLog
        from peopleos.apps.documents.factories import DocumentFactory

        person = PersonFactory()
        old = DocumentFactory(person=person, document_type=DocumentTypeFactory(name="Employment contract"))
        user = self._hr(client)
        client.get(reverse("documents.DocumentDownloadView", kwargs={"pk": old.pk}))

        client.post(
            f"{reverse('documents.DocumentUploadView', kwargs={'pk': person.pk})}?supersedes={old.pk}",
            {
                "document_type": old.document_type.pk,
                "issued_on": "",
                "expires_on": "",
                "note": "",
                "file": self._pdf(),
            },
        )

        old.refresh_from_db()
        assert old.superseded_by is not None
        assert old.is_current is False
        # Its access history survives the replacement.
        assert AccessLog.objects.filter(object_id=old.pk, user=user).count() == 1
        body = client.get(reverse("documents.PersonDocumentListView", kwargs={"pk": person.pk})).content.decode()
        assert "replaced" in body

    def test_a_document_already_replaced_cannot_be_replaced_again(self, client):
        from peopleos.apps.documents import services
        from peopleos.apps.documents.factories import DocumentFactory

        person = PersonFactory()
        old, new = DocumentFactory(person=person), DocumentFactory(person=person)
        services.supersede(old=old, new=new)
        self._hr(client)

        url = reverse("documents.SupersededDocumentRedirect", kwargs={"pk": person.pk, "document_pk": old.pk})
        assert client.get(url).status_code == 404

    def test_the_file_comes_back_as_an_attachment_and_never_inline(self, client):
        """Nothing the vault holds is rendered by a browser in our origin. That
        is the other half of the reason SVG and HTML are refused at upload."""
        from peopleos.apps.documents.factories import DocumentFactory

        document = DocumentFactory(original_filename="Signed contract.pdf")
        self._hr(client)

        response = client.get(reverse("documents.DocumentDownloadView", kwargs={"pk": document.pk}))

        assert response["Content-Disposition"].startswith("attachment;")
        assert "Signed contract.pdf" in response["Content-Disposition"]
        assert response["Content-Type"] == "application/pdf"
        assert response["X-Content-Type-Options"] == "nosniff"

    def test_the_bytes_that_come_back_are_the_bytes_that_went_in(self, client):
        from peopleos.apps.documents.factories import PDF_BYTES, DocumentFactory

        document = DocumentFactory()
        self._hr(client)

        response = client.get(reverse("documents.DocumentDownloadView", kwargs={"pk": document.pk}))

        assert b"".join(response.streaming_content) == PDF_BYTES

    def test_replacing_something_already_replaced_comes_back_as_a_form_error(self, client):
        """The link is not offered once a document has been replaced, but the
        address can still be typed - and two people filing a replacement at the
        same time would both have been offered it."""
        from peopleos.apps.documents import services
        from peopleos.apps.documents.factories import DocumentFactory

        person = PersonFactory()
        old, new = DocumentFactory(person=person), DocumentFactory(person=person)
        services.supersede(old=old, new=new)
        user = UserFactory(role=roles.HR)
        client.force_login(user)

        response = client.post(
            f"{reverse('documents.DocumentUploadView', kwargs={'pk': person.pk})}?supersedes={old.pk}",
            {
                "document_type": old.document_type.pk,
                "issued_on": "",
                "expires_on": "",
                "note": "",
                "file": self._pdf(),
            },
        )

        assert response.status_code == 200
        assert "already been superseded" in response.content.decode()


class TestTheListDoesNotGrowAQueryPerDocument:
    def test_the_query_count_holds_as_documents_are_added(self, client):
        from peopleos.apps.documents.factories import DocumentFactory

        person = PersonFactory()
        for _ in range(3):
            DocumentFactory(person=person)
        client.force_login(UserFactory(role=roles.HR))
        url = reverse("documents.PersonDocumentListView", kwargs={"pk": person.pk})

        baseline = _count_queries(client, url)

        for _ in range(12):
            DocumentFactory(person=person)

        assert _count_queries(client, url) == baseline
