from django.urls import path

from peopleos.apps.people import views

urlpatterns = [
    path("", views.PersonListView.as_view(), name="people.PersonListView"),
    path("add/", views.PersonCreateView.as_view(), name="people.PersonCreateView"),
    path("<uuid:pk>/", views.PersonDetailView.as_view(), name="people.PersonDetailView"),
    path("<uuid:pk>/edit/", views.PersonUpdateView.as_view(), name="people.PersonUpdateView"),
]
