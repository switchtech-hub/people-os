"""Payroll views.

HR and Finance run payroll. Employees see their own payslips. Team leads
see nothing pay-related — confirmed multiple times in the architecture.
"""

from __future__ import annotations

from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView, FormView, ListView, View

from peopleos.apps.pay import services
from peopleos.apps.pay.choices import PayslipLineType
from peopleos.apps.pay.forms import PayrollRunCreateForm
from peopleos.apps.pay.models import Payslip, PayrollRun
from peopleos.apps.people.models import Person
from peopleos.lib.views import EntityScopedMixin


# ---------------------------------------------------------------------------
# Payroll runs — HR and Finance
# ---------------------------------------------------------------------------


class PayrollRunListView(LoginRequiredMixin, PermissionRequiredMixin, EntityScopedMixin, ListView):
    template_name = "pay/payroll_run_list.html"
    permission_required = "pay.view_payrollrun"
    context_object_name = "runs"
    entity_lookup = "entity"
    paginate_by = 25

    def get_queryset(self) -> QuerySet:
        return (
            PayrollRun.objects.filter(entity__in=self.accessible_entity_ids())
            .select_related("entity", "calculated_by", "approved_by")
            .order_by("-period_year", "-period_month")
        )


class PayrollRunCreateView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    template_name = "pay/payroll_run_form.html"
    permission_required = "pay.add_payrollrun"
    form_class = PayrollRunCreateForm

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            run = services.create_run(
                entity=form.cleaned_data["entity"],
                year=form.cleaned_data["period_year"],
                month=form.cleaned_data["period_month"],
                user=self.request.user,
            )
        except ValidationError as error:
            for msg in error.messages:
                form.add_error(None, msg)
            return self.form_invalid(form)
        messages.success(self.request, _("Payroll run created."))
        return redirect("pay.PayrollRunDetailView", pk=run.pk)


class PayrollRunDetailView(LoginRequiredMixin, PermissionRequiredMixin, EntityScopedMixin, DetailView):
    template_name = "pay/payroll_run_detail.html"
    permission_required = "pay.view_payrollrun"
    model = PayrollRun
    context_object_name = "run"
    entity_lookup = "entity"

    def get_queryset(self) -> QuerySet:
        return (
            PayrollRun.objects.filter(entity__in=self.accessible_entity_ids())
            .select_related("entity", "calculated_by", "reviewed_by", "approved_by", "disbursed_by")
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        ctx = super().get_context_data(**kwargs)
        ctx["payslips"] = (
            self.object.payslips
            .select_related("person", "employment")
            .order_by("person__legal_name")
        )
        return ctx


class CalculateRunView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "pay.change_payrollrun"

    def post(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        run = get_object_or_404(PayrollRun, pk=kwargs["pk"])
        try:
            services.calculate_run(payroll_run=run, user=request.user)
        except ValidationError as error:
            messages.error(request, error.message)
            return redirect("pay.PayrollRunDetailView", pk=run.pk)
        messages.success(request, _("Payroll calculated."))
        return redirect("pay.PayrollRunDetailView", pk=run.pk)


class ReviewRunView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "pay.change_payrollrun"

    def post(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        run = get_object_or_404(PayrollRun, pk=kwargs["pk"])
        try:
            services.review_run(payroll_run=run, user=request.user)
        except ValidationError as error:
            messages.error(request, error.message)
            return redirect("pay.PayrollRunDetailView", pk=run.pk)
        messages.success(request, _("Run marked as reviewed."))
        return redirect("pay.PayrollRunDetailView", pk=run.pk)


class ApproveRunView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "pay.change_payrollrun"

    def post(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        run = get_object_or_404(PayrollRun, pk=kwargs["pk"])
        try:
            services.approve_run(payroll_run=run, user=request.user)
        except ValidationError as error:
            messages.error(request, error.message)
            return redirect("pay.PayrollRunDetailView", pk=run.pk)
        messages.success(request, _("Payroll approved."))
        return redirect("pay.PayrollRunDetailView", pk=run.pk)


class DisburseRunView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "pay.change_payrollrun"

    def post(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        run = get_object_or_404(PayrollRun, pk=kwargs["pk"])
        try:
            services.disburse_run(payroll_run=run, user=request.user)
        except ValidationError as error:
            messages.error(request, error.message)
            return redirect("pay.PayrollRunDetailView", pk=run.pk)
        messages.success(request, _("Payroll marked as disbursed."))
        return redirect("pay.PayrollRunDetailView", pk=run.pk)


class RecalculateRunView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "pay.change_payrollrun"

    def post(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        run = get_object_or_404(PayrollRun, pk=kwargs["pk"])
        try:
            services.recalculate_run(payroll_run=run, user=request.user)
        except ValidationError as error:
            messages.error(request, error.message)
            return redirect("pay.PayrollRunDetailView", pk=run.pk)
        messages.success(request, _("Run sent back to draft."))
        return redirect("pay.PayrollRunDetailView", pk=run.pk)


# ---------------------------------------------------------------------------
# Exports — HR and Finance
# ---------------------------------------------------------------------------


class ExportScheduleView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "pay.view_payrollrun"

    def get(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        run = get_object_or_404(PayrollRun, pk=kwargs["pk"])
        data = services.export_payment_schedule(payroll_run=run, user=request.user)
        response = HttpResponse(data, content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="payment_schedule_{run}.csv"'
        return response


class ExportStatutoryView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "pay.view_payrollrun"

    def get(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        run = get_object_or_404(PayrollRun, pk=kwargs["pk"])
        data = services.export_statutory_returns(payroll_run=run, user=request.user)
        response = HttpResponse(data, content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="statutory_returns_{run}.csv"'
        return response


# ---------------------------------------------------------------------------
# Payslips — HR/Finance see all, employees see their own
# ---------------------------------------------------------------------------


class PayslipDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    template_name = "pay/payslip_detail.html"
    permission_required = "pay.view_payslip"
    model = Payslip
    context_object_name = "payslip"

    def get_queryset(self) -> QuerySet:
        qs = Payslip.objects.select_related(
            "payroll_run__entity", "person", "employment__employer",
        ).prefetch_related("lines")
        if not self.request.user.has_perm("pay.view_payrollrun"):
            person = Person.objects.filter(user=self.request.user).first()
            if person:
                qs = qs.filter(person=person)
            else:
                qs = qs.none()
        return qs

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        ctx = super().get_context_data(**kwargs)
        lines = self.object.lines.all()
        ctx["earnings"] = [ln for ln in lines if ln.line_type == PayslipLineType.EARNING]
        ctx["deductions"] = [ln for ln in lines if ln.line_type == PayslipLineType.DEDUCTION]
        ctx["benefits"] = [ln for ln in lines if ln.line_type == PayslipLineType.BENEFIT]
        return ctx


class MyPayslipsView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    template_name = "pay/my_payslips.html"
    permission_required = "pay.view_payslip"
    context_object_name = "payslips"

    def get_queryset(self) -> QuerySet:
        person = get_object_or_404(Person, user=self.request.user)
        return (
            Payslip.objects.filter(person=person)
            .select_related("payroll_run__entity")
            .order_by("-payroll_run__period_year", "-payroll_run__period_month")
        )
