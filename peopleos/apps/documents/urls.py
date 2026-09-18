from django.urls import path

from peopleos.apps.documents import views

urlpatterns = [
    path("upcoming/", views.UpcomingExpiryView.as_view(), name="documents.UpcomingExpiryView"),
    path("<uuid:pk>/", views.PersonDocumentListView.as_view(), name="documents.PersonDocumentListView"),
    path("<uuid:pk>/add/", views.DocumentUploadView.as_view(), name="documents.DocumentUploadView"),
    path(
        "<uuid:pk>/replace/<uuid:document_pk>/",
        views.SupersededDocumentRedirect.as_view(),
        name="documents.SupersededDocumentRedirect",
    ),
    path("file/<uuid:pk>/", views.DocumentDownloadView.as_view(), name="documents.DocumentDownloadView"),
]
