"""Build a demonstration environment covering every role and every view.

The people here are invented. Not one of them is a member of staff.

Locally it just runs. Anywhere else - staging included - it refuses unless
ALLOW_DEMO_SEED is set, because it creates accounts that share one password and
a demo password on a real register would be the worst bug in the repository.
Set that variable on staging and nowhere else, and take it off the day staging
holds anything real.

The shape is chosen so that everything built so far can actually be exercised:
three employers, a reporting chain deep enough to have a middle, one person
split across two entities, a handful of deliberate data-quality faults, and a
change request already waiting for HR to decide.
"""

import datetime as dt
import os
import secrets
from decimal import Decimal

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import Q

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.models import AccessLog, AccessRevocation, EntityMembership, User
from peopleos.apps.assets import services as asset_services
from peopleos.apps.assets.choices import AssetCategory, Condition
from peopleos.apps.assets.models import Asset, AssetIssue
from peopleos.apps.compliance.models import (
    Acknowledgement,
    Breach,
    BreachNote,
    ObligationInstance,
    SubjectAccessRequest,
)
from peopleos.apps.core.models import Department, Entity
from peopleos.apps.documents.models import Document, DocumentType, ExpiryAlert
from peopleos.apps.leave.models import ApprovalDelegation, LeaveLedgerEntry, LeaveRequest
from peopleos.apps.lifecycle.choices import Assignee, ItemAction, LifecycleEvent
from peopleos.apps.lifecycle.models import (
    Checklist,
    ExitInterview,
    Probation,
    ProbationDecision,
    TaskTemplate,
    TaskTemplateItem,
)
from peopleos.apps.people import services
from peopleos.apps.people.choices import ContractType
from peopleos.apps.people.models import (
    Assignment,
    BankAccount,
    ContactDetail,
    Employment,
    NextOfKin,
    Person,
    ProfileChangeRequest,
    SalaryRecord,
    StatutoryIdentity,
)
from peopleos.lib.models import ProjectBaseModel

TODAY = dt.date.today()


def _password(given: str | None) -> str:
    """--password, else DEMO_PASSWORD, else one generated here and printed.

    Deliberately not a constant in this file. A password committed to a
    repository is a password, whatever the comment next to it says, and it
    would be the first thing anyone tried against staging.
    """
    return given or os.environ.get("DEMO_PASSWORD") or f"demo-{secrets.token_urlsafe(9)}"


def _years_ago(years: int, months: int = 0) -> dt.date:
    return TODAY - dt.timedelta(days=years * 365 + months * 30)


class Command(BaseCommand):
    help = "Seed a demonstration register. Local only. Pass --reset to clear people and demo users first."

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument(
            "--password",
            help="Password for every demo account. Defaults to $DEMO_PASSWORD, or one generated and printed.",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete every person and every @demo.test user before seeding.",
        )

    def handle(self, *args, **options) -> None:  # type: ignore[no-untyped-def]
        self._check_this_environment_is_disposable()

        password = _password(options.get("password"))

        with transaction.atomic():
            if options["reset"]:
                self._reset()
            entities, departments = self._reference_data()
            people = self._people(entities, departments)
            self._users(people, entities, password)
            self._change_requests(people)
            self._configuration(entities, people)

        self._report(password)

    # -- setup ----------------------------------------------------------------

    def _check_this_environment_is_disposable(self) -> None:
        """DEBUG means a developer's machine. Anywhere else has to say so aloud.

        Staging needs demo data or nobody can be asked to test anything, so this
        is not a flat refusal - but it is a deliberate act with a name attached,
        visible in the environment listing, rather than something that happens
        because a command was run in the wrong shell.
        """
        if settings.DEBUG:
            return
        if not os.environ.get("ALLOW_DEMO_SEED"):
            raise CommandError(
                "seed_demo refuses to run with DEBUG off unless ALLOW_DEMO_SEED is set. "
                "It creates accounts that share one password. Set that variable on "
                "staging only, and never anywhere holding real staff records."
            )

        host = connection.settings_dict.get("HOST") or "(local socket)"
        name = connection.settings_dict.get("NAME")
        self.stdout.write(
            self.style.WARNING(
                f"DEBUG is off. Seeding demo accounts into {name} on {host} because "
                f"ALLOW_DEMO_SEED is set. Every account below shares one password."
            )
        )

    def _reset(self) -> None:
        """Ordered so that protected foreign keys go last.

        This is the one place in the codebase that deletes business records.
        Everywhere else they are superseded, never removed - see CLAUDE.md - and
        the models are built to refuse it. A local demo database is the
        exception, which is why the DEBUG check above is not negotiable.
        """
        # Captured before the people go, because the link lives on Person.
        # Anybody given a login during a demo run is part of the demo world and
        # has to go with it - otherwise a reviewer who follows the walkthrough
        # leaves an account behind every time they run it, and the next reset
        # trips over their invitation.
        demo_logins = set(Person.objects.exclude(user=None).values_list("user_id", flat=True))

        self._clear_records_about_people()
        ProfileChangeRequest.objects.all().delete()
        # Salary records supersede one another through a protected foreign key,
        # so the chain has to be broken before any of them will go.
        SalaryRecord.objects.update(superseded_by=None)
        SalaryRecord.objects.all().delete()
        Assignment.objects.all().delete()
        Employment.objects.all().delete()
        for model in (StatutoryIdentity, BankAccount, ContactDetail, NextOfKin):
            model.objects.all().delete()
        EntityMembership.objects.all().delete()
        Person.objects.all().delete()
        # The access log holds a protected reference to whoever did the reading,
        # which is the point of it - a log that can lose its actor is not a log.
        # It also means demo users cannot be removed until their entries are, so
        # a local reset clears both. Nothing outside this command may do that.
        AccessLog.objects.all().delete()
        self._release_audit_references()
        User.objects.filter(Q(email__endswith="@demo.test") | Q(pk__in=demo_logins)).delete()
        self.stdout.write(self.style.WARNING("Cleared people, demo users and everything hanging off them."))

    def _clear_records_about_people(self) -> None:
        """Everything a reviewer creates while driving the thing.

        A reset that only removes what the seeder made works exactly once. The
        second run trips over a document somebody filed, a laptop somebody
        issued or a checklist somebody started - all of which hold a protected
        reference to a ``Person`` - and the reviewer is left with a half-cleared
        database and a stack trace.

        Ordered by what points at what. Written as a list rather than as
        ``all_models`` because the order is the whole content: get it wrong and
        the failure is a ``ProtectedError`` naming a model, which is a poor way
        to learn your own schema.

        Configuration is deliberately **not** cleared. Document types and task
        templates are HR's, not the seeder's, and a reviewer who spent the
        session correcting them should not lose that to a reset.
        """
        # Alerts first: they carry a generic reference to whatever they warn
        # about, so nothing else can be removed while one points at it.
        ExpiryAlert.objects.all().delete()

        # Lifecycle. Decisions point at probations and at documents, so they go
        # before either. Standards and checklist items cascade.
        ProbationDecision.objects.all().delete()
        Probation.objects.all().delete()
        ExitInterview.objects.all().delete()
        Checklist.objects.all().delete()

        # Equipment. The issues hold the person; the assets hold nothing that
        # matters here and are re-created by the next seed.
        AssetIssue.objects.all().delete()
        Asset.objects.all().delete()

        # Documents supersede one another through a protected one-to-one, so
        # the chain has to be broken before any of them will go - the same
        # shape as SalaryRecord below.
        Document.objects.update(superseded_by=None)
        Document.objects.all().delete()

        # Leave.
        LeaveRequest.objects.all().delete()
        LeaveLedgerEntry.objects.all().delete()
        ApprovalDelegation.objects.all().delete()

        # Compliance. Notes before breaches (BreachNote → Breach), then
        # acknowledgements, then subject access requests (both → Person).
        BreachNote.objects.all().delete()
        Breach.objects.all().delete()
        Acknowledgement.objects.all().delete()
        SubjectAccessRequest.objects.all().delete()
        ObligationInstance.objects.update(owner=None)

        # Access withdrawn during a review. The account it names goes later.
        AccessRevocation.objects.all().delete()

    def _release_audit_references(self) -> None:
        """Let go of created_user and modified_user so the demo users can go.

        Every model inheriting ProjectBaseModel carries those two as PROTECT
        foreign keys, so a user cannot be removed while any row they ever
        touched still points at them. That is the right behaviour everywhere
        else - an audit trail that can lose its actor is not one - and it means
        a reset has to release them first.

        Listing the tables that block it by hand has already gone wrong twice:
        the access log first, then Invitation the moment Step 2.7 introduced
        one. Asking Django which models inherit the base is the only version
        that is still correct when the next model arrives, and there will be a
        next model.
        """
        for model in apps.get_models():
            if not issubclass(model, ProjectBaseModel):
                continue
            model._base_manager.update(created_user=None, modified_user=None)

    def _reference_data(self) -> tuple[dict, dict]:
        entities = {e.code: e for e in Entity.objects.all()}
        missing = {"CISD", "GX", "SW"} - set(entities)
        if missing:
            raise CommandError(f"Run migrate first - these entities are seeded by a data migration: {missing}")
        departments = {d.name: d for d in Department.objects.all()}
        return entities, departments

    # -- the register ---------------------------------------------------------

    def _person(self, name, entity, department, entities, departments, *, reports_to=None, salary=4_800_000, **kw):
        """One person, employed, assigned and paid, in the ordinary case."""
        person = Person.objects.create(legal_name=name, preferred_name=kw.pop("preferred_name", ""))
        services.start_employment(
            person=person,
            employer=entities[entity],
            contract_type=kw.pop("contract_type", ContractType.FULL_TIME),
            start_date=kw.pop("start_date", _years_ago(2)),
            probation_end_date=kw.pop("probation_end_date", None),
            annual_gross=Decimal(salary),
        )
        allocations = kw.pop("allocations", None) or [
            {
                "entity": entities[entity],
                "percentage": 100,
                "department": departments[department],
                "reports_to": reports_to,
            }
        ]
        if kw.pop("assign", True):
            services.set_assignments(person=person, allocations=allocations, effective_from=_years_ago(2))
        ContactDetail.objects.create(
            person=person,
            personal_email=f"{name.split()[0].lower()}@personal.example",
            phone="+2348030000000",
            residential_address="12 Demo Close, Abuja",
        )
        NextOfKin.objects.create(
            person=person, full_name="Kin Of " + name.split()[0], relationship="Sibling", phone="+2348030000001"
        )
        return person

    def _people(self, entities, departments) -> dict:
        """A chart with a middle, and four deliberate faults for the report."""
        p = {}

        # The top of the chart. Nobody above them - a legitimate blank, and the
        # first row the data-quality report will show.
        p["director"] = self._person("Adaeze Okonkwo", "CISD", "Programs", entities, departments, salary=18_000_000)

        # A middle layer, so the org chart has depth to render.
        p["hr"] = self._person(
            "Halima Bello", "CISD", "Human Resources", entities, departments, reports_to=p["director"], salary=9_600_000
        )
        p["finance"] = self._person(
            "Chidi Nwachukwu",
            "CISD",
            "Finance & Admin",
            entities,
            departments,
            reports_to=p["director"],
            salary=9_600_000,
        )
        p["lead"] = self._person(
            "Tunde Falana", "CISD", "Technology", entities, departments, reports_to=p["director"], salary=12_000_000
        )

        # The team lead's direct reports. Six of them, which trips the
        # span-of-control rule on purpose - it is a real pattern here.
        for i, name in enumerate(
            ["Ngozi Achebe", "Femi Balogun", "Zainab Sule", "Emeka Obi", "Ruth Danjuma", "Segun Ayodele"]
        ):
            p[f"dev{i}"] = self._person(
                name, "CISD", "Technology", entities, departments, reports_to=p["lead"], salary=6_000_000 + i * 200_000
            )

        # The employee whose self-service we demonstrate.
        p["employee"] = self._person(
            "Amara Eze",
            "CISD",
            "Programs",
            entities,
            departments,
            reports_to=p["hr"],
            salary=5_400_000,
            probation_end_date=TODAY + dt.timedelta(days=21),
        )

        # A second entity, so entity scoping has something to hide.
        p["gx_lead"] = self._person(
            "Bisi Adewale", "GX", "Communications", entities, departments, reports_to=p["director"], salary=8_400_000
        )
        p["gx_staff"] = self._person(
            "Kelechi Umeh", "GX", "Communications", entities, departments, reports_to=p["gx_lead"], salary=4_800_000
        )

        # A third, and a reporting line that crosses an entity boundary -
        # legitimate here, but the report should surface it.
        p["sw_staff"] = self._person(
            "Fatima Yusuf", "SW", "Research & Data", entities, departments, reports_to=p["director"], salary=5_200_000
        )

        # Split across two entities. The case the importer could not handle
        # until PR #13, and the reason the allocation column exists.
        p["shared"] = self._person(
            "Ifeoma Nwosu",
            "CISD",
            "Operations",
            entities,
            departments,
            salary=7_200_000,
            allocations=[
                {
                    "entity": entities["CISD"],
                    "percentage": 60,
                    "department": departments["Operations"],
                    "reports_to": p["director"],
                },
                {
                    "entity": entities["SW"],
                    "percentage": 40,
                    "department": departments["Operations"],
                    "reports_to": p["director"],
                },
            ],
        )

        # Employed but never assigned anywhere. Invisible on the org chart,
        # which is exactly the kind of thing that goes unnoticed for months.
        p["unassigned"] = self._person(
            "Yakubu Musa", "SW", "Programs", entities, departments, salary=4_200_000, assign=False
        )

        return p

    # -- who can sign in ------------------------------------------------------

    def _users(self, people, entities, password: str) -> None:
        plan = [
            ("employee@demo.test", roles.EMPLOYEE, people["employee"], ["CISD"]),
            # One of the team lead's own reports, with a login. Without this the
            # team lead role cannot be tested at all: nobody they manage can
            # book leave, so their approval queue is permanently empty and the
            # one thing the role exists to do is unreachable.
            ("reports.to.lead@demo.test", roles.EMPLOYEE, people["dev0"], ["CISD"]),
            ("lead@demo.test", roles.TEAM_LEAD, people["lead"], ["CISD"]),
            ("hr@demo.test", roles.HR, people["hr"], []),
            ("finance@demo.test", roles.FINANCE, people["finance"], []),
            ("director@demo.test", roles.EXECUTIVE_DIRECTOR, people["director"], []),
        ]
        for email, role, person, entity_codes in plan:
            user = User.objects.create_user(email=email, full_name=person.legal_name, password=password)
            user.assign_role(role)
            for code in entity_codes:
                EntityMembership.objects.create(user=user, entity=entities[code])
            person.user = user
            person.save(update_fields=["user"])

        # Signed in, but holding nothing. Every page must refuse this account.
        User.objects.create_user(email="norole@demo.test", full_name="Sam Norole", password=password)

        # And an administrator, for the Django admin only.
        User.objects.create_superuser(email="admin@demo.test", full_name="Demo Admin", password=password)

    def _change_requests(self, people) -> None:
        """One queue with something already in it, so approval can be demonstrated."""
        employee = people["employee"]
        services.request_profile_changes(
            person=employee,
            requested_by=employee.user,
            instance=employee.contact_detail,
            changes={"phone": "+2348079999999", "residential_address": "44 New Street, Wuse II, Abuja"},
        )

    # -- configuration HR would normally write itself -------------------------

    def _configuration(self, entities, people) -> None:
        """Document types, checklists and a few assets.

        **All of this is HR's to own**, and on a real instance HR writes it in
        the admin rather than receiving it from a seeder. It is here because a
        review needs something to drive: an empty template list means the
        reviewer spends the session creating configuration instead of finding
        out whether the thing works.

        So every template is named "(draft)" and every one of its steps is an
        action the *platform* performs - file this, issue that, take this back -
        rather than a statement about how the Group does things. Nothing here
        asserts a probation length, a leave entitlement, a retention period or a
        notice period, because those are answers nobody has given yet and a
        plausible-looking default is worse than a blank.
        """
        self._document_types()
        self._checklist_templates()
        self._assets(entities, people)

    def _document_types(self) -> dict:
        """The three the joining and leaving checklists point at.

        ``retention_years`` is deliberately left empty. How long a file is kept
        after somebody leaves is a legal question for HR, nothing deletes
        anything until Stage 6.4, and a number invented here would be read as an
        answer.
        """
        wanted = [
            ("Signed contract", "The executed contract of employment.", True),
            ("Confirmation letter", "Issued when a probation is decided.", False),
            ("Certificate of service", "Issued on leaving.", False),
        ]
        types = {}
        for name, description, mandatory in wanted:
            types[name], _created = DocumentType.objects.get_or_create(
                name=name,
                defaults={"description": description, "is_mandatory": mandatory, "is_active": True},
            )
        return types

    def _checklist_templates(self) -> None:
        """A joiner and a leaver, as drafts.

        The leaving list is the one the Stage 5 review turns on. Two of its
        steps cannot be ticked by hand at all - the equipment has to actually be
        back and the access actually gone - and the point of the review is for
        somebody other than the author to confirm that.
        """
        types = {t.name: t for t in DocumentType.objects.all()}

        joining, created = TaskTemplate.objects.get_or_create(
            name="Joining (draft)",
            defaults={
                "event": LifecycleEvent.JOINING,
                "description": "Placeholder. HR to replace with what actually happens in a joiner's first week.",
            },
        )
        if created:
            self._steps(
                joining,
                [
                    (1, "File the signed contract", Assignee.HR, -7, True, ItemAction.NONE, types["Signed contract"]),
                    (2, "Issue their login", Assignee.IT, 0, True, ItemAction.ISSUE_LOGIN, None),
                    (3, "Issue their equipment", Assignee.IT, 0, False, ItemAction.NONE, None),
                    (4, "First-week introduction", Assignee.LINE_MANAGER, 5, False, ItemAction.NONE, None),
                ],
            )

        leaving, created = TaskTemplate.objects.get_or_create(
            name="Leaving (draft)",
            defaults={
                "event": LifecycleEvent.LEAVING,
                "description": "Placeholder. HR to replace with what actually happens on exit.",
            },
        )
        if created:
            self._steps(
                leaving,
                [
                    (1, "Exit interview", Assignee.HR, -3, False, ItemAction.EXIT_INTERVIEW, None),
                    (2, "Get the equipment back", Assignee.IT, 0, True, ItemAction.RETURN_ASSETS, None),
                    (3, "Withdraw their access", Assignee.IT, 0, True, ItemAction.REVOKE_ACCESS, None),
                    (
                        4,
                        "Issue the certificate of service",
                        Assignee.HR,
                        7,
                        False,
                        ItemAction.NONE,
                        types["Certificate of service"],
                    ),
                ],
            )

    def _steps(self, template, rows) -> None:
        TaskTemplateItem.objects.bulk_create(
            [
                TaskTemplateItem(
                    template=template,
                    position=position,
                    title=title,
                    assignee=assignee,
                    due_after_days=due,
                    blocks_completion=blocking,
                    action=action,
                    document_type=document_type,
                )
                for position, title, assignee, due, blocking, action, document_type in rows
            ]
        )

    def _assets(self, entities, people) -> None:
        """Two machines, both out.

        Out on purpose: an empty asset register makes the leaving checklist
        close without ever demonstrating the thing it exists to demonstrate.
        """
        plan = [
            ("GS-LAP-0001", "MacBook Air 13", AssetCategory.LAPTOP, "CISD", people["employee"]),
            ("GS-PHN-0001", "Android handset", AssetCategory.PHONE, "SW", people["sw_staff"]),
        ]
        # Created rather than got-or-created: a reset clears the register, and
        # a run without one has already failed on the demo accounts long before
        # reaching this. A ``get_or_create`` here would only be a branch nothing
        # ever takes.
        for identifier, description, category, entity_code, holder in plan:
            asset = Asset.objects.create(
                identifier=identifier,
                entity=entities[entity_code],
                category=category,
                description=description,
                condition_when_registered=Condition.GOOD,
            )
            asset_services.issue(
                asset=asset, person=holder, condition=Condition.GOOD, on=TODAY - dt.timedelta(days=200)
            )

    # -- what to do with it ---------------------------------------------------

    def _report(self, password: str) -> None:
        write = self.stdout.write
        write("")
        write(self.style.MIGRATE_HEADING("Demo register ready"))
        write(
            f"  {Person.objects.count()} people, {Employment.objects.count()} employments, "
            f"{Assignment.objects.count()} assignments, "
            f"{ProfileChangeRequest.objects.filter(status='PENDING').count()} change request pending"
        )
        write("")
        write(self.style.MIGRATE_LABEL("Sign in at /accounts/login/ - every password is the same"))
        write(f"  password: {password}")
        write("")
        for email, note in [
            ("director@demo.test", "Executive Director - the whole group"),
            ("hr@demo.test", "HR - the register, approvals, data quality"),
            ("finance@demo.test", "Finance - pay and bank details, no personal files"),
            ("lead@demo.test", "Team lead - six direct reports, nobody else"),
            ("employee@demo.test", "Employee - their own record only"),
            ("reports.to.lead@demo.test", "Employee who reports to the team lead, so approvals can be tested"),
            ("norole@demo.test", "No role at all - every page should refuse this one"),
            ("admin@demo.test", "Superuser, for /admin/"),
        ]:
            write(f"  {email:28} {note}")
        write("")
