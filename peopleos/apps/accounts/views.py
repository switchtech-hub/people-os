"""Authentication screens.

Thin subclasses of Django's own auth views. They exist so that every route has a
name following the house ``app.ViewClassName`` convention, and so the templates
resolve from our own directory rather than the admin's.

Deliberately not customised beyond that: Django's implementations already handle
the things that are easy to get wrong - constant-time password checking, signed
one-time reset tokens, and a reset flow that never reveals whether an address is
registered.
"""

from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy
from django.views.generic import TemplateView

from peopleos.apps.accounts import forms


class LoginView(auth_views.LoginView):
    template_name = "registration/login.html"
    authentication_form = forms.LoginForm
    redirect_authenticated_user = True


class LogoutView(auth_views.LogoutView):
    pass


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "registration/password_change_form.html"
    form_class = forms.PasswordChangeForm
    success_url = reverse_lazy("accounts.PasswordChangeDoneView")


class PasswordChangeDoneView(auth_views.PasswordChangeDoneView):
    template_name = "registration/password_change_done.html"


class PasswordResetView(auth_views.PasswordResetView):
    template_name = "registration/password_reset_form.html"
    form_class = forms.PasswordResetForm
    email_template_name = "registration/password_reset_email.txt"
    subject_template_name = "registration/password_reset_subject.txt"
    success_url = reverse_lazy("accounts.PasswordResetDoneView")


class PasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "registration/password_reset_done.html"


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "registration/password_reset_confirm.html"
    form_class = forms.SetPasswordForm
    success_url = reverse_lazy("accounts.PasswordResetCompleteView")


class PasswordResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "registration/password_reset_complete.html"


class LockedOutView(TemplateView):
    """Shown by django-axes when an account and address are locked out.

    Public by necessity: the person seeing it is not signed in.
    """

    template_name = "registration/locked_out.html"
