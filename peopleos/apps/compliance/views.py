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
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView, FormView, TemplateView, View

from peopleos.apps.compliance import services
from peopleos.apps.compliance.forms import PolicyForm, PublishVersionForm, RecordOnBehalfForm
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


class MyPoliciesView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """What this person still owes, and what they have already agreed to.

    The document is one click away on this page, deliberately. The system cannot
    prove anybody read anything, and pretending otherwise would be the worst
    outcome here - but it can make sure the thing being acknowledged is in front
    of the person at the moment they acknowledge it.
    """

    template_name = "compliance/my_policies.html"
    permission_required = "compliance.add_acknowledgement"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        from peopleos.apps.compliance.models import Acknowledgement

        context = super().get_context_data(**kwargs)
        person = getattr(self.request.user, "person", None)
        context["person"] = person
        context["outstanding"] = services.outstanding_for(person) if person else []
        context["done"] = (
            list(
                Acknowledgement.objects.filter(person=person)
                .select_related("policy_version__policy", "recorded_by")
                .order_by("-acknowledged_at")
            )
            if person
            else []
        )
        return context


class AcknowledgeView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """Somebody says they have read a version. Theirs alone to say."""

    permission_required = "compliance.add_acknowledgement"

    def post(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        person = getattr(request.user, "person", None)
        if person is None:
            raise Http404("No staff record, so nothing to acknowledge.")
        version = get_object_or_404(PolicyVersion.objects.select_related("policy"), pk=kwargs["pk"])
        try:
            services.acknowledge(person=person, policy_version=version)
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, _("Recorded. It names the version you read, not just the policy."))
        return redirect("compliance.MyPoliciesView")


class AcknowledgementReportView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Who has not acknowledged what.

    By policy, with the outstanding people named. A count alone tells somebody
    there is a problem and not who to speak to.
    """

    template_name = "compliance/acknowledgements.html"
    permission_required = "compliance.view_acknowledgement"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["rows"] = services.acknowledgement_rows(visible_to=self.request.user)
        context["today"] = timezone.localdate()
        return context


class RecordOnBehalfView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    """Write down an acknowledgement made somewhere this system was not."""

    template_name = "compliance/policy_form.html"
    permission_required = "compliance.record_acknowledgement_for_others"
    form_class = RecordOnBehalfForm
    heading = _("Record an acknowledgement")

    @cached_property
    def version(self) -> PolicyVersion:
        return get_object_or_404(PolicyVersion.objects.select_related("policy"), pk=self.kwargs["pk"])

    def get_form_kwargs(self) -> dict[str, Any]:
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = f"{self.heading}: {self.version}"
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            services.record_on_behalf(
                person=form.cleaned_data["person"],
                policy_version=self.version,
                recorded_by=getattr(self.request.user, "person", None),
                evidence=form.cleaned_data["evidence"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Recorded, and marked as entered on their behalf rather than by them."))
        return redirect("compliance.AcknowledgementReportView")
