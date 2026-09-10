"""Shell views.

``Entity`` and the rest of the reference data arrive in Step 1.2. For now this
app owns the page people land on after signing in.
"""

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.views.generic import TemplateView


class HomeView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """The page a signed-in user lands on.

    Requires ``accounts.access_application`` rather than nothing at all. Every
    role holds that permission, so it is not a barrier in normal use - but it
    gives us a single switch to suspend someone's access without deleting the
    account their audit trail is anchored to.
    """

    template_name = "core/home.html"
    permission_required = "accounts.access_application"
