"""Smoke tests over the root URL configuration."""

import pytest


@pytest.mark.django_db
def test_health_endpoint_is_reachable_without_authentication(client):
    response = client.get("/health/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": True}


def test_wsgi_application_loads():
    from peopleos.wsgi import application

    assert application is not None
