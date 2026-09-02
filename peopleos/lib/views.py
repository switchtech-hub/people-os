"""Shared view infrastructure.

``EntityScopedMixin`` is the most important thing in this module. People OS holds data
for several entities, and a user must never see a record belonging to an entity they
are not assigned to - including by putting someone else's identifier in the URL.
"""

from __future__ import annotations

from typing import Any

from django.db import connection
from django.db.models import QuerySet
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.views.generic import View

from peopleos.lib.log import getLogger

logger = getLogger(__name__)


class HealthCheckView(View):
    """Liveness probe. Deliberately unauthenticated; exposes nothing.

    Listed in ``scripts/guardrails.py::PUBLIC_VIEW_ALLOWLIST``.
    """

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        try:
            with connection.cursor() as cursor:  # noqa: raw-sql-approved - liveness probe
                cursor.execute("SELECT 1")  # noqa: raw-sql-approved - liveness probe
                cursor.fetchone()
        except Exception:  # pragma: no cover - only on a real outage
            logger.exception("health check failed: database unreachable")
            return JsonResponse({"status": "unhealthy", "database": False}, status=503)
        return JsonResponse({"status": "ok", "database": True})


class EntityScopedMixin:
    """Restrict a view to the entities the requesting user may see.

    Set ``entity_lookup`` to the ORM path from this model to its entity.

        class PersonListView(LoginRequiredMixin, PermissionRequiredMixin,
                             EntityScopedMixin, ListView):
            entity_lookup = "assignments__entity"

    **This mixin fails closed.** A user with no accessible entities sees nothing, and
    an anonymous user sees nothing. Until Stage 1.2 gives ``User`` a real implementation
    of ``accessible_entity_ids()``, that means every scoped view returns an empty set -
    which is the correct direction to be wrong in.
    """

    entity_lookup: str = "entity"

    def accessible_entity_ids(self) -> frozenset:
        user = getattr(self.request, "user", None)  # type: ignore[attr-defined]
        if user is None or not user.is_authenticated:
            return frozenset()
        return user.accessible_entity_ids()

    def get_queryset(self) -> QuerySet:
        queryset = super().get_queryset()  # type: ignore[misc]
        return queryset.filter(**{f"{self.entity_lookup}__in": self.accessible_entity_ids()})

    def get_object(self, queryset: QuerySet | None = None) -> Any:
        """Scope by entity even when a queryset is supplied.

        Scoping only ``get_queryset()`` is not enough: Django's ``get_object()`` accepts
        a queryset argument, and a subclass that passes one would bypass the filter.
        We re-apply the scope unconditionally.

        Denial raises 404 rather than 403. A 403 confirms the record exists, which is
        itself a disclosure when the user has no business knowing.
        """
        if queryset is None:
            queryset = self.get_queryset()
        else:
            queryset = queryset.filter(**{f"{self.entity_lookup}__in": self.accessible_entity_ids()})
        try:
            return super().get_object(queryset=queryset)  # type: ignore[misc]
        except Http404:
            raise Http404("No such record, or it belongs to another entity.")


class SensitiveReadLogMixin:
    """Record that a sensitive record was read.

    Mixed into views that expose salary, disciplinary cases or full personal records.
    When an employee asks who has looked at their file, this is the answer.

    Stage 0 writes to the application log. **Stage 1.4 replaces the sink with the
    ``AccessLog`` model** - override :meth:`record_sensitive_read` there rather than
    changing every view.
    """

    def record_sensitive_read(self, obj: Any) -> None:
        user = getattr(self.request, "user", None)  # type: ignore[attr-defined]
        logger.info(
            "sensitive read view=%s model=%s object_id=%s user_id=%s",
            type(self).__name__,
            type(obj).__name__,
            getattr(obj, "pk", None),
            getattr(user, "pk", None),
        )

    def get_object(self, queryset: QuerySet | None = None) -> Any:
        obj = super().get_object(queryset=queryset)  # type: ignore[misc]
        self.record_sensitive_read(obj)
        return obj
