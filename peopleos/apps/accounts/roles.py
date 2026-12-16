"""The five roles, as data.

This module is the specification of who may do what. Adding a role is an entry
in ``ROLE_PERMISSIONS``; adding a capability to a role is a string in a tuple.
Neither should ever require a change to a view.

Two things are deliberately separate and are easy to confuse:

* **Role** answers *what kind of user is this* — may they, in principle, view a
  person record at all. Implemented as Django groups holding model permissions.
* **Scope** answers *which rows* — whose records, in which entities. That is
  ``User.accessible_entity_ids()`` and the ``visible_to()`` managers.

A user needs both. Holding ``view_person`` does not mean holding it for
everybody, and this is the distinction most HR systems get wrong.
"""

from __future__ import annotations

from django.contrib.auth.models import Group, Permission

EMPLOYEE = "EMPLOYEE"
TEAM_LEAD = "TEAM_LEAD"
HR = "HR"
FINANCE = "FINANCE"
EXECUTIVE_DIRECTOR = "EXECUTIVE_DIRECTOR"

ALL_ROLES: tuple[str, ...] = (EMPLOYEE, TEAM_LEAD, HR, FINANCE, EXECUTIVE_DIRECTOR)

#: Roles whose remit is the whole group rather than particular entities.
#: Everyone else sees only the entities they are a member of.
GROUP_WIDE_ROLES = frozenset({HR, FINANCE, EXECUTIVE_DIRECTOR})

#: role -> the permissions it holds, as "app_label.codename".
#:
#: Nobody holds add/change on Entity. Creating or renaming an employer is a
#: board-level fact, not an HR task; it goes through a migration so it leaves a
#: reviewable trail.
ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    EMPLOYEE: (
        "accounts.access_application",
        # Asking for leave and seeing their own requests. Deciding one is
        # change_leaverequest, which they do not hold.
        "leave.view_leaverequest",
        "leave.add_leaverequest",
        "leave.view_leavetype",
        "leave.view_leaveledgerentry",
        # Their own steps when they join or leave. Whose checklist they can
        # see at all is scope, and narrows to themselves.
        "lifecycle.view_checklist",
        "lifecycle.view_checklistitem",
        "lifecycle.change_checklistitem",
        # Their own documents, and nobody else's - scope sees to that. Somebody
        # should be able to fetch their own contract without asking HR for it.
        "documents.view_document",
        # Scope narrows every one of these to the employee's own record, so
        # holding them is not the same as being able to read anyone else's.
        "people.view_person",
        "people.view_contactdetail",
        "people.view_nextofkin",
        "people.view_statutoryidentity",
        # Their own contract type and dates. Not view_salaryrecord: seeing your
        # own pay belongs with payslips in Stage 9, not on the staff record.
        "people.view_employment",
        "people.view_assignment",
        # Everyone may ask to change their own contact details. Approving
        # them is change_profilechangerequest, which only HR holds.
        "people.add_profilechangerequest",
        "people.view_profilechangerequest",
        # The handbook. A policy nobody may read is not a policy, and the
        # fair-hearing point the whole stage rests on starts with the rule
        # having been available before somebody broke it.
        "compliance.view_policy",
        # Acknowledging is something you do for yourself. Scope narrows the
        # reading half to their own record.
        "compliance.view_acknowledgement",
        "compliance.add_acknowledgement",
        # Their own payslips. Scope narrows to the employee's own person
        # record so holding view_payslip is not access to everyone's pay.
        "pay.view_payslip",
    ),
    TEAM_LEAD: (
        "accounts.access_application",
        # A team lead decides their reports' leave. Whether they may decide a
        # particular request is scope, not this - see approval.may_decide.
        "leave.view_leaverequest",
        "leave.add_leaverequest",
        "leave.change_leaverequest",
        "leave.view_leavetype",
        "leave.view_leaveledgerentry",
        "lifecycle.view_checklist",
        "lifecycle.view_checklistitem",
        "lifecycle.change_checklistitem",
        # A probation decision is the line manager's to make, and the expiry
        # alerts already write to them. Reading it is theirs; recording the
        # decision is HR's until somebody says otherwise - see ADR-0012.
        "lifecycle.view_probation",
        "compliance.view_policy",
        # Whether their own team has acknowledged the rules they will be held
        # to. Scope narrows it to their reports.
        "compliance.view_acknowledgement",
        "compliance.add_acknowledgement",
        # What their own team is holding, so a manager chasing a laptop does not
        # have to ask HR. Reading only: issuing and taking back are HR's.
        "assets.view_asset",
        "assets.view_assetissue",
        "core.view_department",
        "core.view_location",
        # Name, role and department for their own team. Deliberately no contact,
        # statutory or bank permission: a team lead sees who someone is, not
        # their national identity number or where their salary is paid.
        "people.view_person",
        # Contract type and dates for their own team. Deliberately NOT
        # view_salaryrecord: a team lead never sees what anyone is paid.
        "people.view_employment",
        "people.view_assignment",
        # Everyone may ask to change their own contact details. Approving
        # them is change_profilechangerequest, which only HR holds.
        "people.add_profilechangerequest",
        "people.view_profilechangerequest",
    ),
    HR: (
        "accounts.access_application",
        "accounts.view_accesslog",
        "accounts.view_user",
        "accounts.add_user",
        "accounts.change_user",
        "core.view_entity",
        "core.view_department",
        "core.add_department",
        "core.change_department",
        "core.view_location",
        "core.add_location",
        "core.change_location",
        "people.view_person",
        "people.add_person",
        "people.change_person",
        "people.view_statutoryidentity",
        "people.add_statutoryidentity",
        "people.change_statutoryidentity",
        "people.view_bankaccount",
        "people.add_bankaccount",
        "people.change_bankaccount",
        "people.view_contactdetail",
        "people.add_contactdetail",
        "people.change_contactdetail",
        "people.view_nextofkin",
        "people.add_nextofkin",
        "people.change_nextofkin",
        # The vault. HR files documents and is warned when they expire; who else
        # may see one is Step 3.4's question, not settled here.
        "documents.view_documenttype",
        "documents.view_document",
        "documents.add_document",
        "documents.change_document",
        # What is coming up across the Group, by name. Separate from
        # view_document, which an employee holds for their own file.
        "documents.view_expiryalert",
        # HR sees the queue and can unstick a request when a manager is
        # unreachable - ADR-0011.
        "leave.view_leaverequest",
        "leave.add_leaverequest",
        "leave.change_leaverequest",
        "leave.view_leavetype",
        "leave.view_leaveledgerentry",
        "lifecycle.view_checklist",
        "lifecycle.view_checklistitem",
        "lifecycle.change_checklistitem",
        "leave.view_approvaldelegation",
        "lifecycle.view_tasktemplate",
        "lifecycle.add_checklist",
        "lifecycle.change_checklist",
        # Probation. Recording a decision is add_probationdecision; there is no
        # change or delete of one, because an append-only record is the point.
        "lifecycle.view_probation",
        "lifecycle.add_probation",
        "lifecycle.change_probation",
        "lifecycle.add_probationstandard",
        "lifecycle.view_probationstandard",
        "lifecycle.add_probationdecision",
        "lifecycle.view_probationdecision",
        # Offboarding. change_user is what withdrawing access needs, and it is
        # deliberately the same permission that would let HR edit an account:
        # taking somebody's access away is not a lesser act than changing it.
        "lifecycle.add_exitinterview",
        "lifecycle.view_exitinterview",
        "accounts.change_user",
        "accounts.view_accessrevocation",
        # The asset register. There is no technology role yet - Assignee.IT
        # falls to HR - so HR holds all of it. When one exists, these move.
        "assets.view_asset",
        "assets.add_asset",
        "assets.change_asset",
        "assets.view_assetissue",
        "assets.add_assetissue",
        "assets.change_assetissue",
        # The handbook. HR owns it: writing a policy down and putting a version
        # in force are the same act, so they go together.
        "compliance.view_policy",
        "compliance.add_policy",
        "compliance.change_policy",
        "compliance.view_policyversion",
        "compliance.add_policyversion",
        "compliance.view_acknowledgement",
        "compliance.add_acknowledgement",
        # Distinct from add_acknowledgement. Writing down that a colleague
        # agreed to something is a different act from agreeing yourself.
        "compliance.record_acknowledgement_for_others",
        # The statutory register. Finance files most of these and HR keeps the
        # register; both need it, and who actually files each one per entity is
        # still Victory's to say.
        "compliance.view_statutoryobligation",
        "compliance.view_obligationinstance",
        "compliance.change_obligationinstance",
        # The retention schedule. Reading it is one thing; the answers in it
        # are legal judgements, so recording one is a separate grant that the
        # Executive Director deliberately does not hold.
        "compliance.view_retentionrule",
        "compliance.change_retentionrule",
        # Requests for a copy of somebody's record. Producing the export is
        # reading the whole register about one person, so it stays with HR.
        "compliance.view_subjectaccessrequest",
        "compliance.add_subjectaccessrequest",
        "compliance.change_subjectaccessrequest",
        # The breach register. HR and the Executive Director only - not
        # Finance, not team leads.
        "compliance.view_breach",
        "compliance.add_breach",
        "compliance.change_breach",
        "compliance.view_breachnote",
        "compliance.add_breachnote",
        "leave.add_approvaldelegation",
        "people.view_employment",
        "people.add_employment",
        "people.change_employment",
        "people.view_salaryrecord",
        "people.add_salaryrecord",
        "people.change_salaryrecord",
        "people.view_assignment",
        "people.add_assignment",
        "people.change_assignment",
        "people.view_dataquality",
        "people.add_profilechangerequest",
        "people.view_profilechangerequest",
        "people.change_profilechangerequest",
        # Payroll — HR creates, calculates, reviews, exports. The full run
        # lifecycle is HR's to drive; Finance approves and disburses.
        "pay.view_payrollrun",
        "pay.add_payrollrun",
        "pay.change_payrollrun",
        "pay.view_payslip",
        "pay.view_auditexport",
    ),
    FINANCE: (
        "accounts.access_application",
        "core.view_entity",
        # Their own record, like anybody else who signs in. Being the Finance
        # Officer does not stop you being an employee with a phone number and a
        # next of kin, and a role that cannot open its own record is a role
        # nobody can use.
        #
        # These are safe only because FINANCE's scope is itself: see
        # PersonQuerySet.visible_to. If that ever widens, these four lines hand
        # Finance everybody's personal file, which is precisely what the role is
        # meant not to have. test_finance_scope_is_itself_and_must_stay_that_way
        # fails if anyone tries.
        "people.view_person",
        "people.view_contactdetail",
        "people.view_nextofkin",
        "people.view_statutoryidentity",
        # Employment and pay, which are Finance's business. Still no route into
        # anyone else's file: the only way to a salary today runs through the
        # personal record, and Finance's scope stops at itself. Pay arrives
        # properly in Stage 9 as a payroll view - a name and a figure, not a
        # record.
        "people.view_employment",
        "people.view_salaryrecord",
        "people.view_assignment",
        # Everyone may ask to change their own contact details. Approving
        # them is change_profilechangerequest, which only HR holds.
        "people.add_profilechangerequest",
        "people.view_profilechangerequest",
        # Leave: the Finance Officer is an employee too, and a role that cannot
        # book leave is a role nobody can use. Scope narrows these to their own.
        "leave.view_leaverequest",
        "leave.add_leaverequest",
        "leave.view_leavetype",
        "leave.view_leaveledgerentry",
        # Their own contract, same as any employee. Scope narrows to themselves.
        "documents.view_document",
        "lifecycle.view_checklist",
        "lifecycle.view_checklistitem",
        "lifecycle.change_checklistitem",
        "compliance.view_policy",
        "compliance.view_acknowledgement",
        "compliance.add_acknowledgement",
        # Remittances are Finance's business even while the register is HR's.
        "compliance.view_statutoryobligation",
        "compliance.view_obligationinstance",
        "compliance.change_obligationinstance",
        # Payroll — Finance approves, disburses, and exports alongside HR.
        "pay.view_payrollrun",
        "pay.add_payrollrun",
        "pay.change_payrollrun",
        "pay.view_payslip",
        "pay.view_auditexport",
    ),
    EXECUTIVE_DIRECTOR: (
        "accounts.access_application",
        # Sees what is coming up across the Group. Reading the documents
        # themselves is not part of the remit.
        "documents.view_expiryalert",
        "accounts.view_accesslog",
        "core.view_entity",
        "core.view_department",
        "core.view_location",
        "people.view_person",
        "people.view_contactdetail",
        "people.view_employment",
        "people.view_salaryrecord",
        "people.view_assignment",
        "people.view_dataquality",
        "people.add_profilechangerequest",
        "people.view_profilechangerequest",
        # Leave: the ED is an employee too. Scope narrows these to their own.
        "leave.view_leaverequest",
        "leave.add_leaverequest",
        "leave.view_leavetype",
        "leave.view_leaveledgerentry",
        # Checklists: the ED is an employee too, and a role that cannot tick
        # its own onboarding steps is a role nobody can use. Scope narrows
        # these because the ED's Person-level scope is group-wide, but the
        # checklist item's assigned_to filter limits it to their own steps.
        "lifecycle.view_checklist",
        "lifecycle.view_checklistitem",
        "lifecycle.change_checklistitem",
        "compliance.view_policy",
        "compliance.view_acknowledgement",
        "compliance.add_acknowledgement",
        # Oversight, and nothing to change. The same shape the role takes
        # everywhere else.
        "compliance.view_statutoryobligation",
        "compliance.view_obligationinstance",
        "compliance.view_retentionrule",
        # Reads the breach register and changes nothing on it, the same shape
        # the role takes everywhere else.
        "compliance.view_breach",
        "compliance.view_breachnote",
        # Payroll oversight — view only, the same shape the role takes
        # everywhere else.
        "pay.view_payrollrun",
        "pay.view_payslip",
        "pay.view_auditexport",
    ),
}


class UnknownPermissionError(RuntimeError):
    """A role names a permission that does not exist."""


def create_or_modify_group_by_name(group_name: str, permissions: tuple[str, ...]) -> Group:
    """Create the group if needed and set its permissions to exactly ``permissions``.

    Sets rather than adds, so removing a permission from the table actually
    removes it from the group on the next sync.
    """
    group, _ = Group.objects.get_or_create(name=group_name)
    resolved = []
    missing = []
    for entry in permissions:
        app_label, codename = entry.split(".", 1)
        permission = Permission.objects.filter(content_type__app_label=app_label, codename=codename).first()
        if permission is None:
            missing.append(entry)
        else:
            resolved.append(permission)
    if missing:
        raise UnknownPermissionError(
            f"{group_name} names permissions that do not exist: {', '.join(sorted(missing))}. "
            f"Either the model has not been built yet, or the entry is a typo."
        )
    group.permissions.set(resolved)
    return group


def sync_roles(*, allow_missing: bool = False) -> dict[str, int]:
    """Make the groups in the database match ``ROLE_PERMISSIONS``.

    Idempotent: running it twice changes nothing the second time. Called from a
    ``post_migrate`` receiver, so a deploy or a fresh database always ends up
    with the roles the table describes.
    """
    report: dict[str, int] = {}
    for role, permissions in ROLE_PERMISSIONS.items():
        try:
            group = create_or_modify_group_by_name(role, permissions)
        except UnknownPermissionError:
            if not allow_missing:
                raise
            continue
        report[role] = group.permissions.count()
    return report
