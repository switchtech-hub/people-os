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
    path("items/<uuid:pk>/done/", views.CompleteItemView.as_view(), name="lifecycle.CompleteItemView"),
    path("items/<uuid:pk>/skip/", views.SkipItemView.as_view(), name="lifecycle.SkipItemView"),
]
