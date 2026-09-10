from django.urls import path

from peopleos.apps.accounts import views

urlpatterns = [
    path("access-log/", views.AccessLogListView.as_view(), name="accounts.AccessLogListView"),
    path("login/", views.LoginView.as_view(), name="accounts.LoginView"),
    path("logout/", views.LogoutView.as_view(), name="accounts.LogoutView"),
    path("locked-out/", views.LockedOutView.as_view(), name="accounts.LockedOutView"),
    path(
        "password/change/",
        views.PasswordChangeView.as_view(),
        name="accounts.PasswordChangeView",
    ),
    path(
        "password/change/done/",
        views.PasswordChangeDoneView.as_view(),
        name="accounts.PasswordChangeDoneView",
    ),
    path("password/reset/", views.PasswordResetView.as_view(), name="accounts.PasswordResetView"),
    path(
        "password/reset/sent/",
        views.PasswordResetDoneView.as_view(),
        name="accounts.PasswordResetDoneView",
    ),
    path(
        "password/reset/<uidb64>/<token>/",
        views.PasswordResetConfirmView.as_view(),
        name="accounts.PasswordResetConfirmView",
    ),
    path(
        "password/reset/complete/",
        views.PasswordResetCompleteView.as_view(),
        name="accounts.PasswordResetCompleteView",
    ),
]
