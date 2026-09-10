"""Who may open a person record, and which parts of it.

Two controls, answering different questions. The permission decides whether this
kind of user may look at person records at all; scope decides whose. A team lead
holds ``view_person`` and still cannot open a stranger's file.
"""

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.people.factories import (
    ContactDetailFactory,
    NextOfKinFactory,
    PersonFactory,
    StatutoryIdentityFactory,
)

pytestmark = pytest.mark.django_db


class TestListView:
    URL = "people.PersonListView"

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(self.URL))
        assert response.status_code == 302
        assert reverse("accounts.LoginView") in response.url

    def test_hr_may_open_it(self, client):
        client.force_login(UserFactory(role=roles.HR))
        assert client.get(reverse(self.URL)).status_code == 200

    def test_finance_is_refused(self, client):
        """Finance holds pay data and has no business in personal files."""
        client.force_login(UserFactory(role=roles.FINANCE))
        assert client.get(reverse(self.URL)).status_code == 403

    def test_a_user_with_no_role_is_refused(self, client):
        client.force_login(UserFactory(can_access=False))
        assert client.get(reverse(self.URL)).status_code == 403

    def test_an_employee_sees_a_list_of_exactly_themselves(self, client):
        user = UserFactory(role=roles.EMPLOYEE)
        mine = PersonFactory(user=user, legal_name="Ada Example")
        PersonFactory(legal_name="Someone Else")

        client.force_login(user)
        response = client.get(reverse(self.URL))

        assert list(response.context["people"]) == [mine]
        assert "Someone Else" not in response.content.decode()


class TestDetailView:
    def _url(self, person):
        return reverse("people.PersonDetailView", kwargs={"pk": person.pk})

    def test_an_employee_may_open_their_own_record(self, client):
        user = UserFactory(role=roles.EMPLOYEE)
        person = PersonFactory(user=user)
        client.force_login(user)

        assert client.get(self._url(person)).status_code == 200

    def test_an_employee_editing_the_url_to_reach_someone_else_gets_404(self, client):
        """404 rather than 403: a 403 would confirm the record exists."""
        user = UserFactory(role=roles.EMPLOYEE)
        PersonFactory(user=user)
        somebody_else = PersonFactory()
        client.force_login(user)

        assert client.get(self._url(somebody_else)).status_code == 404

    def test_a_team_lead_cannot_open_a_stranger(self, client):
        client.force_login(UserFactory(role=roles.TEAM_LEAD))
        assert client.get(self._url(PersonFactory())).status_code == 404

    def test_finance_is_refused_before_scope_is_even_considered(self, client):
        client.force_login(UserFactory(role=roles.FINANCE))
        assert client.get(self._url(PersonFactory())).status_code == 403


class TestWhichSectionsAreShown:
    """Scope decides which record; permission decides which parts of it."""

    def _person(self):
        person = PersonFactory(legal_name="Ada Example")
        StatutoryIdentityFactory(person=person, nin="12345678901")
        ContactDetailFactory(person=person, personal_email="ada.personal@example.test")
        NextOfKinFactory(person=person, full_name="Chidi Example")
        return person

    def test_hr_sees_every_section(self, client):
        person = self._person()
        client.force_login(UserFactory(role=roles.HR))
        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()

        assert "12345678901" in body
        assert "ada.personal@example.test" in body
        assert "Chidi Example" in body

    def test_a_team_lead_sees_the_name_but_not_the_identity_numbers(self, client):
        """The reason sensitive fields are separate models, in one assertion."""
        user = UserFactory(role=roles.TEAM_LEAD)
        person = self._person()
        person.user = user
        person.save()

        client.force_login(user)
        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()

        assert "Ada Example" in body
        assert "12345678901" not in body
        assert "ada.personal@example.test" not in body
        assert "Chidi Example" not in body

    def test_an_employee_sees_their_own_sensitive_sections(self, client):
        user = UserFactory(role=roles.EMPLOYEE)
        person = self._person()
        person.user = user
        person.save()

        client.force_login(user)
        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()

        assert "12345678901" in body


class TestWriteViews:
    def test_hr_may_add_someone(self, client):
        client.force_login(UserFactory(role=roles.HR))
        assert client.get(reverse("people.PersonCreateView")).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_nobody_else_may_add_someone(self, client, role):
        client.force_login(UserFactory(role=role))
        assert client.get(reverse("people.PersonCreateView")).status_code == 403

    def test_hr_may_edit(self, client):
        person = PersonFactory()
        client.force_login(UserFactory(role=roles.HR))
        url = reverse("people.PersonUpdateView", kwargs={"pk": person.pk})
        assert client.get(url).status_code == 200

    def test_an_employee_may_not_edit_even_their_own_record(self, client):
        """Self-service arrives in Step 2.4 as an approval queue, not a form."""
        user = UserFactory(role=roles.EMPLOYEE)
        person = PersonFactory(user=user)
        client.force_login(user)

        url = reverse("people.PersonUpdateView", kwargs={"pk": person.pk})
        assert client.get(url).status_code == 403
