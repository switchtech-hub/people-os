from django.urls import reverse

import pytest

from peopleos.apps.accounts.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_home_renders_the_application_shell(client):
    user = UserFactory(full_name="Ada Example")
    client.force_login(user)
    response = client.get(reverse("core.HomeView"))

    assert response.status_code == 200
    content = response.content.decode()
    assert "Greenswitch" in content
    assert "Ada Example" in content  # top bar shows who is signed in
    assert "Sign out" in content


def test_home_query_count_does_not_grow_with_the_number_of_users(client, django_assert_num_queries):
    """A fixed number would pass an N+1 that happens to equal it. Compare two sizes."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    user = UserFactory()
    client.force_login(user)
    with CaptureQueriesContext(connection) as small:
        client.get(reverse("core.HomeView"))

    UserFactory.create_batch(20)
    with CaptureQueriesContext(connection) as large:
        client.get(reverse("core.HomeView"))

    assert len(large) == len(small)
