"""Who may see what is coming up.

The page names people and says what is due about them - a probation decision, a
contract ending. That is not as sensitive as the documents themselves, which are
Step 3.4, but it is not a public noticeboard either.
"""

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory

pytestmark = pytest.mark.django_db

URL = "documents.UpcomingExpiryView"


class TestUpcomingExpiryView:
    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(URL))

        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    @pytest.mark.parametrize("role", [roles.HR, roles.EXECUTIVE_DIRECTOR])
    def test_hr_and_the_executive_director_may_see_it(self, client, role):
        client.force_login(UserFactory(role=role))

        assert client.get(reverse(URL)).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE])
    def test_nobody_else_may(self, client, role):
        """A team lead hearing about their own report's probation is an email,
        not a page listing everybody's."""
        client.force_login(UserFactory(role=role))

        assert client.get(reverse(URL)).status_code == 403

    def test_a_user_with_no_role_at_all_is_refused(self, client):
        client.force_login(UserFactory(can_access=False))

        assert client.get(reverse(URL)).status_code == 403
