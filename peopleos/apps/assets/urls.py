from django.urls import path

from peopleos.apps.assets import views

urlpatterns = [
    path("", views.AssetListView.as_view(), name="assets.AssetListView"),
    path("add/", views.AssetCreateView.as_view(), name="assets.AssetCreateView"),
    path("person/<uuid:pk>/", views.PersonAssetsView.as_view(), name="assets.PersonAssetsView"),
    path("<uuid:pk>/", views.AssetDetailView.as_view(), name="assets.AssetDetailView"),
    path("<uuid:pk>/issue/", views.IssueAssetView.as_view(), name="assets.IssueAssetView"),
    path("<uuid:pk>/return/", views.ReturnAssetView.as_view(), name="assets.ReturnAssetView"),
    path("<uuid:pk>/write-off/", views.WriteOffAssetView.as_view(), name="assets.WriteOffAssetView"),
]
