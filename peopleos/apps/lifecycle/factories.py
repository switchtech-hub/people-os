"""Test factories for lifecycle. Never real staff data."""

import factory
import factory.django

from peopleos.apps.lifecycle.choices import Assignee, LifecycleEvent
from peopleos.apps.lifecycle.models import TaskTemplate, TaskTemplateItem


class TaskTemplateFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = TaskTemplate
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"Template {n}")
    event = LifecycleEvent.JOINING
    is_active = True


class TaskTemplateItemFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = TaskTemplateItem

    template = factory.SubFactory(TaskTemplateFactory)
    position = factory.Sequence(lambda n: n)
    title = factory.Sequence(lambda n: f"Step {n}")
    assignee = Assignee.HR
    due_after_days = 0
    blocks_completion = False
