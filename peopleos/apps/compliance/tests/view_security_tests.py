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
