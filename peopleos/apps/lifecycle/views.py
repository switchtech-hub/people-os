"""Checklists: what is outstanding, and who owes it.

Two audiences. Somebody with steps of their own needs to see theirs and nothing
else; HR needs to see every checklist in flight and which ones have stalled.

A checklist nobody finishes is worse than no checklist, so both pages lead with
what is late rather than with what is done.
"""

import datetime as dt
from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import QuerySet
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView, FormView, ListView, TemplateView, View

from peopleos.apps.lifecycle import probation as probation_rules
from peopleos.apps.lifecycle import services
from peopleos.apps.lifecycle.choices import LifecycleEvent
from peopleos.apps.lifecycle.forms import (
    AddStandardForm,
    DecisionForm,
    ExitInterviewForm,
    LetterForm,
    StartProbationForm,
)
from peopleos.apps.lifecycle.models import Checklist, ChecklistItem, Probation, ProbationDecision


class MyTasksView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """The steps that landed on you.

    HR also sees the orphans - steps that resolved to nobody because the role
    was vacant. An item visible to no one is the failure mode a role-shaped
    assignment has, and somebody has to hold it.
    """

    template_name = "lifecycle/my_tasks.html"
    permission_required = "lifecycle.view_checklistitem"
    context_object_name = "items"

    def get_queryset(self) -> QuerySet:
        return (
            ChecklistItem.objects.outstanding()
            .for_user(self.request.user)
            .select_related("checklist", "checklist__person", "document_type")
            .order_by("due_on", "position")
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["items"] = services.annotate_waiting_for(context["items"])
        context["today"] = timezone.localdate()
        return context


class ChecklistListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """Everything in flight, for whoever is responsible for it finishing."""

    template_name = "lifecycle/checklists.html"
    permission_required = "lifecycle.change_checklist"
    context_object_name = "checklists"

    def get_queryset(self) -> QuerySet:
        return (
            Checklist.objects.open()
            .visible_to(self.request.user)
            .select_related("person", "template")
            .prefetch_related("items")
            .order_by("event_date")
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        context["progress"] = {c.pk: services.progress(c, on=today) for c in context["checklists"]}
        context["today"] = today
        return context


class ChecklistDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    """One checklist, and what is stopping it finishing."""

    template_name = "lifecycle/checklist_detail.html"
    permission_required = "lifecycle.view_checklist"
    context_object_name = "checklist"

    def get_queryset(self) -> QuerySet:
        return (
            Checklist.objects.visible_to(self.request.user)
            .select_related("person", "template")
            .prefetch_related("items__assigned_to", "items__document_type")
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        context["progress"] = services.progress(self.object, on=today)
        context["items"] = services.annotate_waiting_for(self.object.items.all())
        context["today"] = today
        return context


class OnboardingView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Every joiner, and the step each one is stuck on.

    A ``TemplateView`` and not a ``ListView``: what this page shows is two
    computed lists, and a ``ListView`` whose queryset is a list is a lie about
    what the page does.

    The second list is the point. A joiner with a stalled checklist is already
    visible on the checklists page; a joiner nobody ever started a checklist for
    is visible nowhere, and is the one whose contract is still unsigned in
    March. Both belong on one page or neither is any use.
    """

    template_name = "lifecycle/onboarding.html"
    permission_required = "lifecycle.change_checklist"

    #: How far back a joiner still counts as joining. Long enough to catch one
    #: recorded late, short enough that the page is not a list of everybody.
    RECENT_DAYS = 120

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        checklists = (
            Checklist.objects.open()
            .for_event(LifecycleEvent.JOINING)
            .visible_to(self.request.user)
            .select_related("person", "template")
            .prefetch_related("items__assigned_to")
            .order_by("event_date")
        )
        context["rows"] = [
            {
                "checklist": checklist,
                "progress": services.progress(checklist, on=today),
                "stuck_on": services.next_step(checklist),
            }
            for checklist in checklists
        ]
        context["unstarted"] = services.joiners_without_a_checklist(
            since=today - dt.timedelta(days=self.RECENT_DAYS),
            visible_to=self.request.user,
        )
        context["today"] = today
        # An empty page means one of two very different things: nobody is
        # joining, or nobody has written down what joining involves. Saying
        # which is the difference between a quiet page and a broken one.
        context["has_template"] = services.joining_templates().exists()
        return context


class StartOnboardingView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """Put a joiner on a checklist after the fact.

    The offer at the point of hire is the usual route; this is for the joiner
    who was recorded before there was a template, or whose offer was declined
    and then needed after all.
    """

    permission_required = "lifecycle.add_checklist"

    def post(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        from peopleos.apps.people.models import Employment, Person

        employment = get_object_or_404(
            Employment.objects.select_related("person"),
            pk=kwargs["pk"],
            person__in=Person.objects.visible_to(request.user),
        )
        template = services.default_joining_template()
        if template is None:
            messages.error(request, _("There is no joining template to start. Add one first."))
            return redirect("lifecycle.OnboardingView")
        try:
            checklist = services.start_onboarding(employment=employment, template=template)
        except ValidationError as error:
            messages.error(request, error.messages[0])
            return redirect("lifecycle.OnboardingView")
        messages.success(request, _("Joining checklist started."))
        return redirect("lifecycle.ChecklistDetailView", pk=checklist.pk)


class ItemActionMixin:
    """Resolve a step through who owns it, never through the model."""

    def get_item(self) -> ChecklistItem:
        item = get_object_or_404(
            ChecklistItem.objects.select_related("checklist", "checklist__person", "document_type"),
            pk=self.kwargs["pk"],  # type: ignore[attr-defined]
        )
        user = self.request.user  # type: ignore[attr-defined]
        person = getattr(user, "person", None)
        from peopleos.apps.accounts.roles import HR

        if getattr(user, "role", None) == HR:
            return item
        if person is None or item.assigned_to_id != person.pk:
            raise Http404("Not yours to do.")
        return item


class CompleteItemView(LoginRequiredMixin, PermissionRequiredMixin, ItemActionMixin, View):
    permission_required = "lifecycle.change_checklistitem"

    def post(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        item = self.get_item()
        try:
            services.complete_item(item=item, by=getattr(request.user, "person", None))
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, _("Done."))
        return redirect(request.POST.get("next") or "lifecycle.MyTasksView")


class SkipItemView(LoginRequiredMixin, PermissionRequiredMixin, ItemActionMixin, View):
    """Recording that a step was not needed. The reason is not optional."""

    permission_required = "lifecycle.change_checklistitem"

    def post(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        item = self.get_item()
        try:
            services.skip_item(
                item=item, by=getattr(request.user, "person", None), reason=request.POST.get("reason", "")
            )
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, _("Recorded as not needed."))
        return redirect(request.POST.get("next") or "lifecycle.MyTasksView")


class ProbationScopedMixin:
    """Resolve a probation through who may see it, never through the model.

    404 and not 403 for one out of scope: a 403 would confirm that person is on
    probation, which is the fact being protected.
    """

    def get_probation(self) -> Probation:
        return get_object_or_404(
            Probation.objects.visible_to(self.request.user).select_related(  # type: ignore[attr-defined]
                "employment__person", "employment__employer"
            ),
            pk=self.kwargs["pk"],  # type: ignore[attr-defined]
        )


class ProbationListView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Probations, worst first.

    Three lists in one page, in the order somebody should act on them. Overdue
    leads because a probation that reached its end with nothing recorded is a
    failure rather than a pending item, and it does not age off: one nobody
    decided in March is still undecided in September.

    Decided-but-never-issued is its own list rather than a column. By every
    other measure those look finished - the probation is closed - and a
    confirmation nobody was told about is not a confirmation.
    """

    template_name = "lifecycle/probations.html"
    permission_required = "lifecycle.view_probation"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        visible = (
            Probation.objects.visible_to(self.request.user)
            .undecided()
            .select_related("employment__person", "employment__employer")
        )
        context["overdue"] = [
            {"probation": p, "days": probation_rules.days_overdue(p, today)} for p in visible.filter(ends_on__lt=today)
        ]
        context["running"] = list(visible.filter(ends_on__gte=today))
        context["unissued"] = list(probation_rules.awaiting_a_letter(visible_to=self.request.user))
        context["today"] = today
        return context


class ProbationDetailView(LoginRequiredMixin, PermissionRequiredMixin, ProbationScopedMixin, TemplateView):
    """One probation: what they were told, when, and what was decided."""

    template_name = "lifecycle/probation_detail.html"
    permission_required = "lifecycle.view_probation"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        probation = self.get_probation()
        today = timezone.localdate()
        context["probation"] = probation
        standards = list(probation.standards.all())
        # One baseline for the page rather than a lookup per row.
        baseline = min((s.recorded_on for s in standards), default=probation.started_on)
        context["standards"] = [{"standard": s, "added_late": s.was_added_after(baseline)} for s in standards]
        context["decisions"] = list(probation.decisions.select_related("decided_by", "letter"))
        context["is_overdue"] = probation_rules.is_overdue(probation, today)
        context["days_overdue"] = probation_rules.days_overdue(probation, today)
        context["may_be_extended"] = probation_rules.may_be_extended(probation)
        context["final"] = probation_rules.final_decision(probation)
        context["today"] = today
        return context


class StartProbationView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    """Put somebody on probation, with the standards, in one action."""

    template_name = "lifecycle/probation_form.html"
    permission_required = "lifecycle.add_probation"
    form_class = StartProbationForm
    heading = _("Start a probation")

    @cached_property
    def employment(self):
        """Resolved lazily, so ``PermissionRequiredMixin`` has already run.

        Order matters here. Looking the row up in ``dispatch`` would hand a team
        lead a 404 for somebody out of their scope when the honest answer is
        403: they may not start a probation for anybody, whoever it is. Kind of
        access first, then which row.
        """
        from peopleos.apps.people.models import Employment, Person

        return get_object_or_404(
            Employment.objects.select_related("person"),
            pk=self.kwargs["pk"],
            person__in=Person.objects.visible_to(self.request.user),
        )

    def get_initial(self) -> dict[str, Any]:
        return {"ends_on": self.employment.probation_end_date}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = self.heading
        context["person"] = self.employment.person
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            probation = probation_rules.start_probation(
                employment=self.employment,
                ends_on=form.cleaned_data["ends_on"],
                standards=form.cleaned_data["standards"],
                contract_allows_extension=form.cleaned_data["contract_allows_extension"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Probation recorded, with what they are assessed against."))
        return redirect("lifecycle.ProbationDetailView", pk=probation.pk)


class AddStandardView(LoginRequiredMixin, PermissionRequiredMixin, ProbationScopedMixin, FormView):
    """Something genuinely new in month two. Dated, and shown as dated."""

    template_name = "lifecycle/probation_form.html"
    permission_required = "lifecycle.add_probationstandard"
    form_class = AddStandardForm
    heading = _("Add a standard")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        probation = self.get_probation()
        context["heading"] = self.heading
        context["person"] = probation.employment.person
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        probation = self.get_probation()
        try:
            probation_rules.record_standard(probation=probation, description=form.cleaned_data["description"])
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Recorded, with today's date against it."))
        return redirect("lifecycle.ProbationDetailView", pk=probation.pk)


class RecordDecisionView(LoginRequiredMixin, PermissionRequiredMixin, ProbationScopedMixin, FormView):
    """The decision. Recordable on the day it is made; the letter follows."""

    template_name = "lifecycle/probation_form.html"
    permission_required = "lifecycle.add_probationdecision"
    form_class = DecisionForm
    heading = _("Record the decision")

    def get_form_kwargs(self) -> dict[str, Any]:
        kwargs = super().get_form_kwargs()
        kwargs["probation"] = self.get_probation()
        return kwargs

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        probation = self.get_probation()
        context["heading"] = self.heading
        context["person"] = probation.employment.person
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        probation = self.get_probation()
        try:
            probation_rules.decide(
                probation=probation,
                outcome=form.cleaned_data["outcome"],
                by=getattr(self.request.user, "person", None),
                reason=form.cleaned_data["reason"],
                extended_to=form.cleaned_data.get("extended_to"),
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Decision recorded. File the letter against it once it is signed."))
        return redirect("lifecycle.ProbationDetailView", pk=probation.pk)


class AttachLetterView(LoginRequiredMixin, PermissionRequiredMixin, ProbationScopedMixin, FormView):
    """File the letter the person was actually given.

    The document goes into the vault through the ordinary upload service, so it
    gets the same checks, the same checksum and the same access rules as every
    other document. It is not a special copy kept somewhere else.
    """

    template_name = "lifecycle/probation_form.html"
    permission_required = "documents.add_document"
    form_class = LetterForm
    heading = _("File the letter")

    def get_decision(self) -> "ProbationDecision":
        return get_object_or_404(
            ProbationDecision.objects.select_related("probation__employment__person"),
            pk=self.kwargs["decision_pk"],
            probation=self.get_probation(),
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        # Resolved on the way in, not only on submit. Without this a decision id
        # borrowed from somebody else's probation renders a page that looks like
        # it will work, and only refuses once a file has been uploaded to it.
        context["decision"] = self.get_decision()
        context["heading"] = self.heading
        context["person"] = self.get_probation().employment.person
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        from peopleos.apps.documents import services as document_services

        decision = self.get_decision()
        try:
            document = document_services.file_document(
                person=decision.probation.employment.person,
                document_type=form.cleaned_data["document_type"],
                upload=form.cleaned_data["file"],
                uploaded_by=self.request.user,
                issued_on=form.cleaned_data.get("issued_on") or decision.decided_on,
            )
            probation_rules.attach_letter(decision=decision, document=document)
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Letter filed. The decision is issued."))
        return redirect("lifecycle.ProbationDetailView", pk=decision.probation_id)


class OffboardingView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Everybody on the way out, and what is still owed on them.

    The final leave balance sits on this page because it is the thing somebody
    has to hand on. It is a number Finance acts on and nothing here settles it,
    which the page says in words rather than leaving to be inferred.
    """

    template_name = "lifecycle/offboarding.html"
    permission_required = "lifecycle.change_checklist"

    #: How long a leaver stays on this page after their last day. Long enough
    #: for the steps that fall after it, short enough that the page is about
    #: people leaving rather than everybody who ever left. Future last days are
    #: included without a limit: somebody serving three months' notice is
    #: exactly who offboarding is for.
    RECENT_DAYS = 120

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        from peopleos.apps.lifecycle import offboarding
        from peopleos.apps.people.models import Employment, Person

        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        checklists = (
            Checklist.objects.open()
            .for_event(LifecycleEvent.LEAVING)
            .visible_to(self.request.user)
            .select_related("person", "template")
            .prefetch_related("items__assigned_to")
            .order_by("event_date")
        )
        context["rows"] = [
            {
                "checklist": checklist,
                "progress": services.progress(checklist, on=today),
                "stuck_on": services.next_step(checklist),
            }
            for checklist in checklists
        ]

        leavers = (
            Employment.objects.filter(
                person__in=Person.objects.visible_to(self.request.user),
                end_date__isnull=False,
                end_date__gte=today - dt.timedelta(days=self.RECENT_DAYS),
            )
            .select_related("person", "person__user", "employer")
            .order_by("-end_date")
        )
        started = {
            (row["person_id"], row["event_date"])
            for row in Checklist.objects.for_event(LifecycleEvent.LEAVING).values("person_id", "event_date")
        }
        context["leavers"] = [
            {
                "employment": employment,
                "on_a_checklist": (employment.person_id, employment.end_date) in started,
                "notice_ends_on": offboarding.notice_ends_on(employment),
                "has_account": employment.person.user_id is not None,
                "access_revoked": offboarding.access_was_revoked(employment),
                "exit_interview": offboarding.exit_interview_for(employment),
                "final_leave": offboarding.final_leave_balance(employment),
            }
            for employment in leavers
        ]
        context["has_template"] = offboarding.leaving_templates().exists()
        context["today"] = today
        return context


class StartOffboardingView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """Put a leaver on a checklist after the fact."""

    permission_required = "lifecycle.add_checklist"

    def post(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        from peopleos.apps.lifecycle import offboarding
        from peopleos.apps.people.models import Employment, Person

        employment = get_object_or_404(
            Employment.objects.select_related("person"),
            pk=kwargs["pk"],
            person__in=Person.objects.visible_to(request.user),
        )
        template = offboarding.leaving_templates().first()
        if template is None:
            messages.error(request, _("There is no leaving template to start. Add one first."))
            return redirect("lifecycle.OffboardingView")
        try:
            checklist = offboarding.start_offboarding(employment=employment, template=template)
        except ValidationError as error:
            messages.error(request, error.messages[0])
            return redirect("lifecycle.OffboardingView")
        messages.success(request, _("Leaving checklist started."))
        return redirect("lifecycle.ChecklistDetailView", pk=checklist.pk)


class RevokeAccessView(LoginRequiredMixin, PermissionRequiredMixin, ItemActionMixin, View):
    """The step that actually withdraws access, rather than reminding somebody to.

    Revoking and closing the step are one transaction. A revocation that
    happened with the step still open reads as not done; a step closed with the
    revocation rolled back is the exact failure the whole design is against.
    """

    permission_required = "accounts.change_user"

    def post(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        from peopleos.apps.lifecycle import offboarding

        item = self.get_item()
        employment = services._leaving_employment(item)
        if employment is None:
            messages.error(request, _("No employment ending on that date, so there is nothing to withdraw."))
            return redirect("lifecycle.ChecklistDetailView", pk=item.checklist_id)
        try:
            with transaction.atomic():
                offboarding.revoke_access_for(employment=employment, by=getattr(request.user, "person", None))
                services.complete_item(item=item, by=getattr(request.user, "person", None))
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, _("Access withdrawn. The account and its audit trail are untouched."))
        destination = request.POST.get("next")
        if destination:
            return redirect(destination)
        return redirect("lifecycle.ChecklistDetailView", pk=item.checklist_id)


class ExitInterviewView(LoginRequiredMixin, PermissionRequiredMixin, ItemActionMixin, FormView):
    """Record what was said, or that they would not say it."""

    template_name = "lifecycle/probation_form.html"
    permission_required = "lifecycle.add_exitinterview"
    form_class = ExitInterviewForm
    heading = _("Exit interview")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        item = self.get_item()
        context["heading"] = self.heading
        context["person"] = item.checklist.person
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        from peopleos.apps.lifecycle import offboarding

        item = self.get_item()
        employment = services._leaving_employment(item)
        if employment is None:
            form.add_error(None, _("No employment ending on that date. Check the leaving date on the record."))
            return self.form_invalid(form)
        try:
            with transaction.atomic():
                if form.cleaned_data["declined"]:
                    offboarding.decline_exit_interview(employment=employment, note=form.cleaned_data["notes"])
                else:
                    offboarding.record_exit_interview(
                        employment=employment,
                        conducted_by=getattr(self.request.user, "person", None),
                        notes=form.cleaned_data["notes"],
                    )
                services.complete_item(item=item, by=getattr(self.request.user, "person", None))
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Recorded."))
        return redirect("lifecycle.ChecklistDetailView", pk=item.checklist_id)
