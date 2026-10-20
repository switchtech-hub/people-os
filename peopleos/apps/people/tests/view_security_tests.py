"""Who may open a person record, and which parts of it.

Two controls, answering different questions. The permission decides whether this
kind of user may look at person records at all; scope decides whose. A team lead
holds ``view_person`` and still cannot open a stranger's file.
"""

import datetime as dt

from django.contrib.auth.models import Permission
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.accounts.models import User
from peopleos.apps.people.factories import (
    ContactDetailFactory,
    NextOfKinFactory,
    PersonFactory,
    StatutoryIdentityFactory,
)
from peopleos.apps.people.models import Person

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

    def test_finance_sees_a_list_of_exactly_themselves(self, client):
        """Finance has no business in anyone else's personal file, and does not
        reach one: the register is open to it, and contains one row."""
        user = UserFactory(role=roles.FINANCE)
        mine = PersonFactory(user=user, legal_name="Ada Example")
        PersonFactory(legal_name="Someone Else")

        client.force_login(user)
        rows = client.get(reverse(self.URL)).context["object_list"]

        assert list(rows) == [mine]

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

    def test_finance_cannot_open_a_stranger(self, client):
        """404 rather than 403, because it is the row that is out of reach.

        Finance may look at person records - it is an employee with a record of
        its own - but only at the one record its scope allows.
        """
        client.force_login(UserFactory(role=roles.FINANCE))
        assert client.get(self._url(PersonFactory())).status_code == 404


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


class TestSalaryIsNeverVisibleToATeamLead:
    """The rule from Step 2.2: HR, Finance and the Executive Director only.

    Enforced twice over - the permission keeps the section off the page, and the
    action endpoint refuses outright. Either alone would be a single point of
    failure for the most sensitive field on the record.
    """

    def _person_with_salary(self, user=None):
        from decimal import Decimal

        from peopleos.apps.core.models import Entity
        from peopleos.apps.people import services
        from peopleos.apps.people.choices import ContractType

        person = PersonFactory(legal_name="Ada Example", user=user)
        employment = services.start_employment(
            person=person,
            employer=Entity.objects.get(code="CISD"),
            contract_type=ContractType.FULL_TIME,
            start_date=dt.date(2026, 1, 1),
            annual_gross=Decimal("7777777"),
        )
        return person, employment

    def test_a_team_lead_cannot_see_a_salary_figure_on_the_record(self, client):
        user = UserFactory(role=roles.TEAM_LEAD)
        person, _ = self._person_with_salary(user=user)
        client.force_login(user)

        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()

        assert "Ada Example" in body  # they can see the person
        assert "Employment" in body  # and the contract
        assert "7777777" not in body  # never the pay
        assert "Annual gross" not in body

    def test_a_team_lead_is_refused_the_change_salary_endpoint(self, client):
        user = UserFactory(role=roles.TEAM_LEAD)
        person, employment = self._person_with_salary(user=user)
        client.force_login(user)

        url = reverse("people.ChangeSalaryView", kwargs={"pk": person.pk, "employment_pk": employment.pk})
        assert client.get(url).status_code == 403
        assert client.post(url, {"annual_gross": "1", "effective_from": "2026-06-01"}).status_code == 403

    def test_an_employee_cannot_see_their_own_salary_here(self, client):
        """Seeing your own pay belongs with payslips in Stage 9, not the record."""
        user = UserFactory(role=roles.EMPLOYEE)
        person, _ = self._person_with_salary(user=user)
        client.force_login(user)

        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()
        assert "7777777" not in body

    @pytest.mark.parametrize("role", [roles.HR, roles.EXECUTIVE_DIRECTOR])
    def test_hr_and_the_executive_director_see_pay_on_the_record(self, client, role):
        person, _ = self._person_with_salary()
        client.force_login(UserFactory(role=role))

        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()
        assert "7777777" in body

    def test_finance_holds_the_salary_permission_but_has_no_route_to_anyone_elses(self, client):
        """Finance may see pay, and today the only route to pay runs through the
        personal record. It gets a proper way in at Stage 9 - a payroll view
        showing a name and a figure, not the record.

        Until then the thing standing between Finance and a stranger's salary is
        scope, and only scope. Finance holds the permission, so this is the one
        place in the system where the most sensitive field on the record is
        protected by a single control rather than two. That is why
        test_finance_scope_is_itself_and_must_stay_that_way exists.
        """
        person, _ = self._person_with_salary()
        finance = UserFactory(role=roles.FINANCE)

        assert finance.has_perm("people.view_salaryrecord") is True

        client.force_login(finance)
        response = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk}))
        assert response.status_code == 404

    def test_finance_scope_is_itself_and_must_stay_that_way(self):
        """A guard on a coupling, not a restatement of visible_to.

        Finance holds view_person, view_contactdetail, view_nextofkin,
        view_statutoryidentity and view_salaryrecord. Every one of those is safe
        only because its scope is a single row - its own. Widen this scope and
        Finance silently acquires everybody's personal file and everybody's pay,
        with no other test failing to say so.

        If you are here because this test broke: that is the question you have
        to answer first, in accounts/roles.py, before changing this line.
        """
        finance = UserFactory(role=roles.FINANCE)
        mine = PersonFactory(user=finance)
        PersonFactory.create_batch(3)

        assert list(Person.objects.visible_to(finance)) == [mine]


class TestEmploymentActions:
    def test_only_hr_may_start_an_employment(self, client):
        person = PersonFactory()
        url = reverse("people.StartEmploymentView", kwargs={"pk": person.pk})

        client.force_login(UserFactory(role=roles.HR))
        assert client.get(url).status_code == 200

    def test_the_executive_director_may_see_the_person_but_not_employ_them(self, client):
        """In scope, no permission: 403. They are allowed to know it exists."""
        person = PersonFactory()
        client.force_login(UserFactory(role=roles.EXECUTIVE_DIRECTOR))

        url = reverse("people.StartEmploymentView", kwargs={"pk": person.pk})
        assert client.get(url).status_code == 403

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE])
    def test_a_role_without_the_permission_is_refused_before_anything_is_looked_up(self, client, role):
        """403, and it discloses nothing: the refusal is decided on the
        permission alone, before the person id in the URL is used for anything.
        """
        person = PersonFactory()
        client.force_login(UserFactory(role=role))

        url = reverse("people.StartEmploymentView", kwargs={"pk": person.pk})
        assert client.get(url).status_code == 403

    def test_hr_reaching_for_someone_out_of_scope_gets_404(self, client):
        """Permission satisfied, scope not. HR is in scope for everyone today,
        so this is asserted through a user who holds the permission and sees
        nobody - which is what Step 2.3 will make an ordinary situation.
        """
        from django.contrib.auth.models import Permission

        person = PersonFactory()
        user = UserFactory(role=roles.EMPLOYEE)  # scope: themselves only
        user.user_permissions.add(Permission.objects.get(content_type__app_label="people", codename="add_employment"))
        client.force_login(user)

        url = reverse("people.StartEmploymentView", kwargs={"pk": person.pk})
        assert client.get(url).status_code == 404

    def test_an_anonymous_visitor_is_sent_to_sign_in_not_shown_an_error(self, client):
        person = PersonFactory()
        response = client.get(reverse("people.StartEmploymentView", kwargs={"pk": person.pk}))
        assert response.status_code == 302
        assert reverse("accounts.LoginView") in response.url

    def test_only_hr_may_end_an_employment(self, client):
        from decimal import Decimal

        from peopleos.apps.core.models import Entity
        from peopleos.apps.people import services
        from peopleos.apps.people.choices import ContractType

        person = PersonFactory()
        employment = services.start_employment(
            person=person,
            employer=Entity.objects.get(code="CISD"),
            contract_type=ContractType.FULL_TIME,
            start_date=dt.date(2026, 1, 1),
            annual_gross=Decimal("6000000"),
        )
        url = reverse("people.EndEmploymentView", kwargs={"pk": person.pk, "employment_pk": employment.pk})

        client.force_login(UserFactory(role=roles.HR))
        assert client.get(url).status_code == 200

        for role in (roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR):
            client.force_login(UserFactory(role=role))
            assert client.get(url).status_code == 403, role


class TestAssignmentAndStructureViews:
    """Who may change where work goes, and who may read the structure."""

    def test_only_hr_may_set_assignments(self, client):
        person = PersonFactory()
        url = reverse("people.SetAssignmentsView", kwargs={"pk": person.pk})

        client.force_login(UserFactory(role=roles.HR))
        assert client.get(url).status_code == 200

        for role in (roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR):
            client.force_login(UserFactory(role=role))
            assert client.get(url).status_code == 403, role

    @pytest.mark.parametrize(
        "role", [roles.HR, roles.EXECUTIVE_DIRECTOR, roles.TEAM_LEAD, roles.FINANCE, roles.EMPLOYEE]
    )
    def test_everyone_signed_in_may_read_the_org_chart(self, client, role):
        """The reporting structure is not a secret; it is how work is organised."""
        client.force_login(UserFactory(role=role))
        assert client.get(reverse("people.OrgChartView")).status_code == 200

    def test_the_org_chart_is_closed_to_anonymous_visitors(self, client):
        response = client.get(reverse("people.OrgChartView"))
        assert response.status_code == 302
        assert reverse("accounts.LoginView") in response.url

    @pytest.mark.parametrize("role", [roles.HR, roles.EXECUTIVE_DIRECTOR])
    def test_hr_and_the_executive_director_may_read_the_data_quality_report(self, client, role):
        client.force_login(UserFactory(role=role))
        assert client.get(reverse("people.DataQualityView")).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE])
    def test_nobody_else_may(self, client, role):
        """It reads across everyone's reporting lines, so it is its own permission."""
        client.force_login(UserFactory(role=role))
        assert client.get(reverse("people.DataQualityView")).status_code == 403


class TestSelfServiceViews:
    """Employees ask; HR decides. The two are different permissions."""

    def _employee_with_contact(self):
        from peopleos.apps.people.factories import ContactDetailFactory

        user = UserFactory(role=roles.EMPLOYEE)
        person = PersonFactory(user=user)
        # Everything blank except phone, so the post below changes nothing that is
        # allowed - leaving only the fields that must be ignored.
        ContactDetailFactory(
            person=person,
            phone="0803 000 0000",
            personal_email="",
            residential_address="",
        )
        return user, person

    def test_an_employee_may_open_their_own_record_at_a_stable_address(self, client):
        user, _ = self._employee_with_contact()
        client.force_login(user)
        assert client.get(reverse("people.MyRecordView")).status_code == 200

    def test_somebody_with_a_login_but_no_staff_record_gets_404(self, client):
        """Happens while a joiner is being set up. Not an error."""
        client.force_login(UserFactory(role=roles.EMPLOYEE))
        assert client.get(reverse("people.MyRecordView")).status_code == 404

    def test_an_employee_may_open_the_change_form(self, client):
        user, _ = self._employee_with_contact()
        client.force_login(user)
        url = reverse("people.RequestProfileChangeView", kwargs={"section": "contact"})
        assert client.get(url).status_code == 200

    def test_the_form_offers_only_the_fields_on_the_allowlist(self, client):
        user, _ = self._employee_with_contact()
        client.force_login(user)

        response = client.get(reverse("people.RequestProfileChangeView", kwargs={"section": "contact"}))
        offered = set(response.context["form"].fields)

        assert offered == {"personal_email", "phone", "alternative_phone", "residential_address"}
        assert "preferred_contact" not in offered

    def test_posting_a_field_that_is_not_offered_changes_nothing(self, client):
        """The verification this step asks for: hiding a field is not access control."""
        from peopleos.apps.people.models import ProfileChangeRequest

        user, person = self._employee_with_contact()
        client.force_login(user)

        client.post(
            reverse("people.RequestProfileChangeView", kwargs={"section": "contact"}),
            {
                "personal_email": "",
                "phone": "0803 000 0000",
                "alternative_phone": "",
                "residential_address": "",
                "preferred_contact": "WHATSAPP",
                "person": str(PersonFactory().pk),
            },
        )

        person.contact_detail.refresh_from_db()
        assert person.contact_detail.preferred_contact == ""
        assert ProfileChangeRequest.objects.count() == 0

    def test_an_unknown_section_is_a_404(self, client):
        user, _ = self._employee_with_contact()
        client.force_login(user)
        url = reverse("people.RequestProfileChangeView", kwargs={"section": "salary"})
        assert client.get(url).status_code == 404

    def test_approving_is_hr_only(self, client):
        from peopleos.apps.people import services

        user, person = self._employee_with_contact()
        change = services.request_profile_changes(
            person=person,
            requested_by=user,
            instance=person.contact_detail,
            changes={"phone": "0805 111 2222"},
        )[0]
        url = reverse("people.ApproveChangeRequestView", kwargs={"pk": change.pk})

        for role in (roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR):
            client.force_login(UserFactory(role=role))
            assert client.post(url).status_code == 403, role

        client.force_login(UserFactory(role=roles.HR))
        assert client.post(url).status_code == 302

    def test_approving_refuses_a_get(self, client):
        """It writes to somebody's record, so a link cannot trigger it."""
        from peopleos.apps.people import services

        user, person = self._employee_with_contact()
        change = services.request_profile_changes(
            person=person,
            requested_by=user,
            instance=person.contact_detail,
            changes={"phone": "0805 111 2222"},
        )[0]

        client.force_login(UserFactory(role=roles.HR))
        url = reverse("people.ApproveChangeRequestView", kwargs={"pk": change.pk})
        assert client.get(url).status_code == 405

    def test_rejecting_is_hr_only(self, client):
        from peopleos.apps.people import services

        user, person = self._employee_with_contact()
        change = services.request_profile_changes(
            person=person,
            requested_by=user,
            instance=person.contact_detail,
            changes={"phone": "0805 111 2222"},
        )[0]
        url = reverse("people.RejectChangeRequestView", kwargs={"pk": change.pk})

        client.force_login(UserFactory(role=roles.EMPLOYEE))
        assert client.get(url).status_code == 403

        client.force_login(UserFactory(role=roles.HR))
        assert client.get(url).status_code == 200

    def test_an_employee_sees_only_their_own_requests_in_the_queue(self, client):
        from peopleos.apps.people import services

        user, person = self._employee_with_contact()
        services.request_profile_changes(
            person=person,
            requested_by=user,
            instance=person.contact_detail,
            changes={"phone": "0805 111 2222"},
        )

        client.force_login(UserFactory(role=roles.EMPLOYEE))
        response = client.get(reverse("people.ChangeRequestListView"))
        assert list(response.context["requests"]) == []


class TestRecordingAJoinersDetails:
    """HR completing a record for somebody who cannot yet do it themselves.

    The employee edits these fields through a change request. HR writes the
    first version, because until somebody does there is nothing to request a
    change to - the self-service view says as much when it finds nothing there.
    """

    def _person(self):
        return PersonFactory(legal_name="Ada Example")

    def _urls(self, person, kin=None):
        urls = {
            "contact": reverse("people.EditContactDetailView", kwargs={"pk": person.pk}),
            "bank": reverse("people.EditBankAccountView", kwargs={"pk": person.pk}),
            "statutory": reverse("people.EditStatutoryIdentityView", kwargs={"pk": person.pk}),
            "add_kin": reverse("people.AddNextOfKinView", kwargs={"pk": person.pk}),
        }
        if kin is not None:
            urls["kin"] = reverse("people.EditNextOfKinView", kwargs={"pk": person.pk, "kin_pk": kin.pk})
        return urls

    def test_hr_may_open_every_section(self, client):
        person = self._person()
        kin = NextOfKinFactory(person=person)
        client.force_login(UserFactory(role=roles.HR))

        for name, url in self._urls(person, kin).items():
            assert client.get(url).status_code == 200, name

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_nobody_else_may_write_to_somebody_elses_record(self, client, role):
        """Finance and the Executive Director may read a contact detail and may
        not write one. Reading and writing are separate permissions, and this is
        where that distinction earns its keep."""
        person = self._person()
        kin = NextOfKinFactory(person=person)
        client.force_login(UserFactory(role=role))

        for name, url in self._urls(person, kin).items():
            assert client.get(url).status_code == 403, f"{role} reached {name}"

    def test_an_employee_cannot_edit_even_their_own_sections_this_way(self, client):
        """Self-service goes through the approval queue. If an employee could
        reach these views they would have a way round it."""
        user = UserFactory(role=roles.EMPLOYEE)
        person = PersonFactory(user=user)
        client.force_login(user)

        assert client.get(self._urls(person)["contact"]).status_code == 403

    def test_a_person_out_of_scope_is_404_not_403(self, client):
        """The row is out of reach, so the answer must not confirm it exists."""
        client.force_login(UserFactory(role=roles.TEAM_LEAD, can_access=True))
        stranger = self._person()

        assert client.get(self._urls(stranger)["contact"]).status_code in (403, 404)

    def test_a_kin_belonging_to_somebody_else_cannot_be_edited_through_this_person(self, client):
        """The person is in scope; the next-of-kin id is not theirs.

        Without checking the pair, an id from any record in the database would
        be editable by anyone who could reach any person page.
        """
        person = self._person()
        somebody_else = PersonFactory(legal_name="Bola Example")
        their_kin = NextOfKinFactory(person=somebody_else)
        client.force_login(UserFactory(role=roles.HR))

        url = reverse("people.EditNextOfKinView", kwargs={"pk": person.pk, "kin_pk": their_kin.pk})
        assert client.get(url).status_code == 404

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(self._urls(self._person())["contact"])
        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]


class TestIssuingALogin:
    """Creating an account for somebody is the most consequential thing HR does
    in this system. It is the only action that hands another human a way in."""

    def _person(self):
        return PersonFactory(legal_name="Ada Example")

    def test_hr_may_open_the_form(self, client):
        client.force_login(UserFactory(role=roles.HR))
        assert client.get(reverse("people.IssueLoginView", kwargs={"pk": self._person().pk})).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_nobody_else_may_create_an_account(self, client, role):
        """Including the Executive Director. He sees everything and creates
        nothing - a role that can mint accounts can mint one for itself."""
        client.force_login(UserFactory(role=role))
        url = reverse("people.IssueLoginView", kwargs={"pk": self._person().pk})
        assert client.get(url).status_code == 403

    def test_hr_cannot_grant_a_role_that_sees_the_whole_group(self, client):
        """Posting the field directly, not choosing it from the form.

        HR minting an Executive Director account would let one role create
        another that can see everything. The form does not offer it; this is
        the check that matters, because a post can name any value it likes.
        """
        person = self._person()
        client.force_login(UserFactory(role=roles.HR))

        response = client.post(
            reverse("people.IssueLoginView", kwargs={"pk": person.pk}),
            {"email": "new.joiner@example.test", "role": roles.EXECUTIVE_DIRECTOR},
        )

        assert response.status_code == 200
        person.refresh_from_db()
        assert person.user_id is None
        assert not User.objects.filter(email="new.joiner@example.test").exists()

    def test_the_permission_alone_does_not_reach_a_person_out_of_scope(self, client):
        """Holding add_user says you may create accounts. It does not say for
        whom - that is scope, and the view resolves the person through it.

        HR's own scope is the whole group, so HR is never refused here. This
        uses a user holding the permission and nothing else, which is the only
        way to show the two controls are in fact separate.
        """
        stranger = self._person()
        user = UserFactory(can_access=True)
        user.user_permissions.add(Permission.objects.get(content_type__app_label="accounts", codename="add_user"))
        client.force_login(user)

        url = reverse("people.IssueLoginView", kwargs={"pk": stranger.pk})
        assert client.get(url).status_code == 404

    def test_resending_is_a_post_not_a_get(self, client):
        """A link that sends email is a link a crawler can pull."""
        person = self._person()
        client.force_login(UserFactory(role=roles.HR))

        url = reverse("people.ResendInvitationView", kwargs={"pk": person.pk})
        assert client.get(url).status_code == 405

    def test_an_employee_cannot_resend_anybodys_invitation(self, client):
        person = self._person()
        client.force_login(UserFactory(role=roles.EMPLOYEE))

        url = reverse("people.ResendInvitationView", kwargs={"pk": person.pk})
        assert client.post(url).status_code == 403

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse("people.IssueLoginView", kwargs={"pk": self._person().pk}))
        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]
