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
from django.db.models import QuerySet
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView, FormView, TemplateView, UpdateView, View

from peopleos.apps.compliance import breaches, register, retention, services, subject_access
from peopleos.apps.compliance.forms import (
    AttachReceiptForm,
    BreachForm,
    BreachNoteForm,
    CloseBreachForm,
    NotifyRegulatorForm,
    NotNotifyingForm,
    PolicyForm,
    PublishVersionForm,
    RecordFilingForm,
    RecordOnBehalfForm,
    RetentionRuleForm,
    SubjectAccessRequestForm,
)
from peopleos.apps.compliance.models import (
    Breach,
    ObligationInstance,
    Policy,
    PolicyVersion,
    RetentionRule,
    SubjectAccessRequest,
)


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


class StatutoryRegisterView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """What the Group owes each regulator, per entity.

    Overdue leads and never ages off. One nobody filed in March is still unfiled
    in September, and a page that stops showing it has hidden the problem rather
    than solved it.
    """

    template_name = "compliance/register.html"
    permission_required = "compliance.view_obligationinstance"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(register.register_rows(visible_to=self.request.user))
        return context


class FilingScopedMixin:
    """Resolve a filing through the entity that owes it."""

    @cached_property
    def filing(self) -> ObligationInstance:
        return get_object_or_404(
            ObligationInstance.objects.visible_to(self.request.user).select_related(  # type: ignore[attr-defined]
                "obligation", "entity"
            ),
            pk=self.kwargs["pk"],  # type: ignore[attr-defined]
        )


class RecordFilingView(LoginRequiredMixin, PermissionRequiredMixin, FilingScopedMixin, FormView):
    template_name = "compliance/policy_form.html"
    permission_required = "compliance.change_obligationinstance"
    form_class = RecordFilingForm
    heading = _("Record a filing")

    def get_initial(self) -> dict[str, Any]:
        return {"filed_on": timezone.localdate()}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = f"{self.heading}: {self.filing}"
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            register.record_filing(
                instance=self.filing,
                filed_on=form.cleaned_data["filed_on"],
                reference=form.cleaned_data["reference"],
                receipt=form.cleaned_data.get("receipt"),
                note=form.cleaned_data["note"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Recorded."))
        return redirect("compliance.StatutoryRegisterView")


class AttachReceiptView(LoginRequiredMixin, PermissionRequiredMixin, FilingScopedMixin, FormView):
    """File the receipt against a filing already recorded."""

    template_name = "compliance/policy_form.html"
    permission_required = "compliance.change_obligationinstance"
    form_class = AttachReceiptForm
    heading = _("File the receipt")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = f"{self.heading}: {self.filing}"
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            register.attach_receipt(instance=self.filing, receipt=form.cleaned_data["receipt"])
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Filed. The record now has the evidence behind it."))
        return redirect("compliance.StatutoryRegisterView")


class ReceiptDownloadView(LoginRequiredMixin, PermissionRequiredMixin, FilingScopedMixin, View):
    """Hand over the receipt. An attachment, like everything else uploaded."""

    permission_required = "compliance.view_obligationinstance"

    def get(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        if not self.filing.is_evidenced:
            raise Http404("No receipt filed against that.")
        response = FileResponse(
            self.filing.receipt.open("rb"),
            as_attachment=True,
            filename=self.filing.receipt_filename or "receipt",
            content_type=self.filing.receipt_content_type,
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class RetentionScheduleView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """What the Group holds, why, and for how long.

    **This page erases nothing and neither does anything behind it.** It is a
    projection: being able to ask what a retention period would destroy, on a
    date years away, before anything acts on it. Step 6.5 acts, and only after
    ADR-0013 is answered.

    The unanswered rows lead, because the page is a list of questions until it
    stops being one.
    """

    template_name = "compliance/retention.html"
    permission_required = "compliance.view_retentionrule"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(retention.projection())
        return context


class RetentionRuleUpdateView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """Write down an answer somebody qualified has given."""

    template_name = "compliance/policy_form.html"
    permission_required = "compliance.change_retentionrule"
    form_class = RetentionRuleForm
    context_object_name = "rule"

    def get_queryset(self) -> QuerySet:
        return RetentionRule.objects.all()

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = f"{_('Retention')}: {self.object}"
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        form.save()
        messages.success(self.request, _("Recorded. Nothing has been erased and nothing will be until 6.5."))
        return redirect("compliance.RetentionScheduleView")


class SubjectAccessListView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Requests for a copy of somebody's record, against the thirty-day clock.

    Overdue leads and does not age off. One nobody answered in March is still
    unanswered in September.
    """

    template_name = "compliance/subject_access.html"
    permission_required = "compliance.view_subjectaccessrequest"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        requests = SubjectAccessRequest.objects.visible_to(self.request.user).select_related("person")
        context["overdue"] = [
            {"request": request, "days": request.days_late(today)}
            for request in requests.overdue(today).order_by("due_on")
        ]
        context["outstanding"] = list(requests.outstanding().filter(due_on__gte=today).order_by("due_on"))
        context["answered"] = list(requests.filter(answered_on__isnull=False).order_by("-answered_on")[:20])
        context["today"] = today
        return context


class RecordSubjectAccessRequestView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    template_name = "compliance/policy_form.html"
    permission_required = "compliance.add_subjectaccessrequest"
    form_class = SubjectAccessRequestForm
    heading = _("Record a request")

    def get_form_kwargs(self) -> dict[str, Any]:
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_initial(self) -> dict[str, Any]:
        return {"requested_on": timezone.localdate()}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = self.heading
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            subject_access.record_request(
                person=form.cleaned_data["person"],
                requested_on=form.cleaned_data["requested_on"],
                how_it_arrived=form.cleaned_data["how_it_arrived"],
                note=form.cleaned_data["note"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Recorded. Thirty days from the day they asked."))
        return redirect("compliance.SubjectAccessListView")


class SubjectAccessRequestScopedMixin:
    @cached_property
    def access_request(self) -> SubjectAccessRequest:
        return get_object_or_404(
            SubjectAccessRequest.objects.visible_to(self.request.user).select_related(  # type: ignore[attr-defined]
                "person"
            ),
            pk=self.kwargs["pk"],  # type: ignore[attr-defined]
        )


class SubjectAccessExportView(
    LoginRequiredMixin, PermissionRequiredMixin, SubjectAccessRequestScopedMixin, TemplateView
):
    """Everything held about one person, on screen before it is handed over.

    Read before sending. The export refuses to build at all if it meets a model
    it has no instruction for, so what is on this page is either everything or
    an error - never a partial list presented as complete.
    """

    template_name = "compliance/subject_access_export.html"
    permission_required = "compliance.view_subjectaccessrequest"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["access_request"] = self.access_request
        context["export"] = subject_access.export_for(self.access_request.person)
        return context


class SubjectAccessDownloadView(LoginRequiredMixin, PermissionRequiredMixin, SubjectAccessRequestScopedMixin, View):
    """The export as JSON. The thing actually handed over."""

    permission_required = "compliance.view_subjectaccessrequest"

    def get(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        import json

        payload = subject_access.export_for(self.access_request.person)
        response = HttpResponse(
            json.dumps(payload, indent=2, ensure_ascii=False),
            content_type="application/json",
        )
        response["Content-Disposition"] = 'attachment; filename="subject-access-export.json"'
        response["X-Content-Type-Options"] = "nosniff"
        return response


class MarkSubjectAccessAnsweredView(LoginRequiredMixin, PermissionRequiredMixin, SubjectAccessRequestScopedMixin, View):
    permission_required = "compliance.change_subjectaccessrequest"

    def post(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        try:
            subject_access.mark_answered(request=self.access_request)
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, _("Recorded as answered."))
        return redirect("compliance.SubjectAccessListView")


class BreachRegisterView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """The breach register.

    What is still owed to the regulator leads, and the seventy-two hours are
    shown as a deadline rather than as a countdown. "Eighteen hours left" is
    ambiguous about when it was worked out; "by 14:20 on Tuesday" is not.
    """

    template_name = "compliance/breaches.html"
    permission_required = "compliance.view_breach"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(breaches.register())
        return context


class BreachDetailView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    template_name = "compliance/breach_detail.html"
    permission_required = "compliance.view_breach"

    @cached_property
    def breach(self) -> Breach:
        return get_object_or_404(Breach.objects.prefetch_related("notes__noted_by"), pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["breach"] = self.breach
        context["notes"] = list(self.breach.notes.all())
        context["is_late"] = self.breach.notification_is_late(timezone.now())
        return context


class RecordBreachView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    template_name = "compliance/policy_form.html"
    permission_required = "compliance.add_breach"
    form_class = BreachForm
    heading = _("Record a breach")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = self.heading
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            breach = breaches.record(
                reference=form.cleaned_data["reference"],
                discovered_at=form.cleaned_data["discovered_at"],
                what_happened=form.cleaned_data["what_happened"],
                categories=form.cleaned_data["categories"],
                occurred_on=form.cleaned_data["occurred_on"],
                people_affected=form.cleaned_data["people_affected"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Recorded. The regulator has to be told by the date shown."))
        return redirect("compliance.BreachDetailView", pk=breach.pk)


class BreachActionMixin:
    """Every action on one breach resolves it the same way."""

    @cached_property
    def breach(self) -> Breach:
        return get_object_or_404(Breach, pk=self.kwargs["pk"])  # type: ignore[attr-defined]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)  # type: ignore[misc]
        context["heading"] = f"{self.heading}: {self.breach.reference}"  # type: ignore[attr-defined]
        return context


class AddBreachNoteView(LoginRequiredMixin, PermissionRequiredMixin, BreachActionMixin, FormView):
    template_name = "compliance/policy_form.html"
    permission_required = "compliance.add_breachnote"
    form_class = BreachNoteForm
    heading = _("Add to the trail")

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        breaches.add_note(
            breach=self.breach,
            note=form.cleaned_data["note"],
            by=getattr(self.request.user, "person", None),
        )
        messages.success(self.request, _("Added. The description of the breach itself is unchanged."))
        return redirect("compliance.BreachDetailView", pk=self.breach.pk)


class NotifyRegulatorView(LoginRequiredMixin, PermissionRequiredMixin, BreachActionMixin, FormView):
    template_name = "compliance/policy_form.html"
    permission_required = "compliance.change_breach"
    form_class = NotifyRegulatorForm
    heading = _("Record telling the regulator")

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            breaches.notified_regulator(
                breach=self.breach,
                at=form.cleaned_data["notified_at"],
                reference=form.cleaned_data["reference"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Recorded."))
        return redirect("compliance.BreachDetailView", pk=self.breach.pk)


class NotNotifyingView(LoginRequiredMixin, PermissionRequiredMixin, BreachActionMixin, FormView):
    template_name = "compliance/policy_form.html"
    permission_required = "compliance.change_breach"
    form_class = NotNotifyingForm
    heading = _("Record not telling the regulator")

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            breaches.decided_not_to_notify(breach=self.breach, reason=form.cleaned_data["reason"])
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Recorded, with the reasoning."))
        return redirect("compliance.BreachDetailView", pk=self.breach.pk)


class CloseBreachView(LoginRequiredMixin, PermissionRequiredMixin, BreachActionMixin, FormView):
    template_name = "compliance/policy_form.html"
    permission_required = "compliance.change_breach"
    form_class = CloseBreachForm
    heading = _("Close a breach")

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            breaches.close(
                breach=self.breach,
                action_taken=form.cleaned_data["action_taken"],
                by=getattr(self.request.user, "person", None),
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Closed."))
        return redirect("compliance.BreachDetailView", pk=self.breach.pk)
