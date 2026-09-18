"""Admin access for document types.

The admin bypasses every view mixin we wrote, so the only control on it is that
it is superuser-only. That is worth a test, and so is the absence of the model
that is not registered.
"""

from django.contrib import admin as django_admin
from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory

import pytest

from peopleos.apps.accounts.factories import SuperUserFactory, UserFactory
from peopleos.apps.documents.admin import DocumentTypeAdmin
from peopleos.apps.documents.models import Document, DocumentType, ExpiryAlert

pytestmark = pytest.mark.django_db


def _request(user):
    request = RequestFactory().get("/admin/")
    request.user = user
    return request


class TestDocumentTypeAdminAccess:
    def test_a_superuser_sees_the_module(self):
        admin = DocumentTypeAdmin(DocumentType, AdminSite())

        assert admin.has_module_permission(_request(SuperUserFactory())) is True

    def test_an_ordinary_user_does_not(self):
        """Including HR, who may file documents through the proper screens and
        has no business in a form that answers to nothing."""
        admin = DocumentTypeAdmin(DocumentType, AdminSite())

        assert admin.has_module_permission(_request(UserFactory())) is False


class TestWhatIsDeliberatelyNotRegistered:
    def test_documents_themselves_are_not_in_the_admin(self):
        """Registering Document would put a route to somebody's passport behind
        a different set of rules from the one Step 3.4 was written to enforce -
        no scope check, and no access log entry when it was used.
        """
        assert Document not in django_admin.site._registry

    def test_neither_are_the_expiry_alerts(self):
        """They are a record that somebody was warned. A screen that can edit
        one is a screen that can make a warning look as though it was sent."""
        assert ExpiryAlert not in django_admin.site._registry

    def test_but_the_types_are(self):
        assert DocumentType in django_admin.site._registry


class TestTheAdminDoorItself:
    """`has_module_permission` only decides what the index lists.

    The control that actually matters is that the admin refuses anybody who is
    not staff, however many model permissions they hold - and HR holds
    `documents.view_documenttype`, which is exactly the combination that would
    be a way in if the door were the only thing between them and it.
    """

    def test_hr_holds_the_model_permission_and_still_cannot_get_in(self, client):
        from peopleos.apps.accounts import roles

        user = UserFactory(role=roles.HR)
        client.force_login(user)

        response = client.get("/admin/documents/documenttype/")

        assert user.has_perm("documents.view_documenttype") is True
        assert user.is_staff is False
        assert response.status_code == 302
        assert "/admin/login/" in response["Location"]

    def test_a_superuser_gets_the_page(self, client):
        client.force_login(SuperUserFactory())

        assert client.get("/admin/documents/documenttype/").status_code == 200
