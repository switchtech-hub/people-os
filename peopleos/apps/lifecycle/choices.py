"""Constants for checklists."""

from django.db import models
from django.utils.translation import gettext_lazy as _


class LifecycleEvent(models.TextChoices):
    """What a template is a list of steps for."""

    JOINING = "JOINING", _("somebody joining")
    CONFIRMATION = "CONFIRMATION", _("a probation being decided")
    LEAVING = "LEAVING", _("somebody leaving")
    ROLE_CHANGE = "ROLE_CHANGE", _("a change of role")


class Assignee(models.TextChoices):
    """Who a step falls to.

    Recorded as a role on the template and resolved to a person when a checklist
    is created. A step owned by "IT" has nobody to chase on the day nobody holds
    that role, so the instance records the person it landed on.
    """

    HR = "HR", _("HR")
    IT = "IT", _("the technology team")
    LINE_MANAGER = "LINE_MANAGER", _("the line manager")
    EMPLOYEE = "EMPLOYEE", _("the employee themselves")


class ItemStatus(models.TextChoices):
    OPEN = "OPEN", _("outstanding")
    DONE = "DONE", _("done")
    NOT_NEEDED = "NOT_NEEDED", _("not needed")


class ItemAction(models.TextChoices):
    """What answers a step, beyond somebody saying it is done.

    The same argument as ``document_type``: a tick records that somebody
    remembered, not that the thing happened. Where the platform already holds
    the fact, the step should read it.

    This is both the evidence and the link. A step that issues a login sends
    whoever owns it to the invitation screen, and closes when the account is
    there - not when they come back and tick it.
    """

    NONE = "NONE", _("nothing; it is ticked when done")
    ISSUE_LOGIN = "ISSUE_LOGIN", _("an account for them to sign in with")
    REVOKE_ACCESS = "REVOKE_ACCESS", _("their access actually being withdrawn")
    EXIT_INTERVIEW = "EXIT_INTERVIEW", _("an exit interview held, or declined")
    RETURN_ASSETS = "RETURN_ASSETS", _("every asset they hold actually being back")


class ProbationOutcome(models.TextChoices):
    """How a probation ended.

    There is no "passed by default". A probation that reached its end with
    nothing recorded has no outcome here, which is the whole point: the absence
    is the thing that has to be visible.
    """

    CONFIRMED = "CONFIRMED", _("confirmed in post")
    NOT_CONFIRMED = "NOT_CONFIRMED", _("not confirmed")
    EXTENDED = "EXTENDED", _("extended")
