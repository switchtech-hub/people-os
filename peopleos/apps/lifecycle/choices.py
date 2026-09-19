"""Constants for checklists."""

from django.db import models
from django.utils.translation import gettext_lazy as _


class LifecycleEvent(models.TextChoices):
    """What a template is a list of steps for."""

    JOINING = "JOINING", _("somebody joining")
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
