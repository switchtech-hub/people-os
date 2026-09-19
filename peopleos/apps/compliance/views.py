"""The policy library.

Reading is open to everybody who can sign in. A handbook nobody may read is not
a handbook, and the fair-hearing point the whole stage rests on starts with the
rule having been available before somebody broke it.

Publishing is HR's. There is no scope here and there should not be: a policy is
about the Group rather than about a person, so unlike every other module in this
codebase there is no ``visible_to`` and nothing narrows by who is asking.
"""

from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView, FormView, TemplateView

from peopleos.apps.compliance import services
from peopleos.apps.compliance.forms import PolicyForm, PublishVersionForm
from peopleos.apps.compliance.models import Policy, PolicyVersion


class PolicyLibraryView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Every policy in use, with what is in force today.

    A ``TemplateView``: the page is a computed pairing of policies and versions,
    and a ``ListView`` whose queryset is a list of dictionaries is a lie about
    what the page does.
    """

    template_name = "compliance/policies.html"
    permission_required = "compliance.view_policy"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["rows"] = services.library()
        context["today"] = timezone.localdate()
        return context


class PolicyDetailView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """One policy, and every version it has ever had."""

    template_name = "compliance/policy_detail.html"
    permission_required = "compliance.view_policy"

    @cached_property
    def policy(self) -> Policy:
        return get_object_or_404(Policy, pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        context["policy"] = self.policy
        context["current"] = self.policy.current_version(today)
        context["versions"] = list(self.policy.versions.order_by("-effective_from"))
        context["today"] = today
        return context


class PolicyCreateView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    template_name = "compliance/policy_form.html"
    permission_required = "compliance.add_policy"
    form_class = PolicyForm
    heading = _("Add a policy")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = self.heading
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        policy = form.save()
        messages.success(self.request, _("Added. Publish a version to put something in force."))
        return redirect("compliance.PolicyDetailView", pk=policy.pk)


class PublishVersionView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    """Put a new version in force, closing the one it replaces."""

    template_name = "compliance/policy_form.html"
    permission_required = "compliance.add_policyversion"
    form_class = PublishVersionForm
    heading = _("Publish a version")

    @cached_property
    def policy(self) -> Policy:
        return get_object_or_404(Policy, pk=self.kwargs["pk"])

    def get_initial(self) -> dict[str, Any]:
        return {"effective_from": timezone.localdate()}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = f"{self.heading}: {self.policy.name}"
        context["policy"] = self.policy
        context["current"] = self.policy.current_version()
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            services.publish_version(
                policy=self.policy,
                version=form.cleaned_data["version"],
                upload=form.cleaned_data["file"],
                effective_from=form.cleaned_data["effective_from"],
                published_by=self.request.user,
                summary_of_changes=form.cleaned_data["summary_of_changes"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("In force. The version it replaces was closed the day before."))
        return redirect("compliance.PolicyDetailView", pk=self.policy.pk)


class PolicyVersionDownloadView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    """Hand over the file itself.

    An attachment, never inline - the same rule as the document vault and for
    the same reason: nothing uploaded is rendered by a browser in our origin.

    No access log. That is for reads of somebody's personal file, and a policy
    is nobody's personal file; recording who read the handbook would create
    personal data the Group has no reason to hold.
    """

    permission_required = "compliance.view_policy"
    model = PolicyVersion

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return PolicyVersion.objects.select_related("policy")

    def render_to_response(self, context, **response_kwargs):  # type: ignore[no-untyped-def]
        version = self.object
        response = FileResponse(
            version.file.open("rb"),
            as_attachment=True,
            filename=version.original_filename or "policy",
            content_type=version.content_type,
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response
