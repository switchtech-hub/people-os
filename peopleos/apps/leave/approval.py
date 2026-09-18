"""Who may decide somebody's leave request.

Every routing rule lives here, so that changing any of them is a change in one
place with its own tests and nothing else in the workflow has to know how an
approver was arrived at. The rules themselves are ADR-0011 and are interim.

The awkward cases this exists to handle, none of them hypothetical:

* somebody split across two entities reports to two line managers;
* somebody at the top of the chart reports to nobody;
* the approver is the person most likely to be away.
"""

import datetime as dt

from django.utils import timezone

from peopleos.apps.accounts.roles import HR


def line_managers_of(person, on: dt.date | None = None) -> list:
    """Whoever they report to on a current assignment.

    All of them, not the first. Somebody split across two entities reports to
    two people, and picking one would be picking an entity as "the" employer for
    leave purposes - a fact about the Group that nobody has stated.
    """
    del on  # Assignments are already narrowed to the current ones.
    return [
        assignment.reports_to
        for assignment in person.assignments.current().select_related("reports_to")
        if assignment.reports_to_id
    ]


def delegates_of(people, on: dt.date) -> list:
    """Anybody standing in for one of these approvers today."""
    from peopleos.apps.leave.models import ApprovalDelegation

    if not people:
        return []
    return [
        delegation.delegate
        for delegation in ApprovalDelegation.objects.filter(
            approver__in=people, start_date__lte=on, end_date__gte=on
        ).select_related("delegate")
    ]


def hr_people() -> list:
    """HR can unstick a request when a manager is unreachable.

    Not a normal route. It is here because the alternative is a request nothing
    will ever pick up, and somebody having to ask in person - which is the thing
    the workflow exists to replace.
    """
    from peopleos.apps.people.models import Person

    return list(Person.objects.filter(user__groups__name=HR, user__is_active=True).distinct())


def approvers_for(person, on: dt.date | None = None) -> list:
    """Everybody who may decide this person's leave, deduplicated.

    Never the person themselves, whatever hat they are wearing. The check is on
    the person rather than on the role, because HR request leave too and so do
    delegates.
    """
    on = on or timezone.localdate()

    managers = line_managers_of(person, on)
    candidates = managers + delegates_of(managers, on) + hr_people()

    seen, approvers = set(), []
    for candidate in candidates:
        if candidate.pk == person.pk or candidate.pk in seen:
            continue
        seen.add(candidate.pk)
        approvers.append(candidate)
    return approvers


def may_decide(user, request) -> bool:
    """Whether this signed-in user may decide this request.

    Read from the approvers recorded when it was submitted rather than worked
    out again now. A manager who moved on afterwards should not lose the ability
    to finish deciding what they were asked, and a new manager should not silently
    inherit it.
    """
    person = getattr(user, "person", None)
    if person is None or person.pk == request.person_id:
        return False
    return request.approvers.filter(pk=person.pk).exists()
