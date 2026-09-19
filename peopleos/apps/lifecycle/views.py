"""Checklists: what is outstanding, and who owes it.

Two audiences. Somebody with steps of their own needs to see theirs and nothing
else; HR needs to see every checklist in flight and which ones have stalled.

A checklist nobody finishes is worse than no checklist, so both pages lead with
what is late rather than with what is done.
"""

from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView, ListView, View

from peopleos.apps.lifecycle import services
from peopleos.apps.lifecycle.models import Checklist, ChecklistItem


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
        context["today"] = today
        return context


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
