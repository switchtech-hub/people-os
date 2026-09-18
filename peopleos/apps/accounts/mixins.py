"""View mixins that depend on account models.

``SensitiveReadLogMixin`` lives here rather than in ``peopleos.lib`` because it
writes to ``accounts.AccessLog``. ``lib`` is shared infrastructure that apps
depend on, never the reverse - see ``DEVELOPMENT_GUIDELINES.md`` section 2. The
entity-scoping mixin stays in ``lib`` because it depends on nothing above it.
"""

from __future__ import annotations

from typing import Any

from django.contrib.contenttypes.models import ContentType
from django.db.models import QuerySet

from peopleos.lib.log import getLogger

logger = getLogger(__name__)


class SensitiveReadLogMixin:
    """Record that a sensitive record was read.

    Mixed into views exposing salary, disciplinary cases or full personal
    records. When an employee asks who has looked at their file, this is what
    answers them.
    """

    def record_denied_read(self, model: Any, object_id: Any) -> None:
        """Record that somebody asked for a record and did not get it.

        The object may not exist at all - that is the point. Somebody working
        through identifiers to see which ones answer is the clearest signal of
        an insider problem this system can produce, and it is invisible if only
        successes are kept.

        Takes the model and the requested id rather than an object, because by
        definition there is no object to hand.
        """
        from peopleos.apps.accounts.models import ReadOutcome

        self._write(
            content_type=ContentType.objects.get_for_model(model),
            object_id=object_id,
            outcome=ReadOutcome.DENIED,
        )

    def record_sensitive_read(self, obj: Any) -> None:
        """Write one access log row. Never break the request being logged.

        A failure here is worth knowing about but is not worth turning someone's
        page into a 500 - the read has already happened either way, and losing
        the audit row is the lesser harm of the two.
        """
        self._write(
            content_type=ContentType.objects.get_for_model(obj),
            object_id=obj.pk,
        )

    def _write(self, *, content_type: Any, object_id: Any, outcome: str | None = None) -> None:
        """One row, and never break the request being logged.

        A failure here is worth knowing about but is not worth turning someone's
        page into a 500 - the read has already happened either way, and losing
        the audit row is the lesser harm of the two.
        """
        from peopleos.apps.accounts.models import AccessLog, ReadOutcome

        user = getattr(self.request, "user", None)  # type: ignore[attr-defined]
        if user is None or not user.is_authenticated:
            return
        try:
            AccessLog.objects.create(
                user=user,
                content_type=content_type,
                object_id=object_id,
                outcome=outcome or ReadOutcome.GRANTED,
                view_name=type(self).__name__,
                path=self.request.path[:255],  # type: ignore[attr-defined]
                ip_address=self._client_ip(),
            )
        except Exception:  # noqa: BLE001 - deliberately broad; see the docstring
            logger.exception(
                "failed to write access log view=%s content_type=%s object_id=%s",
                type(self).__name__,
                content_type,
                object_id,
            )

    def _client_ip(self) -> str | None:
        request = self.request  # type: ignore[attr-defined]
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip() or None
        return request.META.get("REMOTE_ADDR") or None

    def get_object(self, queryset: QuerySet | None = None) -> Any:
        obj = super().get_object(queryset=queryset)  # type: ignore[misc]
        self.record_sensitive_read(obj)
        return obj
