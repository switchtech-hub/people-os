from django.urls import path

from peopleos.apps.people import views

urlpatterns = [
    path("", views.PersonListView.as_view(), name="people.PersonListView"),
    path("add/", views.PersonCreateView.as_view(), name="people.PersonCreateView"),
    path("me/", views.MyRecordView.as_view(), name="people.MyRecordView"),
    path(
        "me/change/<str:section>/",
        views.RequestProfileChangeView.as_view(),
        name="people.RequestProfileChangeView",
    ),
    path(
        "change-requests/",
        views.ChangeRequestListView.as_view(),
        name="people.ChangeRequestListView",
    ),
    path(
        "change-requests/<uuid:pk>/approve/",
        views.ApproveChangeRequestView.as_view(),
        name="people.ApproveChangeRequestView",
    ),
    path(
        "change-requests/<uuid:pk>/reject/",
        views.RejectChangeRequestView.as_view(),
        name="people.RejectChangeRequestView",
    ),
    path("org-chart/", views.OrgChartView.as_view(), name="people.OrgChartView"),
    path("data-quality/", views.DataQualityView.as_view(), name="people.DataQualityView"),
    path("<uuid:pk>/", views.PersonDetailView.as_view(), name="people.PersonDetailView"),
    path("<uuid:pk>/edit/", views.PersonUpdateView.as_view(), name="people.PersonUpdateView"),
    path("<uuid:pk>/login/", views.IssueLoginView.as_view(), name="people.IssueLoginView"),
    path("<uuid:pk>/login/resend/", views.ResendInvitationView.as_view(), name="people.ResendInvitationView"),
    path("<uuid:pk>/contact/", views.EditContactDetailView.as_view(), name="people.EditContactDetailView"),
    path("<uuid:pk>/bank/", views.EditBankAccountView.as_view(), name="people.EditBankAccountView"),
    path("<uuid:pk>/statutory/", views.EditStatutoryIdentityView.as_view(), name="people.EditStatutoryIdentityView"),
    path("<uuid:pk>/next-of-kin/add/", views.AddNextOfKinView.as_view(), name="people.AddNextOfKinView"),
    path(
        "<uuid:pk>/next-of-kin/<uuid:kin_pk>/",
        views.EditNextOfKinView.as_view(),
        name="people.EditNextOfKinView",
    ),
    path(
        "<uuid:pk>/assignments/",
        views.SetAssignmentsView.as_view(),
        name="people.SetAssignmentsView",
    ),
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
