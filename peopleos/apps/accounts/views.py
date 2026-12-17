"""Authentication screens.

Thin subclasses of Django's own auth views. They exist so that every route has a
name following the house ``app.ViewClassName`` convention, and so the templates
resolve from our own directory rather than the admin's.

Deliberately not customised beyond that: Django's implementations already handle
the things that are easy to get wrong - constant-time password checking, signed
one-time reset tokens, and a reset flow that never reveals whether an address is
registered.
"""

from typing import Any

from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.urls import reverse_lazy
from django.views.generic import ListView, TemplateView

from peopleos.apps.accounts import forms


class LoginView(auth_views.LoginView):
    """The sign-in page, which renders even for somebody already signed in.

    ``redirect_authenticated_user`` is deliberately **not** set. Django applies
    it in ``dispatch``, so it catches POST as well as GET: a signed-in person
    who types a colleague's address and a wrong password was redirected to their
    own dashboard before the form ever ran. Nothing was said, nothing was
    counted, and the lockout never engaged - found by a tester on 23 September
    2026 who believed she had made five failed attempts and had in fact made
    none.

    Rendering the page instead costs a second sign-in prompt for somebody who
    did not need one, and the page says who they are signed in as. That is the
    cheaper confusion by a distance: the other one silently discards an intent
    to sign in as somebody else, and leaves the person believing they switched.

    Signing in as a second account while a first is signed in works and ends the
    first session - ``django.contrib.auth.login`` cycles the session key.
    """

    template_name = "registration/login.html"
    authentication_form = forms.LoginForm


class LogoutView(auth_views.LogoutView):
    pass


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "registration/password_change_form.html"
    form_class = forms.PasswordChangeForm
    success_url = reverse_lazy("accounts.PasswordChangeDoneView")

    def form_valid(self, form: Any) -> Any:
        response = super().form_valid(form)
        user = form.user
        if user.must_change_password:
            user.must_change_password = False
            user.save(update_fields=["must_change_password"])
        return response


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


class AccessLogListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """Who has looked at what.

    Restricted to HR and the Executive Director. Filterable to a single record
    with ``?type=<app_label.model>&id=<uuid>``, which is what the "who has seen
    this file" link on a person record will use from Step 2.1.
    """

    template_name = "accounts/access_log.html"
    permission_required = "accounts.view_accesslog"
    paginate_by = 50
    context_object_name = "entries"

    def get_queryset(self) -> QuerySet:
        from peopleos.apps.accounts.models import AccessLog

        queryset = AccessLog.objects.select_related("user", "content_type").order_by("-created_date")

        type_label = self.request.GET.get("type")
        object_id = self.request.GET.get("id")
        if type_label and object_id:
            from django.contrib.contenttypes.models import ContentType

            app_label, _, model = type_label.partition(".")
            content_type = ContentType.objects.filter(app_label=app_label, model=model).first()
            if content_type is None:
                return queryset.none()
            try:
                queryset = queryset.filter(content_type=content_type, object_id=object_id)
            except (ValueError, ValidationError):
                return queryset.none()
        return queryset

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["filtered"] = bool(self.request.GET.get("type") and self.request.GET.get("id"))
        return context
