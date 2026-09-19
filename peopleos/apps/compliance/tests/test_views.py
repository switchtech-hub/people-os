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
