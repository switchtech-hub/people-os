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

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, DetailView, FormView, ListView, UpdateView

from peopleos.apps.accounts.mixins import SensitiveReadLogMixin
from peopleos.apps.people import services
from peopleos.apps.people.forms import ChangeSalaryForm, EndEmploymentForm, PersonForm, StartEmploymentForm
from peopleos.apps.people.models import Employment, Person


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
        context["employments"] = (
            self.object.employments.select_related("employer")
            .prefetch_related("salary_records")
            .order_by("-start_date")
        )
        context["current_employment"] = self.object.employments.current().select_related("employer").first()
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


class PersonActionMixin:
    """Shared behaviour for the actions that change someone's employment.

    Deliberately carries no access control of its own. Each view declares
    ``LoginRequiredMixin`` and ``PermissionRequiredMixin`` itself, so the
    protection is visible on the class rather than inherited from somewhere a
    reader has to go and look - and so the guardrail can see it too.

    The person is resolved through ``Person.objects.visible_to``, so a URL for
    somebody out of scope is a 404 here exactly as it is on the record itself.
    An action endpoint that skipped that check would be the way round the front
    door.

    Order of refusals, given the mixins run first:

    * not signed in -> redirected to sign in
    * no permission -> 403, decided before anything is looked up, so it
      discloses nothing about whether the person exists
    * has permission, out of scope -> 404
    """

    template_name = "people/action_form.html"

    def dispatch(self, request, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        self.person = get_object_or_404(Person.objects.visible_to(request.user), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self) -> str:
        return reverse_lazy("people.PersonDetailView", kwargs={"pk": self.person.pk})

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["person"] = self.person
        context["heading"] = self.heading
        return context

    def apply(self, form) -> None:  # type: ignore[no-untyped-def]
        raise NotImplementedError

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            self.apply(form)
        except ValidationError as error:
            # A service refusing is a message to the user, not a 500.
            for message in error.messages:
                form.add_error(None, message)
            return self.form_invalid(form)
        messages.success(self.request, self.success_message)
        return redirect(self.get_success_url())


class StartEmploymentView(LoginRequiredMixin, PermissionRequiredMixin, PersonActionMixin, FormView):
    permission_required = "people.add_employment"
    form_class = StartEmploymentForm
    heading = "Start an employment"
    success_message = "Employment recorded."

    def apply(self, form) -> None:  # type: ignore[no-untyped-def]
        services.start_employment(person=self.person, **form.cleaned_data)


class EndEmploymentView(LoginRequiredMixin, PermissionRequiredMixin, PersonActionMixin, FormView):
    permission_required = "people.change_employment"
    form_class = EndEmploymentForm
    heading = "End an employment"
    success_message = "Employment ended. Nothing has been deleted."

    def apply(self, form) -> None:  # type: ignore[no-untyped-def]
        employment = get_object_or_404(Employment, pk=self.kwargs["employment_pk"], person=self.person)
        services.end_employment(employment=employment, **form.cleaned_data)


class ChangeSalaryView(LoginRequiredMixin, PermissionRequiredMixin, PersonActionMixin, FormView):
    permission_required = "people.add_salaryrecord"
    form_class = ChangeSalaryForm
    heading = "Change salary"
    success_message = "Salary changed. The previous record was closed, not overwritten."

    def apply(self, form) -> None:  # type: ignore[no-untyped-def]
        employment = get_object_or_404(Employment, pk=self.kwargs["employment_pk"], person=self.person)
        services.change_salary(employment=employment, **form.cleaned_data)
