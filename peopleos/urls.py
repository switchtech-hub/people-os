"""Root URL configuration."""

from django.contrib import admin
from django.urls import path

from peopleos.lib.views import HealthCheckView

urlpatterns = [
    path("health/", HealthCheckView.as_view(), name="core.HealthCheckView"),
    path("admin/", admin.site.urls),
]
