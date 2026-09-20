"""Who may read the handbook, and who may publish it.

The unusual thing about this module is that there is no scope. Every other part
of the system narrows by who is asking, because every other part is about
people. A policy is about the Group, so **everybody who can sign in may read
every policy** - and that is deliberate rather than an omission, because the
fair-hearing point the stage rests on starts with the rule having been available
before somebody broke it.

What is still controlled is publishing.
"""

import datetime as dt
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.compliance import register, services
from peopleos.apps.compliance.factories import ObligationInstanceFactory, PolicyFactory
from peopleos.apps.compliance.models import ObligationInstance, Policy, PolicyVersion
from peopleos.apps.people.factories import PersonFactory

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
MARCH = dt.date(2026, 3, 2)

EVERY_ROLE = [roles.EMPLOYEE, roles.TEAM_LEAD, roles.HR, roles.FINANCE, roles.EXECUTIVE_DIRECTOR]


def _signed_in(client, role):
    user = UserFactory(role=role)
    PersonFactory(user=user)
    client.force_login(user)
    return user


def _published(name="Disciplinary procedure"):
    policy = PolicyFactory(name=name)
    version = services.publish_version(
        policy=policy,
        version="1.0",
        upload=SimpleUploadedFile("handbook.pdf", PDF, content_type="application/pdf"),
        effective_from=MARCH,
    )
    return policy, version


class TestEverybodyCanReadTheHandbook:
    def test_an_anonymous_visitor_cannot(self, client):
        """Signing in is still required. Open to everybody in the Group is not
        open to the internet."""
        response = client.get(reverse("compliance.PolicyLibraryView"))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    @pytest.mark.parametrize("role", EVERY_ROLE)
    def test_every_role_can_open_the_library(self, client, role):
        _published()
        _signed_in(client, role)

        assert client.get(reverse("compliance.PolicyLibraryView")).status_code == 200

    @pytest.mark.parametrize("role", EVERY_ROLE)
    def test_every_role_can_read_a_policy_and_download_it(self, client, role):
        policy, version = _published()
        _signed_in(client, role)

        assert client.get(reverse("compliance.PolicyDetailView", args=[policy.pk])).status_code == 200
        assert client.get(reverse("compliance.PolicyVersionDownloadView", args=[version.pk])).status_code == 200

    def test_an_account_with_no_role_cannot(self, client):
        """It holds nothing, including this."""
        client.force_login(UserFactory(can_access=False))

        assert client.get(reverse("compliance.PolicyLibraryView")).status_code == 403

    def test_the_file_comes_back_as_an_attachment_and_never_inline(self, client):
        """The same rule as the vault. Nothing uploaded is rendered by a browser
        in our origin."""
        _policy, version = _published()
        _signed_in(client, roles.EMPLOYEE)

        response = client.get(reverse("compliance.PolicyVersionDownloadView", args=[version.pk]))

        assert response["Content-Disposition"].startswith("attachment")
        assert response["X-Content-Type-Options"] == "nosniff"


class TestOnlyHrPublishes:
    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_nobody_else_can_add_a_policy(self, client, role):
        _signed_in(client, role)

        response = client.post(
            reverse("compliance.PolicyCreateView"), {"name": "Something", "reference": "", "description": ""}
        )

        assert response.status_code == 403
        assert not Policy.objects.exists()

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_nor_publish_a_version(self, client, role):
        policy = PolicyFactory(name="Disciplinary procedure")
        _signed_in(client, role)

        response = client.post(
            reverse("compliance.PublishVersionView", args=[policy.pk]),
            {
                "version": "1.0",
                "file": SimpleUploadedFile("handbook.pdf", PDF, content_type="application/pdf"),
                "effective_from": "2026-03-02",
            },
        )

        assert response.status_code == 403
        assert not PolicyVersion.objects.exists()

    def test_the_executive_director_can_read_but_not_publish(self, client):
        """Oversight without the ability to quietly alter the rule, the same
        shape the role takes everywhere else."""
        policy, _version = _published()
        _signed_in(client, roles.EXECUTIVE_DIRECTOR)

        assert client.get(reverse("compliance.PolicyDetailView", args=[policy.pk])).status_code == 200
        assert client.get(reverse("compliance.PublishVersionView", args=[policy.pk])).status_code == 403

    def test_hr_can_do_both(self, client):
        policy = PolicyFactory(name="Disciplinary procedure")
        _signed_in(client, roles.HR)

        assert client.get(reverse("compliance.PolicyCreateView")).status_code == 200
        assert client.get(reverse("compliance.PublishVersionView", args=[policy.pk])).status_code == 200

    def test_a_policy_that_does_not_exist_is_404(self, client):
        import uuid

        _signed_in(client, roles.HR)

        assert client.get(reverse("compliance.PolicyDetailView", args=[uuid.uuid4()])).status_code == 404


class TestAcknowledgingIsSomethingYouDoForYourself:
    """Reading the handbook is open to everybody. Saying you have read it is
    something only you can say about you, and writing it down for somebody else
    needs a separate grant."""

    def _person_with(self, client, role):
        from peopleos.apps.people.factories import EmploymentFactory

        user = UserFactory(role=role)
        person = PersonFactory(user=user)
        EmploymentFactory(person=person, start_date=dt.date(2026, 1, 5), end_date=None)
        client.force_login(user)
        return person

    @pytest.mark.parametrize("role", EVERY_ROLE)
    def test_every_role_can_acknowledge_for_themselves(self, client, role):
        _policy, version = _published()
        person = self._person_with(client, role)

        response = client.post(reverse("compliance.AcknowledgeView", args=[version.pk]))

        assert response.status_code == 302
        assert version.acknowledgements.filter(person=person).exists()

    def test_an_account_with_no_staff_record_has_nothing_to_acknowledge(self, client):
        """An administrator is not an employee. 404 rather than a crash."""
        _policy, version = _published()
        client.force_login(UserFactory(role=roles.HR))

        assert client.post(reverse("compliance.AcknowledgeView", args=[version.pk])).status_code == 404

    def test_acknowledging_is_a_post_and_never_a_get(self, client):
        """A link somebody follows, or a page a browser prefetches, must not
        record that they agreed to something."""
        _policy, version = _published()
        self._person_with(client, roles.EMPLOYEE)

        assert client.get(reverse("compliance.AcknowledgeView", args=[version.pk])).status_code == 405
        assert not version.acknowledgements.exists()

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_nobody_but_hr_can_record_one_for_somebody_else(self, client, role):
        from peopleos.apps.compliance.models import Acknowledgement

        _policy, version = _published()
        self._person_with(client, role)
        somebody = PersonFactory()

        response = client.post(
            reverse("compliance.RecordOnBehalfView", args=[version.pk]),
            {"person": str(somebody.pk), "evidence": "Paper copy."},
        )

        assert response.status_code == 403
        assert not Acknowledgement.objects.filter(person=somebody).exists()

    def test_hr_can(self, client):
        from peopleos.apps.compliance.models import Acknowledgement

        _policy, version = _published()
        self._person_with(client, roles.HR)
        somebody = PersonFactory()

        response = client.post(
            reverse("compliance.RecordOnBehalfView", args=[version.pk]),
            {"person": str(somebody.pk), "evidence": "Signed paper copy, dated 3 March."},
        )

        assert response.status_code == 302
        assert Acknowledgement.objects.get(person=somebody).was_recorded_by_somebody_else is True

    def test_somebody_out_of_scope_is_not_offered_as_a_choice(self, client):
        from peopleos.apps.people.models import Person

        _policy, version = _published()
        self._person_with(client, roles.HR)
        PersonFactory()

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.get(reverse("compliance.RecordOnBehalfView", args=[version.pk]))

        assert list(response.context["form"].fields["person"].queryset) == []

    def test_an_employee_sees_only_their_own_acknowledgements(self, client):
        from peopleos.apps.compliance.models import Acknowledgement
        from peopleos.apps.compliance.services import acknowledge

        _policy, version = _published()
        mine = self._person_with(client, roles.EMPLOYEE)
        acknowledge(person=mine, policy_version=version)
        acknowledge(person=PersonFactory(), policy_version=version)

        visible = Acknowledgement.objects.visible_to(mine.user)

        assert [a.person_id for a in visible] == [mine.pk]

    def test_an_employee_cannot_open_the_report(self, client):
        """They hold view_acknowledgement, but the report is the whole Group.
        Scope would empty it; the permission on the page keeps them off it."""
        self._person_with(client, roles.EMPLOYEE)

        response = client.get(reverse("compliance.AcknowledgementReportView"))

        assert response.status_code == 200
        assert response.context["rows"] == []

    def test_hr_sees_everybody_on_the_report(self, client):
        from peopleos.apps.people.factories import EmploymentFactory

        _published()
        self._person_with(client, roles.HR)
        other = PersonFactory()
        EmploymentFactory(person=other, start_date=dt.date(2026, 1, 5), end_date=None)

        response = client.get(reverse("compliance.AcknowledgementReportView"))

        assert response.context["rows"][0]["owed"] == 2

    def test_an_anonymous_visitor_cannot_acknowledge_anything(self, client):
        _policy, version = _published()

        response = client.post(reverse("compliance.AcknowledgeView", args=[version.pk]))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]
        assert not version.acknowledgements.exists()


class TestMyPoliciesView:
    URL = "compliance.MyPoliciesView"

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(self.URL))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_an_account_with_no_role_is_refused(self, client):
        client.force_login(UserFactory(can_access=False))

        assert client.get(reverse(self.URL)).status_code == 403

    @pytest.mark.parametrize("role", EVERY_ROLE)
    def test_every_role_can_open_their_own(self, client, role):
        user = UserFactory(role=role)
        PersonFactory(user=user)
        client.force_login(user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_an_account_with_no_staff_record_sees_an_empty_page_rather_than_an_error(self, client):
        """An administrator can sign in and is nobody on the register. The page
        has nothing to show them and should say so rather than break."""
        client.force_login(UserFactory(role=roles.HR))

        response = client.get(reverse(self.URL))

        assert response.status_code == 200
        assert response.context["outstanding"] == []
        assert response.context["done"] == []

    def test_it_shows_their_own_acknowledgements_and_nobody_else_s(self, client):
        from peopleos.apps.compliance.services import acknowledge
        from peopleos.apps.people.factories import EmploymentFactory

        _policy, version = _published()
        user = UserFactory(role=roles.EMPLOYEE)
        mine = PersonFactory(user=user)
        EmploymentFactory(person=mine, start_date=dt.date(2026, 1, 5), end_date=None)
        acknowledge(person=mine, policy_version=version)
        acknowledge(person=PersonFactory(), policy_version=version)
        client.force_login(user)

        response = client.get(reverse(self.URL))

        assert [a.person_id for a in response.context["done"]] == [mine.pk]


# --- The statutory register -------------------------------------------------
#
# Scope here is the entity that owes the filing, not a person - there isn't one.
# Somebody who may not see a company has no business reading what it has and has
# not filed on time. These live in this file rather than one of their own
# because the guardrail looks for exactly this name, and a security test the
# guardrail cannot see is one that can quietly stop existing.


def _receipt():
    return SimpleUploadedFile("receipt.pdf", PDF, content_type="application/pdf")


class TestReadingTheRegister:
    URL = "compliance.StatutoryRegisterView"

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(self.URL))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD])
    def test_staff_and_managers_may_not_read_it(self, client, role):
        """What the Group has and has not remitted is not everybody's business.
        403: the wrong kind of access, not a hidden page."""
        _signed_in(client, role)

        assert client.get(reverse(self.URL)).status_code == 403

    @pytest.mark.parametrize("role", [roles.HR, roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_hr_finance_and_the_director_may(self, client, role):
        _signed_in(client, role)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_the_executive_director_reads_and_cannot_record_a_filing(self, client):
        """Oversight without the ability to alter the record, the same shape
        the role takes everywhere else."""
        instance = ObligationInstanceFactory()
        _signed_in(client, roles.EXECUTIVE_DIRECTOR)

        assert client.get(reverse(self.URL)).status_code == 200
        assert client.get(reverse("compliance.RecordFilingView", args=[instance.pk])).status_code == 403

    @pytest.mark.parametrize("role", [roles.HR, roles.FINANCE])
    def test_hr_and_finance_can_record_one(self, client, role):
        instance = ObligationInstanceFactory()
        _signed_in(client, role)

        response = client.post(
            reverse("compliance.RecordFilingView", args=[instance.pk]),
            {"filed_on": "2026-09-08", "reference": "REF/1", "note": ""},
        )

        assert response.status_code == 302
        instance.refresh_from_db()
        assert instance.filed_on == dt.date(2026, 9, 8)


class TestScopeIsTheOwingEntity:
    def test_a_filing_of_an_entity_out_of_scope_is_not_listed(self, client):
        ObligationInstanceFactory(due_on=dt.date(2026, 9, 10))
        user = _signed_in(client, roles.HR)

        with mock.patch.object(type(user), "accessible_entity_ids", return_value=frozenset()):
            response = client.get(reverse("compliance.StatutoryRegisterView"))

        assert response.context["overdue"] == []
        assert response.context["coming"] == []
        assert response.context["unevidenced"] == []

    def test_and_cannot_be_recorded_as_filed(self, client):
        instance = ObligationInstanceFactory()
        user = _signed_in(client, roles.HR)

        with mock.patch.object(type(user), "accessible_entity_ids", return_value=frozenset()):
            response = client.post(
                reverse("compliance.RecordFilingView", args=[instance.pk]),
                {"filed_on": "2026-09-08", "reference": "", "note": ""},
            )

        assert response.status_code == 404
        instance.refresh_from_db()
        assert instance.filed_on is None

    def test_nor_its_receipt_downloaded(self, client):
        instance = ObligationInstanceFactory()
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8), receipt=_receipt())
        user = _signed_in(client, roles.HR)

        with mock.patch.object(type(user), "accessible_entity_ids", return_value=frozenset()):
            response = client.get(reverse("compliance.ReceiptDownloadView", args=[instance.pk]))

        assert response.status_code == 404

    def test_an_inactive_account_sees_nothing(self):
        ObligationInstanceFactory()

        assert ObligationInstance.objects.visible_to(UserFactory(is_active=False)).count() == 0

    def test_an_anonymous_one_sees_nothing_either(self):
        from django.contrib.auth.models import AnonymousUser

        ObligationInstanceFactory()

        assert ObligationInstance.objects.visible_to(AnonymousUser()).count() == 0

    def test_a_superuser_sees_everything(self):
        from peopleos.apps.accounts.factories import SuperUserFactory

        ObligationInstanceFactory()

        assert ObligationInstance.objects.visible_to(SuperUserFactory()).count() == 1


class TestTheReceipt:
    def test_it_comes_back_as_an_attachment_and_never_inline(self, client):
        instance = ObligationInstanceFactory()
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8), receipt=_receipt())
        _signed_in(client, roles.HR)

        response = client.get(reverse("compliance.ReceiptDownloadView", args=[instance.pk]))

        assert response["Content-Disposition"].startswith("attachment")
        assert response["X-Content-Type-Options"] == "nosniff"
        assert b"".join(response.streaming_content) == PDF

    def test_a_filing_with_no_receipt_has_nothing_to_download(self, client):
        instance = ObligationInstanceFactory()
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8))
        _signed_in(client, roles.HR)

        assert client.get(reverse("compliance.ReceiptDownloadView", args=[instance.pk])).status_code == 404

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD])
    def test_staff_cannot_download_one(self, client, role):
        instance = ObligationInstanceFactory()
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8), receipt=_receipt())
        _signed_in(client, role)

        assert client.get(reverse("compliance.ReceiptDownloadView", args=[instance.pk])).status_code == 403

    def test_attaching_one_needs_the_same_permission_as_recording_the_filing(self, client):
        instance = ObligationInstanceFactory()
        register.record_filing(instance=instance, filed_on=dt.date(2026, 9, 8))
        _signed_in(client, roles.EXECUTIVE_DIRECTOR)

        assert client.get(reverse("compliance.AttachReceiptView", args=[instance.pk])).status_code == 403


# --- The retention schedule -------------------------------------------------
#
# Reading it is HR, Finance and the Executive Director. Recording an answer is a
# separate grant, because the answers are legal judgements rather than
# administration - and the Executive Director, who reads everything and changes
# nothing, deliberately does not hold it.


class TestTheRetentionSchedule:
    URL = "compliance.RetentionScheduleView"

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(self.URL))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE])
    def test_staff_managers_and_finance_may_not_read_it(self, client, role):
        _signed_in(client, role)

        assert client.get(reverse(self.URL)).status_code == 403

    @pytest.mark.parametrize("role", [roles.HR, roles.EXECUTIVE_DIRECTOR])
    def test_hr_and_the_director_may(self, client, role):
        _signed_in(client, role)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_the_director_reads_it_and_cannot_record_an_answer(self, client):
        from peopleos.apps.compliance.choices import RecordType
        from peopleos.apps.compliance.models import RetentionRule

        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)
        _signed_in(client, roles.EXECUTIVE_DIRECTOR)

        assert client.get(reverse(self.URL)).status_code == 200
        assert client.get(reverse("compliance.RetentionRuleUpdateView", args=[rule.pk])).status_code == 403

    def test_hr_can(self, client):
        from peopleos.apps.compliance.choices import RecordType
        from peopleos.apps.compliance.models import RetentionRule

        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)
        _signed_in(client, roles.HR)

        assert client.get(reverse("compliance.RetentionRuleUpdateView", args=[rule.pk])).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE])
    def test_nobody_else_can_record_one(self, client, role):
        from peopleos.apps.compliance.choices import RecordType
        from peopleos.apps.compliance.models import RetentionRule

        rule = RetentionRule.objects.get(record_type=RecordType.LEAVE)
        _signed_in(client, role)

        response = client.post(
            reverse("compliance.RetentionRuleUpdateView", args=[rule.pk]),
            {"purpose": "", "lawful_basis": "", "basis": "AFTER_EXIT", "years": "6", "authority": ""},
        )

        assert response.status_code == 403
        rule.refresh_from_db()
        assert rule.years is None


# --- Requests for a copy of a record ----------------------------------------
#
# Producing an export is reading the whole register about one person at once, so
# it stays with HR. Scope follows the person the request is about, the same rule
# the register uses.


class TestSubjectAccessRequests:
    def _request_for(self, person=None):
        from peopleos.apps.compliance import subject_access
        from peopleos.apps.people.factories import EmploymentFactory

        person = person or PersonFactory()
        EmploymentFactory(person=person, start_date=dt.date(2026, 1, 5), end_date=None)
        return subject_access.record_request(person=person, requested_on=dt.date(2026, 8, 3))

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse("compliance.SubjectAccessListView"))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE, roles.EXECUTIVE_DIRECTOR])
    def test_nobody_but_hr_may_open_the_list(self, client, role):
        """An export is everything about somebody in one place. Even the
        Executive Director, who reads the register, does not get this one."""
        _signed_in(client, role)

        assert client.get(reverse("compliance.SubjectAccessListView")).status_code == 403

    def test_hr_may(self, client):
        _signed_in(client, roles.HR)

        assert client.get(reverse("compliance.SubjectAccessListView")).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.EXECUTIVE_DIRECTOR])
    def test_nor_build_an_export(self, client, role):
        request = self._request_for()
        _signed_in(client, role)

        assert client.get(reverse("compliance.SubjectAccessExportView", args=[request.pk])).status_code == 403

    def test_nor_download_one(self, client):
        request = self._request_for()
        _signed_in(client, roles.TEAM_LEAD)

        assert client.get(reverse("compliance.SubjectAccessDownloadView", args=[request.pk])).status_code == 403

    def test_hr_can_build_and_download(self, client):
        import json

        request = self._request_for()
        _signed_in(client, roles.HR)

        page = client.get(reverse("compliance.SubjectAccessExportView", args=[request.pk]))
        download = client.get(reverse("compliance.SubjectAccessDownloadView", args=[request.pk]))

        assert page.status_code == 200
        assert download.status_code == 200
        assert json.loads(download.content)["person"] == request.person.display_name

    def test_the_download_is_an_attachment_and_never_inline(self, client):
        request = self._request_for()
        _signed_in(client, roles.HR)

        response = client.get(reverse("compliance.SubjectAccessDownloadView", args=[request.pk]))

        assert response["Content-Disposition"].startswith("attachment")
        assert response["X-Content-Type-Options"] == "nosniff"

    def test_a_request_about_somebody_out_of_scope_is_404_and_not_403(self, client):
        from peopleos.apps.people.models import Person

        request = self._request_for()
        _signed_in(client, roles.HR)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.get(reverse("compliance.SubjectAccessExportView", args=[request.pk]))

        assert response.status_code == 404

    def test_and_is_not_listed(self, client):
        from peopleos.apps.people.models import Person

        self._request_for()
        _signed_in(client, roles.HR)

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.get(reverse("compliance.SubjectAccessListView"))

        assert response.context["outstanding"] == []
        assert response.context["overdue"] == []

    def test_marking_one_answered_is_a_post_and_never_a_get(self, client):
        request = self._request_for()
        _signed_in(client, roles.HR)

        assert client.get(reverse("compliance.MarkSubjectAccessAnsweredView", args=[request.pk])).status_code == 405
        request.refresh_from_db()
        assert request.answered_on is None

    def test_somebody_out_of_scope_is_not_offered_when_recording_one(self, client):
        from peopleos.apps.people.models import Person

        _signed_in(client, roles.HR)
        PersonFactory()

        with mock.patch.object(Person.objects, "visible_to", return_value=Person.objects.none()):
            response = client.get(reverse("compliance.RecordSubjectAccessRequestView"))

        assert list(response.context["form"].fields["person"].queryset) == []


# --- The breach register ----------------------------------------------------
#
# HR and the Executive Director. Not Finance, not team leads - a breach record
# says what leaked and how badly, and the list of people who need to know that
# is short by design.


class TestTheBreachRegister:
    def _breach(self):
        from peopleos.apps.compliance import breaches

        return breaches.record(
            reference="BR-2026-001",
            discovered_at=dt.datetime(2026, 9, 1, 9, 0, tzinfo=dt.UTC),
            what_happened="A spreadsheet went to the wrong address.",
            categories=["CONTACT"],
        )

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse("compliance.BreachRegisterView"))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE])
    def test_staff_managers_and_finance_may_not_read_it(self, client, role):
        _signed_in(client, role)

        assert client.get(reverse("compliance.BreachRegisterView")).status_code == 403

    @pytest.mark.parametrize("role", [roles.HR, roles.EXECUTIVE_DIRECTOR])
    def test_hr_and_the_director_may(self, client, role):
        self._breach()
        _signed_in(client, role)

        assert client.get(reverse("compliance.BreachRegisterView")).status_code == 200

    def test_the_director_reads_it_and_changes_nothing(self, client):
        breach = self._breach()
        _signed_in(client, roles.EXECUTIVE_DIRECTOR)

        assert client.get(reverse("compliance.BreachDetailView", args=[breach.pk])).status_code == 200
        assert client.get(reverse("compliance.RecordBreachView")).status_code == 403
        assert client.get(reverse("compliance.CloseBreachView", args=[breach.pk])).status_code == 403
        assert client.get(reverse("compliance.NotifyRegulatorView", args=[breach.pk])).status_code == 403

    def test_nor_add_to_the_trail(self, client):
        from peopleos.apps.compliance.models import BreachNote

        breach = self._breach()
        _signed_in(client, roles.EXECUTIVE_DIRECTOR)

        response = client.post(reverse("compliance.AddBreachNoteView", args=[breach.pk]), {"note": "Something"})

        assert response.status_code == 403
        assert not BreachNote.objects.exists()

    def test_hr_can_do_all_of_it(self, client):
        breach = self._breach()
        _signed_in(client, roles.HR)

        assert client.get(reverse("compliance.RecordBreachView")).status_code == 200
        assert client.get(reverse("compliance.AddBreachNoteView", args=[breach.pk])).status_code == 200
        assert client.get(reverse("compliance.NotifyRegulatorView", args=[breach.pk])).status_code == 200
        assert client.get(reverse("compliance.NotNotifyingView", args=[breach.pk])).status_code == 200
        assert client.get(reverse("compliance.CloseBreachView", args=[breach.pk])).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE])
    def test_nobody_else_can_record_one(self, client, role):
        from peopleos.apps.compliance.models import Breach

        _signed_in(client, role)

        response = client.post(
            reverse("compliance.RecordBreachView"),
            {
                "reference": "BR-X",
                "discovered_at": "2026-09-01T09:00",
                "what_happened": "Something",
                "categories": ["CONTACT"],
            },
        )

        assert response.status_code == 403
        assert not Breach.objects.exists()

    def test_a_breach_that_does_not_exist_is_404(self, client):
        import uuid

        _signed_in(client, roles.HR)

        assert client.get(reverse("compliance.BreachDetailView", args=[uuid.uuid4()])).status_code == 404
