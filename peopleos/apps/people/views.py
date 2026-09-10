"""Person record screens.

Two independent controls apply to every one of these, and they answer different
questions - see ``apps/accounts/roles.py``:

* the permission decides whether this kind of user may look at person records
* ``Person.objects.visible_to()`` decides whose

The detail view applies the same split within the page: which record you may
open is scope, which sections of it you may read is permission. That is why a
team lead sees a colleague's name and not their national identity number,
without a single ``{% if %}`` about job titles.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import QuerySet
from django.urls import reverse_lazy
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from peopleos.apps.accounts.mixins import SensitiveReadLogMixin
from peopleos.apps.people.forms import PersonForm
from peopleos.apps.people.models import Person


class PersonScopedMixin:
    """Restrict to the person records this user may see.

    Applied to ``get_object()`` as well as ``get_queryset()``: Django's
    ``get_object()`` accepts a queryset argument, so scoping only the queryset
    would leave a subclass free to bypass it. Denial is 404 rather than 403 -
    a 403 would confirm the record exists.
    """

    def get_queryset(self) -> QuerySet:
        return Person.objects.visible_to(self.request.user)  # type: ignore[attr-defined]

    def get_object(self, queryset: QuerySet | None = None) -> Any:
        return super().get_object(queryset=self.get_queryset())  # type: ignore[misc]


class PersonListView(LoginRequiredMixin, PermissionRequiredMixin, PersonScopedMixin, ListView):
    template_name = "people/person_list.html"
    permission_required = "people.view_person"
    context_object_name = "people"
    paginate_by = 50

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        # The count across every page, not just this one. Computed here rather
        # than in the template, where getting it wrong is silent.
        context["total_people"] = context["paginator"].count if context["paginator"] else len(context["people"])
        return context

    def get_queryset(self) -> QuerySet:
        # select_related covers everything the row template touches, so the
        # query count stays flat however many people are on the register.
        return (
            Person.objects.visible_to(self.request.user).select_related("user", "contact_detail").order_by("legal_name")
        )


class PersonDetailView(
    LoginRequiredMixin, PermissionRequiredMixin, SensitiveReadLogMixin, PersonScopedMixin, DetailView
):
    template_name = "people/person_detail.html"
    permission_required = "people.view_person"
    context_object_name = "person"

    def get_queryset(self) -> QuerySet:
        return Person.objects.visible_to(self.request.user).select_related(
            "user", "statutory_identity", "bank_account", "contact_detail"
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["next_of_kin"] = self.object.next_of_kin.all()
        return context


class PersonCreateView(LoginRequiredMixin, PermissionRequiredMixin, CreateView):
    template_name = "people/person_form.html"
    permission_required = "people.add_person"
    form_class = PersonForm
    success_url = reverse_lazy("people.PersonListView")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = "Add someone to the register"
        return context


class PersonUpdateView(LoginRequiredMixin, PermissionRequiredMixin, PersonScopedMixin, UpdateView):
    template_name = "people/person_form.html"
    permission_required = "people.change_person"
    form_class = PersonForm

    def get_success_url(self) -> str:
        return reverse_lazy("people.PersonDetailView", kwargs={"pk": self.object.pk})

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = f"Edit {self.object.display_name}"
        return context
