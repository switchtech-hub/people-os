"""Asking for leave, and deciding it.

Scope and permission are separate here as everywhere else. Holding
``change_leaverequest`` says a team lead may decide requests; whether they may
decide *this* one is ``approval.may_decide``, read from the approvers recorded
when it was submitted.
"""

import datetime as dt
from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext_lazy as _
from django.views.generic import FormView, ListView, TemplateView, View

from peopleos.apps.leave import approval, workflow
from peopleos.apps.leave.forms import ApprovalDelegationForm, LeaveRequestForm, RefuseLeaveForm
from peopleos.apps.leave.models import ApprovalDelegation, LeaveLedgerEntry, LeaveRequest
from peopleos.apps.people.models import Person


class MyPersonMixin:
    """The signed-in person's own record, or 404.

    Somebody with a login and no staff record - which happens while a joiner is
    being set up - cannot ask for leave, and says so rather than erroring.
    """

    def dispatch(self, request, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        self.person = get_object_or_404(Person, user=request.user)
        return super().dispatch(request, *args, **kwargs)  # type: ignore[misc]


class MyLeaveListView(LoginRequiredMixin, PermissionRequiredMixin, MyPersonMixin, ListView):
    template_name = "leave/my_leave.html"
    permission_required = "leave.view_leaverequest"
    context_object_name = "requests"

    def get_queryset(self) -> QuerySet:
        return (
            LeaveRequest.objects.filter(person=self.person)
            .select_related("leave_type", "decided_by")
            .order_by("-start_date")
        )


class LeaveRequestCreateView(LoginRequiredMixin, PermissionRequiredMixin, MyPersonMixin, FormView):
    template_name = "leave/request_form.html"
    permission_required = "leave.add_leaverequest"
    form_class = LeaveRequestForm

    def get_form_kwargs(self) -> dict[str, Any]:
        kwargs = super().get_form_kwargs()
        kwargs["person"] = self.person
        return kwargs

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            workflow.submit(
                person=self.person,
                leave_type=form.cleaned_data["leave_type"],
                start=form.cleaned_data["start_date"],
                end=form.cleaned_data["end_date"],
                note=form.cleaned_data.get("note", ""),
                certificate=form.cleaned_data.get("certificate"),
                half_day_start=form.cleaned_data.get("half_day_start", ""),
                half_day_end=form.cleaned_data.get("half_day_end", ""),
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Sent for approval."))
        return redirect("leave.MyLeaveListView")


class LeaveApprovalListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """What this person has been asked to decide."""

    template_name = "leave/to_decide.html"
    permission_required = "leave.change_leaverequest"
    context_object_name = "requests"

    def get_queryset(self) -> QuerySet:
        person = getattr(self.request.user, "person", None)
        if person is None:
            return LeaveRequest.objects.none()
        return (
            LeaveRequest.objects.waiting()
            .filter(approvers=person)
            .exclude(person=person)
            .select_related("person", "leave_type")
            .order_by("start_date")
        )


class DecideMixin:
    """Resolve the request through who may decide it, not through the model."""

    def get_request_object(self) -> LeaveRequest:
        found = get_object_or_404(LeaveRequest, pk=self.kwargs["pk"])  # type: ignore[attr-defined]
        if not approval.may_decide(self.request.user, found):  # type: ignore[attr-defined]
            raise Http404("Not yours to decide.")
        return found


class ApproveLeaveView(LoginRequiredMixin, PermissionRequiredMixin, DecideMixin, View):
    permission_required = "leave.change_leaverequest"

    def post(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        found = self.get_request_object()
        try:
            workflow.approve(request=found, decided_by=request.user.person)
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, _("Approved, and the days taken from their balance."))
        return redirect("leave.LeaveApprovalListView")


class RefuseLeaveView(LoginRequiredMixin, PermissionRequiredMixin, DecideMixin, FormView):
    template_name = "leave/refuse_form.html"
    permission_required = "leave.change_leaverequest"
    form_class = RefuseLeaveForm

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["leave_request"] = self.get_request_object()
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        found = self.get_request_object()
        try:
            workflow.refuse(request=found, decided_by=self.request.user.person, reason=form.cleaned_data["reason"])
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Refused, and they have been told why."))
        return redirect("leave.LeaveApprovalListView")


class CancelLeaveView(LoginRequiredMixin, PermissionRequiredMixin, MyPersonMixin, View):
    """Calling off your own request. Deciding somebody else's is not this."""

    permission_required = "leave.add_leaverequest"

    def post(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        found = get_object_or_404(LeaveRequest, pk=kwargs["pk"], person=self.person)
        try:
            workflow.cancel(request=found, cancelled_by=self.person)
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, _("Cancelled."))
        return redirect("leave.MyLeaveListView")


class MyBalanceView(LoginRequiredMixin, PermissionRequiredMixin, MyPersonMixin, TemplateView):
    """Your own balance, and every entry that produced it.

    The entries are shown rather than only the total, on purpose. "You have 14.5
    days" invites an argument; "you have 14.5 days, and here is every day added
    and taken since January" ends one. Same reasoning as the access log: the
    number is less useful than the account of how it came about.
    """

    template_name = "leave/my_balance.html"
    permission_required = "leave.view_leaveledgerentry"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        from peopleos.apps.leave import balances

        context = super().get_context_data(**kwargs)
        context["rows"] = balances.balance_rows([self.person])
        context["lapsing"] = balances.carried_expiry_for(self.person)
        context["entries"] = (
            LeaveLedgerEntry.objects.filter(person=self.person)
            .select_related("leave_type")
            .order_by("-effective_date", "-created_date")[:100]
        )
        return context


class TeamBalancesView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Balances for the people whose leave this person decides.

    Scoped through ``Person.visible_to``: a team lead sees their reports, HR sees
    the Group. Holding the permission says they may look at balances at all;
    whose is scope, and both apply.
    """

    template_name = "leave/team_balances.html"
    permission_required = "leave.change_leaverequest"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        from peopleos.apps.leave import balances

        context = super().get_context_data(**kwargs)
        people = Person.objects.visible_to(self.request.user).order_by("legal_name")
        context["rows"] = balances.balance_rows(people)
        person = getattr(self.request.user, "person", None)
        waiting = LeaveRequest.objects.waiting().select_related("person", "leave_type")
        context["waiting"] = waiting.filter(approvers=person).exclude(person=person) if person else waiting.none()
        return context


class TeamCalendarView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """Who is away, and when.

    **Deliberately not what kind of leave.** A colleague seeing that somebody was
    away is ordinary; a colleague seeing that they took eight separate single days
    of sick leave is not, and a calendar is exactly where that leaks without
    anybody deciding it should.
    """

    template_name = "leave/calendar.html"
    permission_required = "leave.view_leaverequest"
    context_object_name = "away"

    #: How far ahead the calendar looks.
    HORIZON_DAYS = 90

    def get_queryset(self) -> QuerySet:
        from django.utils import timezone

        from peopleos.apps.leave import balances

        today = timezone.localdate()
        return balances.away_between(
            Person.objects.visible_to(self.request.user),
            today,
            today + dt.timedelta(days=self.HORIZON_DAYS),
        ).select_related("person")


class DelegationListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    template_name = "leave/delegations.html"
    permission_required = "leave.view_approvaldelegation"
    context_object_name = "delegations"

    def get_queryset(self) -> QuerySet:
        in_scope = Person.objects.visible_to(self.request.user)
        return (
            ApprovalDelegation.objects.filter(
                approver__in=in_scope,
                delegate__in=in_scope,
            )
            .select_related("approver", "delegate")
            .order_by("-start_date")
        )


class DelegationCreateView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    template_name = "leave/delegation_form.html"
    permission_required = "leave.add_approvaldelegation"
    form_class = ApprovalDelegationForm

    def get_form_kwargs(self) -> dict[str, Any]:
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        form.save()
        messages.success(self.request, _("Delegation created."))
        return redirect("leave.DelegationListView")
