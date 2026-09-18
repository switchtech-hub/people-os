# ADR-0010 — What runs the scheduled work

**Status:** Proposed · **Date:** 2026-09-18

## Context

Step 3.2 adds `send_expiry_alerts`, the first thing in People OS that has to happen
without anybody opening a page. Nothing in the stack runs anything on a schedule. It
will not be the last: Stage 3.3 puts contract ends and probation ends through the same
command, and Stage 4 brings leave accrual.

The command is written so this decision is cheap. It takes no arguments, holds no state
of its own, and is safe to run every hour or twice in a minute — what has already been
recorded is not sent again, and a unique constraint refuses a second warning at the same
threshold even if two runs overlap. Whatever calls it needs no coordination and no
locking.

## The options

**Railway's own cron.** A schedule on the service, running the command in the deployed
image. No new dependency, no new service, nothing to keep patched. The limitation is
visibility: a cron that stops running is silent, and the failure mode of this particular
command is that nobody hears about an expiry — which looks identical to there being
nothing to report.

**A task queue — Celery, or django-q.** Retries, a result backend, a dashboard. It also
means a broker, a worker process, and a second thing that can be down. For one command
running once an hour against twenty-six people, that is a great deal of machinery to
own.

**An external scheduler** calling a protected endpoint. Independent of the platform, and
visible when it stops, at the price of an endpoint that must be authenticated properly
— an unauthenticated one is a way to make the system send mail on demand.

## Decision

**Not settled. Funso's, before Stage 4 — which is when scheduled work stops being a
convenience and starts being how leave balances are correct.**

For Stage 3 the recommendation is the platform's own cron, hourly, with one addition:
something has to notice when it stops. A run that finds nothing to do and a scheduler
that is not running produce the same silence, and the difference only becomes visible on
the day somebody needed the warning.

The cheapest form of that is a heartbeat — the command records that it ran, and anything
that can read the database can then answer "when did this last run". That is not built
here, because it is worth building once for every scheduled thing rather than once for
this one.

## Consequences

Until a scheduler is configured, **`send_expiry_alerts` does not run, and no expiry
warning is ever sent.** Everything in Step 3.2 is correct and inert. That is worth
saying plainly, because a table full of alert rows that never appear is indistinguishable
from a quiet month.
