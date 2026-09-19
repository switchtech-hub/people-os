"""Working the policy library through the actual screens.

The rules have their own tests in ``test_policies.py`` and the access controls in
``view_security_tests.py``. What is pinned here is that HR can get from nothing
to a second version in force without the system letting them create the one
state the model exists to prevent.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.compliance import services
from peopleos.apps.compliance.factories import PolicyFactory
from peopleos.apps.compliance.models import Policy, PolicyVersion
from peopleos.apps.people.factories import PersonFactory

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
MARCH = dt.date(2026, 3, 2)


def _hr(client):
    user = UserFactory(role=roles.HR)
    PersonFactory(user=user)
    client.force_login(user)
    return user


def _upload(name="handbook.pdf", data=PDF):
    return SimpleUploadedFile(name, data, content_type="application/pdf")


class TestAddingAPolicy:
    def test_it_lands_in_the_library_with_nothing_published(self, client):
        """A gap that is invisible is one nobody fills."""
        _hr(client)

        response = client.post(
            reverse("compliance.PolicyCreateView"),
            {"name": "Disciplinary procedure", "reference": "HR-03", "description": "Queries and panels."},
        )

        assert response.status_code == 302
        assert Policy.objects.get(name="Disciplinary procedure").reference == "HR-03"
        assert "nothing published" in client.get(reverse("compliance.PolicyLibraryView")).content.decode()

    def test_two_policies_cannot_share_a_name(self, client):
        _hr(client)
        PolicyFactory(name="Disciplinary procedure")

        response = client.post(
            reverse("compliance.PolicyCreateView"),
            {"name": "Disciplinary procedure", "reference": "", "description": ""},
        )

        assert response.status_code == 200
        assert Policy.objects.filter(name="Disciplinary procedure").count() == 1


class TestPublishingAVersion:
    def test_the_first_one_goes_into_force(self, client):
        _hr(client)
        policy = PolicyFactory(name="Disciplinary procedure")

        response = client.post(
            reverse("compliance.PublishVersionView", args=[policy.pk]),
            {"version": "1.0", "file": _upload(), "effective_from": "2026-03-02", "summary_of_changes": ""},
        )

        assert response.status_code == 302
        assert policy.current_version(MARCH).label == "1.0"

    def test_the_form_warns_what_publishing_will_close(self, client):
        _hr(client)
        policy = PolicyFactory(name="Disciplinary procedure")
        services.publish_version(policy=policy, version="1.0", upload=_upload(), effective_from=MARCH)

        body = client.get(reverse("compliance.PublishVersionView", args=[policy.pk])).content.decode()

        assert "1.0" in body
        assert "closes it the day" in body

    def test_a_second_version_closes_the_first(self, client):
        _hr(client)
        policy = PolicyFactory(name="Disciplinary procedure")
        first = services.publish_version(policy=policy, version="1.0", upload=_upload(), effective_from=MARCH)

        client.post(
            reverse("compliance.PublishVersionView", args=[policy.pk]),
            {
                "version": "2.0",
                "file": _upload(),
                "effective_from": "2026-09-01",
                "summary_of_changes": "Panel of three.",
            },
        )

        first.refresh_from_db()
        assert first.effective_to == dt.date(2026, 8, 31)
        assert policy.versions.current().get().label == "2.0"

    def test_one_dated_before_the_current_version_comes_back_as_a_message(self, client):
        _hr(client)
        policy = PolicyFactory(name="Disciplinary procedure")
        services.publish_version(policy=policy, version="1.0", upload=_upload(), effective_from=dt.date(2026, 9, 1))

        response = client.post(
            reverse("compliance.PublishVersionView", args=[policy.pk]),
            {"version": "2.0", "file": _upload(), "effective_from": "2026-03-02"},
        )

        assert response.status_code == 200
        assert "has to start after that" in response.content.decode()
        assert PolicyVersion.objects.count() == 1

    def test_one_with_a_duplicate_label_comes_back_as_a_message(self, client):
        _hr(client)
        policy = PolicyFactory(name="Disciplinary procedure")
        services.publish_version(policy=policy, version="1.0", upload=_upload(), effective_from=MARCH)

        response = client.post(
            reverse("compliance.PublishVersionView", args=[policy.pk]),
            {"version": "1.0", "file": _upload(), "effective_from": "2026-09-01"},
        )

        assert response.status_code == 200
        assert "already a version 1.0" in response.content.decode()
        assert PolicyVersion.objects.count() == 1

    def test_something_that_is_not_a_pdf_is_refused(self, client):
        _hr(client)
        policy = PolicyFactory(name="Disciplinary procedure")

        response = client.post(
            reverse("compliance.PublishVersionView", args=[policy.pk]),
            {"version": "1.0", "file": _upload(data=b"<html>not a pdf"), "effective_from": "2026-03-02"},
        )

        assert response.status_code == 200
        assert not PolicyVersion.objects.exists()

    def test_the_form_defaults_to_today_rather_than_a_blank_date(self, client):
        """A version nobody can place in time is what the whole step exists to
        prevent, so the date is never empty on arrival."""
        _hr(client)
        policy = PolicyFactory(name="Disciplinary procedure")

        response = client.get(reverse("compliance.PublishVersionView", args=[policy.pk]))

        assert response.context["form"].initial["effective_from"] is not None


class TestThePages:
    def test_an_empty_library_says_so(self, client):
        _hr(client)

        assert "No policies yet" in client.get(reverse("compliance.PolicyLibraryView")).content.decode()

    def test_the_detail_page_shows_every_version_and_marks_the_live_one(self, client):
        _hr(client)
        policy = PolicyFactory(name="Disciplinary procedure")
        services.publish_version(policy=policy, version="1.0", upload=_upload(), effective_from=MARCH)
        services.publish_version(
            policy=policy,
            version="2.0",
            upload=_upload(),
            effective_from=dt.date(2026, 9, 1),
            summary_of_changes="Panel of three rather than two.",
        )

        response = client.get(reverse("compliance.PolicyDetailView", args=[policy.pk]))

        body = response.content.decode()
        assert len(response.context["versions"]) == 2
        assert "in force" in body
        assert "Panel of three rather than two." in body

    def test_a_policy_with_no_versions_says_nothing_published_yet(self, client):
        _hr(client)
        policy = PolicyFactory(name="Disciplinary procedure")

        assert (
            "nothing published yet"
            in client.get(reverse("compliance.PolicyDetailView", args=[policy.pk])).content.decode()
        )

    def test_downloading_hands_back_the_file_that_was_published(self, client):
        _hr(client)
        policy = PolicyFactory(name="Disciplinary procedure")
        version = services.publish_version(policy=policy, version="1.0", upload=_upload(), effective_from=MARCH)

        response = client.get(reverse("compliance.PolicyVersionDownloadView", args=[version.pk]))

        assert b"".join(response.streaming_content) == PDF


class TestMyPolicies:
    def _employee(self, client):
        from peopleos.apps.people.factories import EmploymentFactory

        user = UserFactory(role=roles.EMPLOYEE)
        person = PersonFactory(user=user)
        EmploymentFactory(person=person, start_date=dt.date(2026, 1, 5), end_date=None)
        client.force_login(user)
        return person

    def _in_force(self, name="Code of conduct", label="1.0", on=MARCH, **kwargs):
        policy = PolicyFactory(name=name)
        return services.publish_version(policy=policy, version=label, upload=_upload(), effective_from=on, **kwargs)

    def test_it_lists_what_is_waiting_with_the_document_one_click_away(self, client):
        """The system cannot prove anybody read anything. What it can do is put
        the thing being acknowledged in front of them at the moment they say
        they have."""
        version = self._in_force(summary_of_changes="Panel of three rather than two.")
        self._employee(client)

        response = client.get(reverse("compliance.MyPoliciesView"))

        body = response.content.decode()
        assert [v.label for v in response.context["outstanding"]] == ["1.0"]
        assert reverse("compliance.PolicyVersionDownloadView", args=[version.pk]) in body
        assert "Panel of three rather than two." in body

    def test_acknowledging_moves_it_off_the_list(self, client):
        version = self._in_force()
        person = self._employee(client)

        client.post(reverse("compliance.AcknowledgeView", args=[version.pk]))

        response = client.get(reverse("compliance.MyPoliciesView"))
        assert response.context["outstanding"] == []
        assert [a.policy_version_id for a in response.context["done"]] == [version.pk]
        assert person is not None

    def test_a_new_version_puts_it_back(self, client):
        version = self._in_force()
        self._employee(client)
        client.post(reverse("compliance.AcknowledgeView", args=[version.pk]))

        services.publish_version(
            policy=version.policy, version="2.0", upload=_upload(), effective_from=dt.date(2026, 9, 1)
        )

        response = client.get(reverse("compliance.MyPoliciesView"))
        assert [v.label for v in response.context["outstanding"]] == ["2.0"]

    def test_acknowledging_twice_comes_back_as_a_message(self, client):
        version = self._in_force()
        self._employee(client)
        client.post(reverse("compliance.AcknowledgeView", args=[version.pk]))

        response = client.post(reverse("compliance.AcknowledgeView", args=[version.pk]), follow=True)

        assert "already acknowledged" in response.content.decode()
        assert version.acknowledgements.count() == 1

    def test_nothing_waiting_says_so(self, client):
        self._employee(client)

        assert "Nothing waiting" in client.get(reverse("compliance.MyPoliciesView")).content.decode()

    def test_one_entered_on_their_behalf_says_so_on_their_own_page(self, client):
        """They should be able to see that somebody else wrote it down, and on
        what basis, without asking."""
        version = self._in_force()
        person = self._employee(client)
        services.record_on_behalf(
            person=person,
            policy_version=version,
            recorded_by=PersonFactory(),
            evidence="Signed paper copy, dated 3 March.",
        )

        body = client.get(reverse("compliance.MyPoliciesView")).content.decode()

        assert "entered on your behalf" in body
        assert "Signed paper copy, dated 3 March." in body


class TestTheAcknowledgementReport:
    def _hr_with_staff(self, client):
        from peopleos.apps.people.factories import EmploymentFactory

        user = UserFactory(role=roles.HR)
        person = PersonFactory(user=user)
        EmploymentFactory(person=person, start_date=dt.date(2026, 1, 5), end_date=None)
        client.force_login(user)
        return person

    def test_it_names_the_people_who_have_not_done_it(self, client):
        from peopleos.apps.people.factories import EmploymentFactory

        policy = PolicyFactory(name="Code of conduct")
        services.publish_version(policy=policy, version="1.0", upload=_upload(), effective_from=MARCH)
        self._hr_with_staff(client)
        laggard = PersonFactory(legal_name="Ngozi Achebe")
        EmploymentFactory(person=laggard, start_date=dt.date(2026, 1, 5), end_date=None)

        body = client.get(reverse("compliance.AcknowledgementReportView")).content.decode()

        assert "outstanding" in body
        assert "Ngozi Achebe" in body

    def test_a_complete_policy_says_everybody(self, client):
        policy = PolicyFactory(name="Code of conduct")
        version = services.publish_version(policy=policy, version="1.0", upload=_upload(), effective_from=MARCH)
        person = self._hr_with_staff(client)
        services.acknowledge(person=person, policy_version=version)

        assert "everybody" in client.get(reverse("compliance.AcknowledgementReportView")).content.decode()

    def test_recording_one_on_behalf_needs_the_evidence(self, client):
        from peopleos.apps.compliance.models import Acknowledgement

        policy = PolicyFactory(name="Code of conduct")
        version = services.publish_version(policy=policy, version="1.0", upload=_upload(), effective_from=MARCH)
        self._hr_with_staff(client)

        response = client.post(
            reverse("compliance.RecordOnBehalfView", args=[version.pk]),
            {"person": str(PersonFactory().pk), "evidence": ""},
        )

        assert response.status_code == 200
        assert not Acknowledgement.objects.exists()

    def test_nothing_in_force_says_so(self, client):
        self._hr_with_staff(client)
        PolicyFactory(name="Travel")

        assert "Nothing in force yet" in client.get(reverse("compliance.AcknowledgementReportView")).content.decode()

    def test_recording_one_that_already_exists_comes_back_as_a_message(self, client):
        """Two people working the same induction pile at once. The second is
        told rather than getting a 500."""
        from peopleos.apps.compliance.models import Acknowledgement

        policy = PolicyFactory(name="Code of conduct")
        version = services.publish_version(policy=policy, version="1.0", upload=_upload(), effective_from=MARCH)
        self._hr_with_staff(client)
        somebody = PersonFactory()
        services.acknowledge(person=somebody, policy_version=version)

        response = client.post(
            reverse("compliance.RecordOnBehalfView", args=[version.pk]),
            {"person": str(somebody.pk), "evidence": "Paper copy."},
        )

        assert response.status_code == 200
        assert "already acknowledged for them" in response.content.decode()
        assert Acknowledgement.objects.filter(person=somebody).count() == 1
