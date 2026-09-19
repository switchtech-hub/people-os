from django.urls import path

from peopleos.apps.compliance import views

urlpatterns = [
    path("", views.PolicyLibraryView.as_view(), name="compliance.PolicyLibraryView"),
    path("add/", views.PolicyCreateView.as_view(), name="compliance.PolicyCreateView"),
    path("mine/", views.MyPoliciesView.as_view(), name="compliance.MyPoliciesView"),
    path(
        "acknowledgements/",
        views.AcknowledgementReportView.as_view(),
        name="compliance.AcknowledgementReportView",
    ),
    path(
        "version/<uuid:pk>/acknowledge/",
        views.AcknowledgeView.as_view(),
        name="compliance.AcknowledgeView",
    ),
    path(
        "version/<uuid:pk>/record/",
        views.RecordOnBehalfView.as_view(),
        name="compliance.RecordOnBehalfView",
    ),
    path("<uuid:pk>/", views.PolicyDetailView.as_view(), name="compliance.PolicyDetailView"),
    path("<uuid:pk>/publish/", views.PublishVersionView.as_view(), name="compliance.PublishVersionView"),
    path(
        "version/<uuid:pk>/",
        views.PolicyVersionDownloadView.as_view(),
        name="compliance.PolicyVersionDownloadView",
    ),
]
