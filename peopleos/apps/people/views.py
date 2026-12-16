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

import uuid
from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import QuerySet
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext
from django.views.generic import CreateView, DetailView, FormView, ListView, TemplateView, UpdateView, View

from peopleos.apps.accounts.mixins import SensitiveReadLogMixin
from peopleos.apps.lifecycle import offboarding as lifecycle_offboarding
from peopleos.apps.lifecycle import services as lifecycle_services
from peopleos.apps.people import services
from peopleos.apps.people.forms import (
    AllocationFormSet,
    AssignmentDateForm,
    BankAccountForm,
    ChangeSalaryForm,
    ContactDetailForm,
    EndEmploymentForm,
    IssueLoginForm,
    NextOfKinForm,
    PersonForm,
    RejectChangeForm,
    StartEmploymentForm,
    StatutoryIdentityForm,
    change_request_form_class,
)
from peopleos.apps.people.models import (
    BankAccount,
    ContactDetail,
    Employment,
    NextOfKin,
    Person,
    ProfileChangeRequest,
    StatutoryIdentity,
)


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
        invitations = self.object.user.invitations.all() if self.object.user_id else []
        context["last_invitation"] = invitations[0] if invitations else None
        context["invitation_count"] = len(invitations)
        context["employments"] = (
            self.object.employments.select_related("employer")
            .prefetch_related("salary_records", "deductions__deduction_type", "benefits__benefit_type")
            .order_by("-start_date")
        )
        context["current_employment"] = self.object.employments.current().select_related("employer").first()
        context["assignments"] = (
            self.object.assignments.current()
            .select_related("entity", "department", "reports_to")
            .order_by("-allocation_percentage")
        )
        context["direct_reports"] = (
            Person.objects.filter(assignments__reports_to=self.object, assignments__effective_to__isnull=True)
            .distinct()
            .order_by("legal_name")
        )
        return context


class PersonCreateView(LoginRequiredMixin, PermissionRequiredMixin, CreateView):
    template_name = "people/person_form.html"
    permission_required = "people.add_person"
    form_class = PersonForm
    success_url = reverse_lazy("people.PersonListView")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = "Add someone to the register"
        if "form_token" not in context:
            context["form_token"] = str(uuid.uuid4())
        return context

    def _consume_token(self, token: str) -> bool:
        """Return True if the token is fresh. False means double-submit."""
        used: list = self.request.session.setdefault("_used_form_tokens", [])
        if token in used:
            return False
        used.append(token)
        used[:] = used[-20:]
        self.request.session.modified = True
        return True

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        token = self.request.POST.get("_form_token", "")
        if not token or not self._consume_token(token):
            return redirect(self.success_url)

        matches = form.name_matches()
        name = form.cleaned_data.get("legal_name", "").strip()
        confirmed_name = self.request.POST.get("_confirmed_name", "")
        if matches and confirmed_name.lower() != name.lower():
            return self.render_to_response(
                self.get_context_data(form=form, name_matches=matches)
            )

        return super().form_valid(form)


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
    """Take somebody on, and offer to start them on a joining checklist.

    Composed here rather than inside ``start_employment``, because not every
    employment is somebody joining. The roster importer creates employments in
    bulk for people who started years ago, and a rehire or a contract renewal
    is an employment beginning without a first day to run steps against. The
    intent belongs to this screen, where one named person is being taken on
    today, and the whole thing is one transaction so a checklist cannot survive
    an employment that failed to save.
    """

    permission_required = "people.add_employment"
    form_class = StartEmploymentForm
    heading = "Start an employment"
    success_message = "Employment recorded."

    @transaction.atomic
    def apply(self, form) -> None:  # type: ignore[no-untyped-def]
        fields = dict(form.cleaned_data)
        template = fields.pop("joining_template", None)
        employment = services.start_employment(person=self.person, **fields)
        if template is not None:
            lifecycle_services.start_onboarding(employment=employment, template=template)
            self.success_message = "Employment recorded and the joining checklist started."


class EndEmploymentView(LoginRequiredMixin, PermissionRequiredMixin, PersonActionMixin, FormView):
    """End an employment, and offer to start the leaving checklist.

    What ends is the employment. The record, the documents and the leave history
    stay, because the questions asked after somebody leaves are exactly the ones
    about what was true while they were here. Access is withdrawn on the
    checklist, by a step that actually withdraws it.
    """

    permission_required = "people.change_employment"
    form_class = EndEmploymentForm
    heading = "End an employment"
    success_message = "Employment ended. Nothing has been deleted."

    @transaction.atomic
    def apply(self, form) -> None:  # type: ignore[no-untyped-def]
        employment = get_object_or_404(Employment, pk=self.kwargs["employment_pk"], person=self.person)
        fields = dict(form.cleaned_data)
        template = fields.pop("leaving_template", None)
        services.end_employment(employment=employment, **fields)
        if template is not None:
            lifecycle_offboarding.start_offboarding(employment=employment, template=template)
            self.success_message = "Employment ended and the leaving checklist started. Nothing has been deleted."


class ChangeSalaryView(LoginRequiredMixin, PermissionRequiredMixin, PersonActionMixin, FormView):
    permission_required = "people.add_salaryrecord"
    form_class = ChangeSalaryForm
    heading = "Change salary"
    success_message = "Salary changed. The previous record was closed, not overwritten."

    def apply(self, form) -> None:  # type: ignore[no-untyped-def]
        employment = get_object_or_404(Employment, pk=self.kwargs["employment_pk"], person=self.person)
        services.change_salary(employment=employment, **form.cleaned_data)


class PersonSectionEditorMixin:
    """Edit one card of somebody else's record, as HR.

    The person is resolved through ``visible_to`` before anything else happens,
    so a section belonging to somebody out of scope is 404 rather than 403 - the
    same rule the rest of the register follows.

    Deliberately not a subclass of ``PersonScopedMixin``: the object being
    edited here is the contact detail or the bank account, not the person, and
    conflating the two is how a scoping check ends up guarding the wrong row.
    """

    section_label = ""

    def dispatch(self, request, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        """No anonymous branch: LoginRequiredMixin sits ahead of this in the MRO
        and has already redirected. Were that ever reordered, ``visible_to``
        returns nothing for an anonymous user, so this still fails closed with a
        404 rather than an AttributeError.
        """
        self.person = get_object_or_404(Person.objects.visible_to(request.user), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)  # type: ignore[misc]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)  # type: ignore[misc]
        context["person"] = self.person
        context["heading"] = f"{self.section_label}: {self.person.display_name}"
        return context

    def get_success_url(self) -> str:
        return reverse_lazy("people.PersonDetailView", kwargs={"pk": self.person.pk})


class SingleSectionEditorMixin(PersonSectionEditorMixin):
    """For the sections a person has exactly one of.

    ``get_object`` returns an unsaved instance when there is nothing recorded
    yet, so opening the form never writes anything. A GET that creates a row is
    a GET with a side effect, and those are the ones that fire twice.
    """

    model: Any = None

    def get_object(self, queryset: QuerySet | None = None) -> Any:
        return self.model.objects.filter(person=self.person).first() or self.model(person=self.person)


class EditContactDetailView(LoginRequiredMixin, PermissionRequiredMixin, SingleSectionEditorMixin, UpdateView):
    template_name = "people/person_section_form.html"
    permission_required = "people.change_contactdetail"
    form_class = ContactDetailForm
    model = ContactDetail
    section_label = "Contact details"


class EditBankAccountView(LoginRequiredMixin, PermissionRequiredMixin, SingleSectionEditorMixin, UpdateView):
    template_name = "people/person_section_form.html"
    permission_required = "people.change_bankaccount"
    form_class = BankAccountForm
    model = BankAccount
    section_label = "Bank account"


class EditStatutoryIdentityView(LoginRequiredMixin, PermissionRequiredMixin, SingleSectionEditorMixin, UpdateView):
    template_name = "people/person_section_form.html"
    permission_required = "people.change_statutoryidentity"
    form_class = StatutoryIdentityForm
    model = StatutoryIdentity
    section_label = "Statutory"


class AddNextOfKinView(LoginRequiredMixin, PermissionRequiredMixin, PersonSectionEditorMixin, CreateView):
    """Next of kin is a list, not a field: people name more than one."""

    template_name = "people/person_section_form.html"
    permission_required = "people.add_nextofkin"
    form_class = NextOfKinForm
    model = NextOfKin
    section_label = "Add next of kin"

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        form.instance.person = self.person
        return super().form_valid(form)


class EditNextOfKinView(LoginRequiredMixin, PermissionRequiredMixin, PersonSectionEditorMixin, UpdateView):
    template_name = "people/person_section_form.html"
    permission_required = "people.change_nextofkin"
    form_class = NextOfKinForm
    model = NextOfKin
    section_label = "Next of kin"

    def get_object(self, queryset: QuerySet | None = None) -> Any:
        """Scoped through the person, so a kin id from another record is 404."""
        return get_object_or_404(NextOfKin, pk=self.kwargs["kin_pk"], person=self.person)


class IssueLoginView(LoginRequiredMixin, PermissionRequiredMixin, PersonSectionEditorMixin, FormView):
    """Create an account for somebody and invite them to set their own password."""

    template_name = "people/person_section_form.html"
    permission_required = "accounts.add_user"
    form_class = IssueLoginForm
    section_label = "Give a login to"

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            services.issue_login(
                person=self.person,
                email=form.cleaned_data["email"],
                role=form.cleaned_data["role"],
                issued_by=self.request.user,
                base_url=self.request.build_absolute_uri("/"),
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Account created and the invitation sent."))
        return super().form_valid(form)


class ResendInvitationView(LoginRequiredMixin, PermissionRequiredMixin, PersonSectionEditorMixin, View):
    """Send the invitation again. The link lasts a day, and people are away."""

    permission_required = "accounts.add_user"

    def post(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        if self.person.user_id is None:
            raise Http404("This person has no account to invite.")
        services.send_invitation(
            user=self.person.user,
            issued_by=request.user,
            base_url=request.build_absolute_uri("/"),
        )
        messages.success(request, _("Invitation sent again."))
        return redirect("people.PersonDetailView", pk=self.person.pk)


class SetAssignmentsView(LoginRequiredMixin, PermissionRequiredMixin, PersonActionMixin, FormView):
    """Set the whole allocation at once.

    One row at a time would let somebody sit at 160% of themselves between two
    saves, and the rule that matters - concurrent shares total 100 - is about
    the set, not any single row.
    """

    permission_required = "people.add_assignment"
    form_class = AssignmentDateForm
    template_name = "people/assignment_form.html"
    heading = "Set assignments"
    success_message = "Assignments set. The previous ones were closed, not overwritten."

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.setdefault("formset", AllocationFormSet(self.request.POST or None))
        return context

    def post(self, request, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        form = self.get_form()
        formset = AllocationFormSet(request.POST)
        if not (form.is_valid() and formset.is_valid()):
            return self.render_to_response(self.get_context_data(form=form, formset=formset))
        try:
            services.set_assignments(
                person=self.person,
                allocations=[f.cleaned_data for f in formset.forms if f.cleaned_data],
                effective_from=form.cleaned_data["effective_from"],
            )
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
            return self.render_to_response(self.get_context_data(form=form, formset=formset))
        messages.success(request, self.success_message)
        return redirect(self.get_success_url())


class OrgChartView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """The reporting structure, drawn from the foreign key.

    Every current assignment is fetched once and the tree assembled in Python,
    so the cost does not depend on how deep the structure goes.
    """

    template_name = "people/org_chart.html"
    permission_required = "people.view_assignment"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        rows = services.org_chart_rows()
        children: dict = {}
        for row in rows:
            children.setdefault(row["reports_to"].pk if row["reports_to"] else None, []).append(row)
        context["roots"] = children.get(None, [])
        context["children"] = children
        context["total"] = len(rows)
        return context


class DataQualityView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Things about the reporting structure somebody should have decided.

    None of them is an error. They are the shape of a group that grew fast, and
    a system storing a supervisor as a name could never surface them.
    """

    template_name = "people/data_quality.html"
    permission_required = "people.view_dataquality"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["exceptions"] = services.data_quality_exceptions()
        return context


class MyRecordView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    """The signed-in person's own record.

    A stable address that does not require anyone to know their own identifier.
    Someone with a login but no staff record - which happens while a joiner is
    being set up - gets a 404 rather than an error.
    """

    template_name = "people/person_detail.html"
    permission_required = "people.view_person"
    context_object_name = "person"

    def get_object(self, queryset: QuerySet | None = None) -> Any:
        person = Person.objects.filter(user=self.request.user).first()
        if person is None:
            raise Http404("You do not have a staff record yet.")
        return person

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        person = self.object
        context["next_of_kin"] = person.next_of_kin.all()
        context["employments"] = person.employments.select_related("employer").prefetch_related("salary_records")
        context["current_employment"] = person.employments.current().first()
        context["assignments"] = person.assignments.current().select_related("entity", "department", "reports_to")
        context["direct_reports"] = (
            Person.objects.filter(assignments__reports_to=person, assignments__effective_to__isnull=True)
            .distinct()
            .order_by("legal_name")
        )
        context["is_own_record"] = True
        return context


class RequestProfileChangeView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    """Ask HR to change one part of your own record.

    Nothing is written to the record here. Each changed field becomes its own
    pending request, so HR can accept the new phone number and query the new
    bank account separately.
    """

    template_name = "people/change_request_form.html"
    permission_required = "people.add_profilechangerequest"

    SECTIONS = {
        "contact": ("contact_detail", "Contact details"),
        "bank": ("bank_account", "Bank account"),
    }

    def dispatch(self, request, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        if not request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)
        self.person = get_object_or_404(Person, user=request.user)
        section = self.kwargs["section"]
        if section not in self.SECTIONS:
            raise Http404("No such section.")
        attribute, self.section_label = self.SECTIONS[section]
        self.instance = getattr(self.person, attribute, None)
        if self.instance is None:
            raise Http404("There is nothing recorded here yet. HR can add it for you.")
        return super().dispatch(request, *args, **kwargs)

    def get_form_class(self):  # type: ignore[no-untyped-def]
        return change_request_form_class(self.instance)

    def get_form_kwargs(self) -> dict[str, Any]:
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.instance
        return kwargs

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["person"] = self.person
        context["heading"] = f"Request a change: {self.section_label}"
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        changes = {name: form.cleaned_data[name] for name in form.changed_data}
        try:
            created = services.request_profile_changes(
                person=self.person,
                requested_by=self.request.user,
                instance=self.instance,
                changes=changes,
            )
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
            return self.form_invalid(form)
        messages.success(
            self.request,
            ngettext(
                "%(count)s change sent to HR. Your record is unchanged until they accept it.",
                "%(count)s changes sent to HR. Your record is unchanged until they accept it.",
                len(created),
            )
            % {"count": len(created)},
        )
        return redirect("people.MyRecordView")


class ChangeRequestListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """HR sees the whole queue; everyone else sees only what they asked for."""

    template_name = "people/change_request_list.html"
    permission_required = "people.view_profilechangerequest"
    context_object_name = "requests"
    paginate_by = 50

    def get_queryset(self) -> QuerySet:
        return (
            ProfileChangeRequest.objects.visible_to(self.request.user)
            .select_related("person", "requested_by", "reviewed_by", "content_type")
            .order_by("status", "-created_date")
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["pending_count"] = ProfileChangeRequest.objects.visible_to(self.request.user).pending().count()
        return context


class ChangeRequestDecisionMixin:
    """Shared lookup for the two decision views.

    Carries no access control of its own - each view declares the mixins and its
    own ``permission_required``, so the protection is visible on the class rather
    than inherited from somewhere a reader has to go and find. Declaring it here
    would not work anyway: ``PermissionRequiredMixin`` sets
    ``permission_required = None`` and sits earlier in the MRO, so it wins.
    """

    def get_request_object(self) -> ProfileChangeRequest:
        return get_object_or_404(ProfileChangeRequest, pk=self.kwargs["pk"])


class ApproveChangeRequestView(LoginRequiredMixin, PermissionRequiredMixin, ChangeRequestDecisionMixin, View):
    """Accept a change. POST only: it writes to somebody's record."""

    permission_required = "people.change_profilechangerequest"

    def post(self, request, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        change_request = self.get_request_object()
        try:
            services.approve_profile_change(request_obj=change_request, reviewed_by=request.user)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, "Change applied and the employee told.")
        return redirect("people.ChangeRequestListView")


class RejectChangeRequestView(LoginRequiredMixin, PermissionRequiredMixin, ChangeRequestDecisionMixin, FormView):
    """Decline a change, with a reason the employee is sent."""

    permission_required = "people.change_profilechangerequest"
    template_name = "people/action_form.html"
    form_class = RejectChangeForm

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        change_request = self.get_request_object()
        context["person"] = change_request.person
        context["heading"] = f"Not approving: {change_request.field_label}"
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            services.reject_profile_change(
                request_obj=self.get_request_object(),
                reviewed_by=self.request.user,
                reason=form.cleaned_data["reason"],
            )
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
            return self.form_invalid(form)
        messages.success(self.request, "Recorded, and the employee has been told why.")
        return redirect("people.ChangeRequestListView")
