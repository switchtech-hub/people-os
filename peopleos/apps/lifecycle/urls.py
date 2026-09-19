from django.urls import path

from peopleos.apps.lifecycle import views

urlpatterns = [
    path("", views.MyTasksView.as_view(), name="lifecycle.MyTasksView"),
    path("checklists/", views.ChecklistListView.as_view(), name="lifecycle.ChecklistListView"),
    path("onboarding/", views.OnboardingView.as_view(), name="lifecycle.OnboardingView"),
    path(
        "onboarding/<uuid:pk>/start/",
        views.StartOnboardingView.as_view(),
        name="lifecycle.StartOnboardingView",
    ),
    path("checklists/<uuid:pk>/", views.ChecklistDetailView.as_view(), name="lifecycle.ChecklistDetailView"),
    path("offboarding/", views.OffboardingView.as_view(), name="lifecycle.OffboardingView"),
    path(
        "offboarding/<uuid:pk>/start/",
        views.StartOffboardingView.as_view(),
        name="lifecycle.StartOffboardingView",
    ),
    path(
        "items/<uuid:pk>/revoke-access/",
        views.RevokeAccessView.as_view(),
        name="lifecycle.RevokeAccessView",
    ),
    path(
        "items/<uuid:pk>/exit-interview/",
        views.ExitInterviewView.as_view(),
        name="lifecycle.ExitInterviewView",
    ),
    path("probation/", views.ProbationListView.as_view(), name="lifecycle.ProbationListView"),
    path(
        "probation/start/<uuid:pk>/",
        views.StartProbationView.as_view(),
        name="lifecycle.StartProbationView",
    ),
    path(
        "probation/<uuid:pk>/",
        views.ProbationDetailView.as_view(),
        name="lifecycle.ProbationDetailView",
    ),
    path(
        "probation/<uuid:pk>/standards/add/",
        views.AddStandardView.as_view(),
        name="lifecycle.AddStandardView",
    ),
    path(
        "probation/<uuid:pk>/decide/",
        views.RecordDecisionView.as_view(),
        name="lifecycle.RecordDecisionView",
    ),
    path(
        "probation/<uuid:pk>/decision/<uuid:decision_pk>/letter/",
        views.AttachLetterView.as_view(),
        name="lifecycle.AttachLetterView",
    ),
    path("items/<uuid:pk>/done/", views.CompleteItemView.as_view(), name="lifecycle.CompleteItemView"),
    path("items/<uuid:pk>/skip/", views.SkipItemView.as_view(), name="lifecycle.SkipItemView"),
]
