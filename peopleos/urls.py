"""Root URL configuration."""

from django.contrib import admin
from django.urls import include, path

from peopleos.lib.views import HealthCheckView

urlpatterns = [
    path("health/", HealthCheckView.as_view(), name="core.HealthCheckView"),
    path("accounts/", include("peopleos.apps.accounts.urls")),
    path("people/", include("peopleos.apps.people.urls")),
    path("documents/", include("peopleos.apps.documents.urls")),
    path("leave/", include("peopleos.apps.leave.urls")),
    path("policies/", include("peopleos.apps.compliance.urls")),
    path("assets/", include("peopleos.apps.assets.urls")),
    path("tasks/", include("peopleos.apps.lifecycle.urls")),
    path("pay/", include("peopleos.apps.pay.urls")),
    path("admin/", admin.site.urls),
    path("", include("peopleos.apps.core.urls")),
]
