"""The vault.

The download view is the most dangerous thing in this codebase so far. Until now
the worst outcome of a scoping mistake was somebody seeing a salary. From here it
is somebody downloading a colleague's passport.

Three rules run through it, and each is here because the obvious alternative is
wrong in a way that is hard to see afterwards.

**Resolve through the scoped queryset, never through the model.**
``get_object_or_404(Document, pk=...)`` with a permission check bolted on
afterwards is the bug, and it is the easiest one in this codebase to write by
accident, because it reads as though it does the same thing.

**404, not 403, for a document outside your scope.** A 403 confirms the document
exists. For a disciplinary file that confirmation is itself the disclosure. 403
is the wrong *kind* of access; 404 is the wrong *row*.

**Record the refusals as well as the reads.** Somebody working through document
identifiers to see which ones answer is the clearest signal of an insider problem
this system can produce, and it is invisible if only successes are kept.
"""

from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView, FormView, TemplateView, View

from peopleos.apps.accounts.mixins import SensitiveReadLogMixin
from peopleos.apps.documents import alerts, services
from peopleos.apps.documents.forms import DocumentUploadForm
from peopleos.apps.documents.models import Document
from peopleos.apps.people.models import Person


class PersonInScopeMixin:
    """The person whose vault this is, or 404.

    Documents are scoped through their subject: a document is never more visible
    than the person it is about. Resolving the person first means the same rule
    is applied once, in one place, for the list, the upload and the download.
    """

    def dispatch(self, request, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        """No check for an anonymous user here, deliberately.

        ``LoginRequiredMixin`` sits ahead of this in every view that uses it and
        redirects before ``dispatch`` reaches this point - and the guardrail
        refuses a view that leaves it out. A guard for a case that cannot arise
        is a guard nobody can test, which is worse than none: it reads as
        protection and provides nothing.
        """
        self.person = get_object_or_404(Person.objects.visible_to(request.user), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)  # type: ignore[misc]

    def documents(self) -> QuerySet:
        return (
            Document.objects.filter(person=self.person)
            .select_related("document_type", "created_user", "superseded_by")
            .order_by("-created_date")
        )


class PersonDocumentListView(LoginRequiredMixin, PermissionRequiredMixin, PersonInScopeMixin, TemplateView):
    """Everything filed against one person, current and superseded alike.

    Superseded versions are shown rather than hidden. "This is the contract now"
    and "this was the contract in March" are both questions somebody will ask,
    and only one of them is answered by a list of current documents.
    """

    template_name = "documents/person_documents.html"
    permission_required = "documents.view_document"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["person"] = self.person
        context["documents"] = self.documents()
        return context


class DocumentUploadView(LoginRequiredMixin, PermissionRequiredMixin, PersonInScopeMixin, FormView):
    """File a document against somebody."""

    template_name = "documents/upload_form.html"
    permission_required = "documents.add_document"
    form_class = DocumentUploadForm

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["person"] = self.person
        context["supersedes"] = self._supersedes()
        return context

    def _supersedes(self) -> Document | None:
        """Optional, and scoped through the person like everything else."""
        pk = self.request.GET.get("supersedes")
        return self.documents().filter(pk=pk).first() if pk else None

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        cleaned = form.cleaned_data
        document = services.file_document(
            person=self.person,
            document_type=cleaned["document_type"],
            upload=cleaned["file"],
            uploaded_by=self.request.user,
            issued_on=cleaned.get("issued_on"),
            expires_on=cleaned.get("expires_on"),
            note=cleaned.get("note", ""),
        )
        replaced = self._supersedes()
        if replaced is not None:
            try:
                services.supersede(old=replaced, new=document)
            except ValidationError as error:
                form.add_error(None, error)
                return self.form_invalid(form)
            messages.success(self.request, _("Filed, and the previous version kept."))
        else:
            messages.success(self.request, _("Filed."))
        return redirect("documents.PersonDocumentListView", pk=self.person.pk)


class DocumentDownloadView(LoginRequiredMixin, PermissionRequiredMixin, SensitiveReadLogMixin, DetailView):
    """Hand over the file itself. Read the module docstring before changing this."""

    permission_required = "documents.view_document"
    model = Document

    def get_queryset(self) -> QuerySet:
        """Scoped, so `get_object` cannot reach outside it whatever it is given."""
        return Document.objects.visible_to(self.request.user).select_related("person")

    def get_object(self, queryset: QuerySet | None = None) -> Any:
        """A refusal is recorded before it is raised.

        `DetailView` would 404 quietly. The whole point of the step is that the
        attempt leaves a trace whether or not it succeeded.
        """
        try:
            return super().get_object(queryset=queryset)
        except Http404:
            self.record_denied_read(Document, self.kwargs["pk"])
            raise

    def render_to_response(self, context, **response_kwargs):  # type: ignore[no-untyped-def]
        document = self.object
        response = FileResponse(
            document.file.open("rb"),
            # Always an attachment, never inline. Nothing the vault holds is
            # rendered by a browser in our origin - which is the other half of
            # the reason SVG and HTML are refused at upload. See ADR-0009.
            as_attachment=True,
            filename=document.original_filename or "document",
            content_type=document.content_type,
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class SupersededDocumentRedirect(LoginRequiredMixin, PermissionRequiredMixin, PersonInScopeMixin, View):
    """Start filing a replacement for an existing document.

    A thin thing: it only exists so the list can offer "replace this" without the
    person having to know how to build the upload address by hand.
    """

    permission_required = "documents.add_document"

    def get(self, request, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        document = get_object_or_404(self.documents(), pk=kwargs["document_pk"])
        if document.superseded_by_id is not None:
            raise Http404("That document has already been replaced.")
        url = reverse_lazy("documents.DocumentUploadView", kwargs={"pk": self.person.pk})
        return redirect(f"{url}?supersedes={document.pk}")


class UpcomingExpiryView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """What is coming up, across every kind of deadline.

    Reads from the same sources the alert engine runs from, so the page and the
    emails cannot disagree about what is due. A dashboard maintained separately
    from the thing that sends the warnings is a dashboard that is eventually
    wrong.
    """

    template_name = "documents/upcoming.html"
    # Not view_document. That says "may look at a document", which an employee
    # now holds for their own - and this page lists everybody's deadlines by
    # name. Two different questions need two different permissions.
    permission_required = "documents.view_expiryalert"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["deadlines"] = alerts.upcoming()
        context["horizon_days"] = alerts.HORIZON_DAYS
        return context
