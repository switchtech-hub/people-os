from django.urls import path

from peopleos.apps.compliance import views

urlpatterns = [
    path("", views.PolicyLibraryView.as_view(), name="compliance.PolicyLibraryView"),
    path("add/", views.PolicyCreateView.as_view(), name="compliance.PolicyCreateView"),
    path("mine/", views.MyPoliciesView.as_view(), name="compliance.MyPoliciesView"),
    path("breaches/", views.BreachRegisterView.as_view(), name="compliance.BreachRegisterView"),
    path("breaches/add/", views.RecordBreachView.as_view(), name="compliance.RecordBreachView"),
    path("breaches/<uuid:pk>/", views.BreachDetailView.as_view(), name="compliance.BreachDetailView"),
    path("breaches/<uuid:pk>/note/", views.AddBreachNoteView.as_view(), name="compliance.AddBreachNoteView"),
    path(
        "breaches/<uuid:pk>/notified/",
        views.NotifyRegulatorView.as_view(),
        name="compliance.NotifyRegulatorView",
    ),
    path(
        "breaches/<uuid:pk>/not-notifying/",
        views.NotNotifyingView.as_view(),
        name="compliance.NotNotifyingView",
    ),
    path("breaches/<uuid:pk>/close/", views.CloseBreachView.as_view(), name="compliance.CloseBreachView"),
    path("requests/", views.SubjectAccessListView.as_view(), name="compliance.SubjectAccessListView"),
    path(
        "requests/add/",
        views.RecordSubjectAccessRequestView.as_view(),
        name="compliance.RecordSubjectAccessRequestView",
    ),
    path(
        "requests/<uuid:pk>/",
        views.SubjectAccessExportView.as_view(),
        name="compliance.SubjectAccessExportView",
    ),
    path(
        "requests/<uuid:pk>/download/",
        views.SubjectAccessDownloadView.as_view(),
        name="compliance.SubjectAccessDownloadView",
    ),
    path(
        "requests/<uuid:pk>/answered/",
        views.MarkSubjectAccessAnsweredView.as_view(),
        name="compliance.MarkSubjectAccessAnsweredView",
    ),
    path("retention/", views.RetentionScheduleView.as_view(), name="compliance.RetentionScheduleView"),
    path(
        "retention/<uuid:pk>/",
        views.RetentionRuleUpdateView.as_view(),
        name="compliance.RetentionRuleUpdateView",
    ),
    path("register/", views.StatutoryRegisterView.as_view(), name="compliance.StatutoryRegisterView"),
    path("register/<uuid:pk>/file/", views.RecordFilingView.as_view(), name="compliance.RecordFilingView"),
    path("register/<uuid:pk>/receipt/", views.AttachReceiptView.as_view(), name="compliance.AttachReceiptView"),
    path(
        "register/<uuid:pk>/receipt/download/",
        views.ReceiptDownloadView.as_view(),
        name="compliance.ReceiptDownloadView",
    ),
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
