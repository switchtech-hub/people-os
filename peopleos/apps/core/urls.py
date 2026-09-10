from django.urls import path

from peopleos.apps.core.views import HomeView

urlpatterns = [
    path("", HomeView.as_view(), name="core.HomeView"),
]
