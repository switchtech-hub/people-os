"""Person screens: rendering, query cost, and the audit trail they leave."""

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.accounts.models import AccessLog
from peopleos.apps.people.factories import BankAccountFactory, ContactDetailFactory, PersonFactory
from peopleos.apps.people.models import ContactDetail, Person

pytestmark = pytest.mark.django_db


class TestListView:
    def test_it_lists_people_by_name(self, client):
        PersonFactory(legal_name="Bola Example")
        PersonFactory(legal_name="Ada Example")
        client.force_login(UserFactory(role=roles.HR))

        response = client.get(reverse("people.PersonListView"))
        names = [p.legal_name for p in response.context["people"]]

        assert names == ["Ada Example", "Bola Example"]

    def test_the_query_count_does_not_grow_with_the_number_of_people(self, client):
        """A fixed number would pass an N+1 that happens to equal it."""
        client.force_login(UserFactory(role=roles.HR))
        for _ in range(3):
            ContactDetailFactory()

        with CaptureQueriesContext(connection) as small:
            client.get(reverse("people.PersonListView"))

        for _ in range(20):
            ContactDetailFactory()

        with CaptureQueriesContext(connection) as large:
            client.get(reverse("people.PersonListView"))

        assert Person.objects.count() == 23
        assert len(large) == len(small)

    def test_it_says_how_many_people_are_on_the_register(self, client):
        """The first version of this said "0 people" above twenty rows."""
        PersonFactory.create_batch(3)
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("people.PersonListView")).content.decode()
        assert "3 people on the register" in body

    def test_the_count_is_singular_for_one_person(self, client):
        user = UserFactory(role=roles.EMPLOYEE)
        PersonFactory(user=user)
        client.force_login(user)

        body = client.get(reverse("people.PersonListView")).content.decode()
        assert "1 person on the register" in body

    def test_the_count_covers_every_page_not_just_this_one(self, client):
        PersonFactory.create_batch(55)
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("people.PersonListView")).content.decode()
        assert "55 people on the register" in body

    def test_someone_who_has_left_is_still_listed_and_marked(self, client):
        PersonFactory(legal_name="Former Colleague", is_active=False)
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("people.PersonListView")).content.decode()
        assert "Former Colleague" in body
        assert "Left" in body


class TestDetailViewLeavesATrail:
    def test_opening_a_record_writes_one_access_log_row(self, client):
        person = PersonFactory()
        hr = UserFactory(role=roles.HR)
        client.force_login(hr)

        client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk}))

        entry = AccessLog.objects.for_object(person).get()
        assert entry.user == hr
        assert entry.view_name == "PersonDetailView"

    def test_opening_it_twice_leaves_two_rows(self, client):
        person = PersonFactory()
        client.force_login(UserFactory(role=roles.HR))
        url = reverse("people.PersonDetailView", kwargs={"pk": person.pk})

        client.get(url)
        client.get(url)

        assert AccessLog.objects.for_object(person).count() == 2

    def test_a_refused_read_is_not_recorded_as_a_read(self, client):
        """Nothing was disclosed, so nothing belongs in the log."""
        person = PersonFactory()
        client.force_login(UserFactory(role=roles.EMPLOYEE))

        client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk}))

        assert AccessLog.objects.for_object(person).count() == 0

    def test_hr_can_reach_the_log_for_one_person_from_their_page(self, client):
        person = PersonFactory()
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()

        assert f"type=people.person&amp;id={person.pk}" in body


class TestWriting:
    @staticmethod
    def _get_token(client, url):
        import re

        html = client.get(url).content.decode()
        match = re.search(r'name="_form_token" value="([^"]+)"', html)
        assert match, "form token not found in the page"
        return match.group(1)

    def test_hr_can_add_someone_to_the_register(self, client):
        client.force_login(UserFactory(role=roles.HR))
        url = reverse("people.PersonCreateView")
        token = self._get_token(client, url)

        client.post(url, {"legal_name": "Ada Example", "preferred_name": "Ada", "gender": "F", "is_active": "on", "_form_token": token})

        person = Person.objects.get(legal_name="Ada Example")
        assert person.display_name == "Ada"

    def test_a_person_needs_a_legal_name(self, client):
        client.force_login(UserFactory(role=roles.HR))

        response = client.post(reverse("people.PersonCreateView"), {"legal_name": "", "gender": "F"})

        assert response.status_code == 200
        assert Person.objects.count() == 0

    def test_a_duplicate_name_warns_before_creating(self, client):
        PersonFactory(legal_name="Ada Example")
        client.force_login(UserFactory(role=roles.HR))
        url = reverse("people.PersonCreateView")
        token = self._get_token(client, url)

        response = client.post(
            url,
            {"legal_name": "Ada Example", "preferred_name": "", "gender": "F", "is_active": "on", "_form_token": token},
        )

        assert response.status_code == 200
        assert Person.objects.filter(legal_name="Ada Example").count() == 1
        assert b"already on the register" in response.content

    def test_confirming_after_the_warning_creates_the_second_person(self, client):
        PersonFactory(legal_name="Ada Example")
        client.force_login(UserFactory(role=roles.HR))
        url = reverse("people.PersonCreateView")
        token = self._get_token(client, url)

        response = client.post(
            url,
            {
                "legal_name": "Ada Example",
                "preferred_name": "",
                "gender": "F",
                "is_active": "on",
                "_form_token": token,
                "_confirmed_name": "Ada Example",
            },
        )

        assert response.status_code == 302
        assert Person.objects.filter(legal_name="Ada Example").count() == 2

    def test_confirmed_name_must_match_to_skip_the_warning(self, client):
        PersonFactory(legal_name="Ada Example")
        client.force_login(UserFactory(role=roles.HR))
        url = reverse("people.PersonCreateView")
        token = self._get_token(client, url)

        response = client.post(
            url,
            {
                "legal_name": "Ada Example",
                "preferred_name": "",
                "gender": "F",
                "is_active": "on",
                "_form_token": token,
                "_confirmed_name": "Someone Else",
            },
        )

        assert response.status_code == 200
        assert Person.objects.filter(legal_name="Ada Example").count() == 1

    def test_name_match_excludes_the_person_being_edited(self):
        from peopleos.apps.people.forms import PersonForm

        person = PersonFactory(legal_name="Ada Example")
        form = PersonForm(
            data={"legal_name": "Ada Example", "gender": "F", "is_active": True},
            instance=person,
        )
        form.is_valid()
        assert form.name_matches() == []

    def test_name_match_returns_empty_for_blank_name(self):
        from peopleos.apps.people.forms import PersonForm

        form = PersonForm(data={"legal_name": "", "gender": "F", "is_active": True})
        form.is_valid()
        assert form.name_matches() == []

    def test_double_submit_does_not_create_two_people(self, client):
        client.force_login(UserFactory(role=roles.HR))
        url = reverse("people.PersonCreateView")
        token = self._get_token(client, url)

        data = {"legal_name": "Ada Example", "gender": "F", "is_active": "on", "_form_token": token}
        first = client.post(url, data)
        second = client.post(url, data)

        assert first.status_code == 302
        assert second.status_code == 302
        assert Person.objects.filter(legal_name="Ada Example").count() == 1

    def test_missing_form_token_redirects_without_creating(self, client):
        client.force_login(UserFactory(role=roles.HR))

        response = client.post(
            reverse("people.PersonCreateView"),
            {"legal_name": "Ada Example", "gender": "F", "is_active": "on"},
        )

        assert response.status_code == 302
        assert Person.objects.count() == 0

    def test_hr_can_correct_a_record(self, client):
        person = PersonFactory(legal_name="Ada Exmaple")
        client.force_login(UserFactory(role=roles.HR))

        client.post(
            reverse("people.PersonUpdateView", kwargs={"pk": person.pk}),
            {"legal_name": "Ada Example", "preferred_name": "Ada", "gender": "F", "is_active": "on"},
        )

        person.refresh_from_db()
        assert person.legal_name == "Ada Example"


class TestNavigation:
    def test_people_appears_in_the_sidebar_for_someone_who_may_see_it(self, client):
        client.force_login(UserFactory(role=roles.HR))
        body = client.get(reverse("core.HomeView")).content.decode()
        assert f'href="{reverse("people.PersonListView")}"' in body

    def test_the_register_appears_for_finance_but_holds_only_themselves(self, client):
        """Finance signs in as an employee too, and sees its own record like one.

        Matched on the exact href: /people/ is a prefix of /people/org-chart/,
        so a substring check would pass by accident.
        """
        user = UserFactory(role=roles.FINANCE)
        PersonFactory(user=user, legal_name="Ada Example")
        PersonFactory(legal_name="Somebody Else")
        client.force_login(user)

        body = client.get(reverse("core.HomeView")).content.decode()
        assert f'href="{reverse("people.PersonListView")}"' in body

        register = client.get(reverse("people.PersonListView")).content.decode()
        assert "Ada Example" in register
        assert "Somebody Else" not in register

    def test_the_reporting_structure_report_is_only_offered_to_hr_and_the_ed(self, client):
        for role, expected in (
            (roles.HR, True),
            (roles.EXECUTIVE_DIRECTOR, True),
            (roles.FINANCE, False),
            (roles.TEAM_LEAD, False),
            (roles.EMPLOYEE, False),
        ):
            client.force_login(UserFactory(role=role))
            body = client.get(reverse("core.HomeView")).content.decode()
            assert (f'href="{reverse("people.DataQualityView")}"' in body) is expected, role


class TestRecordingAJoinersDetails:
    """The other half of adding somebody: what you can write down about them."""

    def _hr(self, client):
        user = UserFactory(role=roles.HR)
        client.force_login(user)
        return user

    def test_opening_the_form_writes_nothing(self, client):
        """A GET that creates a row is a GET with a side effect, and those are
        the ones that fire twice when somebody refreshes."""
        person = PersonFactory()
        self._hr(client)

        client.get(reverse("people.EditContactDetailView", kwargs={"pk": person.pk}))

        assert not ContactDetail.objects.filter(person=person).exists()

    def test_hr_records_contact_details_for_somebody_who_had_none(self, client):
        person = PersonFactory()
        self._hr(client)

        response = client.post(
            reverse("people.EditContactDetailView", kwargs={"pk": person.pk}),
            {
                "personal_email": "ada@example.test",
                "phone": "+2348030000000",
                "alternative_phone": "",
                "residential_address": "12 Demo Close",
                "preferred_contact": "EMAIL",
            },
        )

        assert response.status_code == 302
        contact = ContactDetail.objects.get(person=person)
        assert contact.phone == "+2348030000000"

    def test_editing_again_updates_rather_than_duplicating(self, client):
        person = PersonFactory()
        ContactDetailFactory(person=person, phone="+2348030000000")
        self._hr(client)

        client.post(
            reverse("people.EditContactDetailView", kwargs={"pk": person.pk}),
            {
                "personal_email": "",
                "phone": "+2348079999999",
                "alternative_phone": "",
                "residential_address": "",
                "preferred_contact": "PHONE",
            },
        )

        assert ContactDetail.objects.filter(person=person).count() == 1
        assert ContactDetail.objects.get(person=person).phone == "+2348079999999"

    def test_a_person_may_have_more_than_one_next_of_kin(self, client):
        """It is a list, not a field. People name a spouse and a sibling."""
        person = PersonFactory()
        self._hr(client)
        url = reverse("people.AddNextOfKinView", kwargs={"pk": person.pk})

        for name in ("First Kin", "Second Kin"):
            client.post(
                url,
                {
                    "full_name": name,
                    "relationship": "Sibling",
                    "phone": "+2348030000000",
                    "alternative_phone": "",
                    "email": "",
                    "address": "",
                    "is_primary": "",
                },
            )

        assert set(person.next_of_kin.values_list("full_name", flat=True)) == {"First Kin", "Second Kin"}

    def test_hr_records_a_bank_account(self, client):
        person = PersonFactory()
        self._hr(client)

        client.post(
            reverse("people.EditBankAccountView", kwargs={"pk": person.pk}),
            {"bank_name": "Demo Bank", "account_name": "Ada Example", "account_number": "0123456789"},
        )

        assert person.bank_account.bank_name == "Demo Bank"

    def test_the_record_shows_the_bank_account_it_has_always_been_allowed_to_show(self, client):
        """HR held view_bankaccount from Stage 1 and the page never rendered it."""
        person = PersonFactory()
        BankAccountFactory(person=person, bank_name="Demo Bank")
        self._hr(client)

        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()

        assert "Demo Bank" in body


class TestMyRecordIsOnlyOfferedToPeopleWhoHaveOne:
    """Having a login and having a staff record are different things.

    A superuser has every permission in the system and no record at all, so
    permission alone is the wrong question to ask before showing the link.
    """

    def test_the_link_is_hidden_when_there_is_no_record_behind_it(self, client):
        user = UserFactory(role=roles.HR)  # HR, so the permission is there
        client.force_login(user)

        body = client.get(reverse("core.HomeView")).content.decode()

        assert f'href="{reverse("people.MyRecordView")}"' not in body
        assert user.has_staff_record is False

    def test_the_link_appears_once_a_record_points_at_them(self, client):
        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)

        body = client.get(reverse("core.HomeView")).content.decode()

        assert f'href="{reverse("people.MyRecordView")}"' in body
        assert user.has_staff_record is True

    def test_an_administrator_holds_every_permission_and_still_has_no_record(self, client):
        """The case that produced the dead link: admin@demo.test in the demo data."""
        from peopleos.apps.accounts.factories import SuperUserFactory

        admin = SuperUserFactory()
        client.force_login(admin)

        body = client.get(reverse("core.HomeView")).content.decode()

        assert admin.has_perm("people.view_person") is True
        assert f'href="{reverse("people.MyRecordView")}"' not in body

    def test_typing_the_address_anyway_still_says_what_is_wrong(self, client):
        """Hiding a link is not access control, and this is not a security
        boundary - it is a courtesy. The view still has to answer."""
        client.force_login(UserFactory(role=roles.HR))

        assert client.get(reverse("people.MyRecordView")).status_code == 404
