from django.urls import path

from peopleos.apps.people import views

urlpatterns = [
    path("", views.PersonListView.as_view(), name="people.PersonListView"),
    path("add/", views.PersonCreateView.as_view(), name="people.PersonCreateView"),
    path("<uuid:pk>/", views.PersonDetailView.as_view(), name="people.PersonDetailView"),
    path("<uuid:pk>/edit/", views.PersonUpdateView.as_view(), name="people.PersonUpdateView"),
    path(
        "<uuid:pk>/employment/start/",
        views.StartEmploymentView.as_view(),
        name="people.StartEmploymentView",
    ),
    path(
        "<uuid:pk>/employment/<uuid:employment_pk>/end/",
        views.EndEmploymentView.as_view(),
        name="people.EndEmploymentView",
    ),
    path(
        "<uuid:pk>/employment/<uuid:employment_pk>/salary/",
        views.ChangeSalaryView.as_view(),
        name="people.ChangeSalaryView",
    ),
]
