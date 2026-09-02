# ADR-0002 — Person / Employment / Assignment, and the entity flag

**Status:** Accepted · **Date:** 2026-09-02

## Context

The v0.3 prototype held three arrays of staff, one per entity. A person working across
two entities existed as two unlinked copies, and the "split-service" action literally
duplicated the record. Four people on the current roster straddle entities.

Separately, an open business question remains with the Executive Director: are CISD, GX
Media House and Switch three registered employers, or one employer with three trading
identities? Development cannot wait for that answer.

## Decision

Three concepts, not one:

- **Person** — one row per human, for life. Identity, contact and statutory data.
- **Employment** — the legal relationship with an employer. Several over a lifetime.
- **Assignment** — where the work goes. Several concurrently, each with an allocation percentage.

`Entity` carries `is_legal_employer`. `Employment.employer` points only at flagged
entities; `Assignment.entity` points at any. No application code branches on how many
employers there are.

## Consequences

- The open structural question changes seed data, not code. Either answer is one data
  migration.
- Cost allocation across entities becomes expressible, which the prototype could not do.
- Slightly more complex than a single `Employee` table — justified by the fact that a
  quarter of the current roster cannot be represented without it.
- Every query about "who works here" must be explicit about which of the three layers it
  means. Service functions in `apps/people/services.py` exist so that this is decided
  once rather than in each view.
