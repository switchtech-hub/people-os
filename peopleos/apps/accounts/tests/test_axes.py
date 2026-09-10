"""How the lockout identifies the account under attack.

Getting this wrong degrades the lockout to IP-only, which would take the whole
hub offline over one person's mistyped password.
"""

from django.test import RequestFactory

from peopleos.apps.accounts.axes import get_username


class TestGetUsername:
    def test_reads_the_username_from_the_credentials(self):
        request = RequestFactory().post("/accounts/login/", {"username": "ignored@example.test"})
        assert get_username(request, {"username": "ada@example.test"}) == "ada@example.test"

    def test_falls_back_to_an_email_key(self):
        assert get_username(RequestFactory().get("/"), {"email": "ada@example.test"}) == "ada@example.test"

    def test_falls_back_to_the_posted_form_field(self):
        request = RequestFactory().post("/accounts/login/", {"username": "ada@example.test"})
        assert get_username(request, None) == "ada@example.test"

    def test_normalises_case_and_whitespace(self):
        assert get_username(RequestFactory().get("/"), {"username": "  Ada@Example.TEST "}) == "ada@example.test"

    def test_a_get_request_with_no_credentials_yields_nothing(self):
        assert get_username(RequestFactory().get("/"), None) == ""

    def test_a_missing_request_does_not_raise(self):
        assert get_username(None, {"username": "ada@example.test"}) == "ada@example.test"
