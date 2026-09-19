"""Template admin.

What happens when somebody joins is a fact about the Group that changes, and it
has to change without a release. Superuser only, following the reference-data
pattern in ``core``: the admin bypasses every view mixin this codebase relies on.

Checklists themselves are not registered. They are records of what was asked of
whom, and a screen that can edit one is a screen that can make a step look as
though it was done.
"""

from django.contrib import admin

from peopleos.apps.core.admin import SuperuserOnlyAdmin
from peopleos.apps.lifecycle.models import TaskTemplate, TaskTemplateItem


class TaskTemplateItemInline(admin.TabularInline):
    model = TaskTemplateItem
    extra = 1
    fields = ["position", "title", "assignee", "due_after_days", "blocks_completion", "action", "document_type"]


@admin.register(TaskTemplate)
class TaskTemplateAdmin(SuperuserOnlyAdmin):
    list_display = ["name", "event", "is_active"]
    list_filter = ["event", "is_active"]
    search_fields = ["name"]
    inlines = [TaskTemplateItemInline]
