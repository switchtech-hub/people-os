# ADR-0011 — Who approves leave

**Status:** Proposed · **Date:** 2026-09-18

## Context

Leave has to be approved by somebody, and the register makes that less obvious
than it sounds.

**Somebody split across two entities reports to two line managers.** A person
assigned 60/40 has a reporting line in each, and the whole register is built
around shared-service people existing — the roster import was rewritten in Step
2.5a precisely because the first version could not hold one. Either manager can
see them on the org chart. Neither is obviously the one answerable for their
holiday.

**Some people have no line manager at all.** The Executive Director has nobody
above him, and on the current data one person sits at the top of the chart with
no reporting line recorded. A workflow that routes to "your manager" has nothing
to route to.

**The approver is the person most likely to be away.** The commonest reason a
request sits unanswered for a week is that the person who should answer it is
themselves on leave.

## Decision

**Interim, and open to Phibi and Funso.** Step 4.4 implements the arrangement
below because a workflow needs one to exist at all; none of it is settled.

- **Any current line manager may approve.** For somebody split across two
  entities that means either of them, and the first to answer decides. The
  alternative — requiring both — turns one person's holiday into a quorum, and
  the alternative to that is picking an entity as "the" employer for leave, which
  is a fact about the Group nobody has stated.
- **HR may approve anything.** Not as a normal route, but because somebody has to
  be able to unstick a request when a manager is unreachable.
- **A delegate may approve while the delegation is in force.** A manager going
  away nominates somebody for a period, and requests route to them as well. This
  is the one part of this ADR that is not provisional: it is needed whatever the
  answer to the rest.
- **Nobody approves their own leave**, including HR and including a delegate who
  happens to be the requester. The check is on the person, not the role.
- **Somebody with no approver at all cannot submit**, and is told to speak to HR
  rather than being left with a request nothing will ever pick up.

## What is not settled, and should be

- **Whose approval counts for a split person.** Either, both, or one entity owns
  them for this purpose. Step 3.3's expiry alerts already write to *both*
  managers, which is right for a warning and is not an answer for an approval.
- **Who approves the Executive Director's leave.** Today: HR, by the rule above.
  That may be right, or it may be the board, or it may be nobody and he simply
  records it. It is question seven of the nine sent to Phibi this week.
- **Whether a manager may approve their own reports' leave while themselves on
  leave.** Currently yes, because being on leave does not remove the permission.

## Consequences

The routing rules live in one function, `leave/approval.py::approvers_for`, so
that changing any of the above is a change in one place with its own tests.
Nothing else in the workflow knows how an approver was arrived at.

If the answer turns out to be "both managers must approve", that is a model
change rather than a rule change — a single decision field becomes a set — and
it is the one answer that would cost real work to adopt late. Worth asking first.
