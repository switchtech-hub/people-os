"""Test factories for lifecycle. Never real staff data."""

import datetime as dt

import factory
import factory.django

from peopleos.apps.lifecycle.choices import Assignee, LifecycleEvent
from peopleos.apps.lifecycle.models import Probation, ProbationStandard, TaskTemplate, TaskTemplateItem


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


class ProbationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Probation

    employment = factory.SubFactory("peopleos.apps.people.factories.EmploymentFactory")
    started_on = factory.LazyAttribute(lambda o: o.employment.start_date)
    ends_on = factory.LazyAttribute(lambda o: o.started_on + dt.timedelta(days=180))
    contract_allows_extension = False


class ProbationStandardFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ProbationStandard

    probation = factory.SubFactory(ProbationFactory)
    description = factory.Sequence(lambda n: f"Standard {n}")
    recorded_on = factory.LazyAttribute(lambda o: o.probation.started_on)
