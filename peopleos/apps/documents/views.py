"""What is coming up.

One page, three kinds of deadline, in date order. It reads from the same sources
the alert engine runs from, so the page and the emails cannot disagree about
what is due - a dashboard maintained separately from the thing that sends the
warnings is a dashboard that is eventually wrong.

This is a report, not the vault. Documents themselves become reachable in Step
3.4, through a view that checks who is asking and writes an access log entry.
"""

from typing import Any

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.views.generic import TemplateView

from peopleos.apps.documents import alerts


class UpcomingExpiryView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    template_name = "documents/upcoming.html"
    permission_required = "documents.view_document"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["deadlines"] = alerts.upcoming()
        context["horizon_days"] = alerts.HORIZON_DAYS
        return context
