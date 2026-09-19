"""The asset register.

Scope here is the entity that owns the asset rather than the person holding it.
An asset belongs to the company that bought it, and somebody who may not see an
entity has no business reading its equipment list, whoever is carrying it today.
"""

from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from django.views.generic import FormView, ListView, TemplateView

from peopleos.apps.assets import services
from peopleos.apps.assets.forms import AssetForm, IssueAssetForm, ReturnAssetForm, WriteOffForm
from peopleos.apps.assets.models import Asset, AssetIssue
from peopleos.apps.people.models import Person


class AssetListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """Everything the Group owns, and who has it."""

    template_name = "assets/assets.html"
    permission_required = "assets.view_asset"
    context_object_name = "assets"

    def get_queryset(self) -> QuerySet:
        return (
            Asset.objects.visible_to(self.request.user)
            .select_related("entity")
            .prefetch_related("issues__person")
            .order_by("written_off_on", "entity__name", "description")
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["rows"] = [
            {"asset": asset, "held_by": asset.current_issue(), "condition": asset.last_known_condition()}
            for asset in context["assets"]
        ]
        return context


class AssetScopedMixin:
    """Resolve an asset through who may see it, never through the model."""

    @cached_property
    def asset(self) -> Asset:
        return get_object_or_404(
            Asset.objects.visible_to(self.request.user).select_related("entity"),  # type: ignore[attr-defined]
            pk=self.kwargs["pk"],  # type: ignore[attr-defined]
        )


class AssetDetailView(LoginRequiredMixin, PermissionRequiredMixin, AssetScopedMixin, TemplateView):
    """One asset and everywhere it has been.

    A ``TemplateView``: the page is the asset plus a computed history, and a
    ``DetailView`` whose object is only half the page is a shape that invites
    the other half to be fetched in the template.
    """

    template_name = "assets/asset_detail.html"
    permission_required = "assets.view_asset"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["asset"] = self.asset
        context["issues"] = list(
            self.asset.issues.select_related("person", "issued_by", "received_by").order_by("-issued_on")
        )
        context["held_by"] = self.asset.current_issue()
        context["condition"] = self.asset.last_known_condition()
        return context


class AssetCreateView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    """Put something on the register."""

    template_name = "assets/asset_form.html"
    permission_required = "assets.add_asset"
    form_class = AssetForm
    heading = _("Register an asset")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = self.heading
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        asset = form.save()
        messages.success(self.request, _("On the register."))
        return redirect("assets.AssetDetailView", pk=asset.pk)


class IssueAssetView(LoginRequiredMixin, PermissionRequiredMixin, AssetScopedMixin, FormView):
    template_name = "assets/asset_form.html"
    permission_required = "assets.add_assetissue"
    form_class = IssueAssetForm
    heading = _("Issue an asset")

    def get_form_kwargs(self) -> dict[str, Any]:
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_initial(self) -> dict[str, Any]:
        return {"issued_on": timezone.localdate()}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = f"{self.heading}: {self.asset}"
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            services.issue(
                asset=self.asset,
                person=form.cleaned_data["person"],
                condition=form.cleaned_data["condition"],
                issued_by=getattr(self.request.user, "person", None),
                on=form.cleaned_data["issued_on"],
                cross_entity_reason=form.cleaned_data["cross_entity_reason"],
                note=form.cleaned_data["note"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Issued."))
        return redirect("assets.AssetDetailView", pk=self.asset.pk)


class ReturnAssetView(LoginRequiredMixin, PermissionRequiredMixin, AssetScopedMixin, FormView):
    template_name = "assets/asset_form.html"
    permission_required = "assets.change_assetissue"
    form_class = ReturnAssetForm
    heading = _("Take an asset back")

    def get_initial(self) -> dict[str, Any]:
        return {"returned_on": timezone.localdate()}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = f"{self.heading}: {self.asset}"
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        held = self.asset.current_issue()
        if held is None:
            form.add_error(None, _("Nobody has that, so there is nothing to take back."))
            return self.form_invalid(form)
        try:
            services.take_back(
                issue=held,
                condition=form.cleaned_data["condition"],
                received_by=getattr(self.request.user, "person", None),
                on=form.cleaned_data["returned_on"],
                note=form.cleaned_data["note"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Back on the shelf."))
        return redirect("assets.AssetDetailView", pk=self.asset.pk)


class WriteOffAssetView(LoginRequiredMixin, PermissionRequiredMixin, AssetScopedMixin, FormView):
    """Mark it gone. Nothing is removed from the register."""

    template_name = "assets/asset_form.html"
    permission_required = "assets.change_asset"
    form_class = WriteOffForm
    heading = _("Write off an asset")

    def get_initial(self) -> dict[str, Any]:
        return {"written_off_on": timezone.localdate()}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["heading"] = f"{self.heading}: {self.asset}"
        return context

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        try:
            services.write_off(
                asset=self.asset,
                reason=form.cleaned_data["reason"],
                note=form.cleaned_data["note"],
                on=form.cleaned_data["written_off_on"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(self.request, _("Marked as written off. It stays on the register."))
        return redirect("assets.AssetDetailView", pk=self.asset.pk)


class PersonAssetsView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """What one person is holding.

    The page a leaving checklist sends somebody to. Scoped by the person,
    because that is the question being asked - what has this leaver got - and
    each asset is still only listed if its entity is visible.
    """

    template_name = "assets/person_assets.html"
    permission_required = "assets.view_asset"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        person = get_object_or_404(Person.objects.visible_to(self.request.user), pk=self.kwargs["pk"])
        visible = Asset.objects.visible_to(self.request.user)
        context["person"] = person
        context["outstanding"] = [held for held in services.outstanding_for(person) if held.asset in visible]
        context["history"] = list(
            AssetIssue.objects.for_person(person)
            .filter(returned_on__isnull=False, asset__in=visible)
            .select_related("asset", "asset__entity")
            .order_by("-returned_on")
        )
        return context
