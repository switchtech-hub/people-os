"""One answer to "which address", proved on the shapes that actually arrive."""

from django.test import RequestFactory

from peopleos.lib.net import client_ip


class TestClientIp:
    def test_it_reads_remote_addr_when_nothing_is_in_front(self):
        request = RequestFactory().get("/", REMOTE_ADDR="41.58.0.9")

        assert client_ip(request) == "41.58.0.9"

    def test_it_prefers_the_forwarded_address_behind_a_proxy(self):
        """REMOTE_ADDR behind Railway is the edge, not the person."""
        request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="41.58.0.9, 100.64.0.11", REMOTE_ADDR="100.64.0.11")

        assert client_ip(request) == "41.58.0.9"

    def test_it_trims_the_space_after_the_comma(self):
        request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="  41.58.0.9  ,10.0.0.1")

        assert client_ip(request) == "41.58.0.9"

    def test_an_empty_forwarded_header_falls_through(self):
        request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="", REMOTE_ADDR="41.58.0.9")

        assert client_ip(request) == "41.58.0.9"

    def test_a_forwarded_header_of_only_a_comma_yields_nothing(self):
        request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR=" , ")
        request.META.pop("REMOTE_ADDR", None)

        assert client_ip(request) is None

    def test_no_address_at_all_yields_nothing(self):
        request = RequestFactory().get("/")
        request.META.pop("REMOTE_ADDR", None)

        assert client_ip(request) is None

    def test_something_that_is_not_a_request_yields_nothing(self):
        """axes calls this where the request may be missing.

        Raising here would mean an exception on the sign-in path, which fails
        open: a lockout that errors is a lockout that lets everybody in.
        """
        assert client_ip(None) is None
        assert client_ip(object()) is None
