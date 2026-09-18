from django.urls import path

from peopleos.apps.documents import views

urlpatterns = [
    path("upcoming/", views.UpcomingExpiryView.as_view(), name="documents.UpcomingExpiryView"),
]
