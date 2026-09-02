# ADR-0002 — Person / Employment / Assignment, and the entity flag

**Status:** Accepted · **Date:** 2026-09-02 · **Open question resolved:** 2026-09-02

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

## Resolution of the open question

Answered the same day the ADR was written. **Three legal employers**: CISD, GX Media
House and Switch are separately CAC-registered, and Finance has now registered all three
with FCT-IRS. From the 2026 tax year PAYE is remitted under the employing entity; 2025
and earlier went entirely under CISD.

Seed `is_legal_employer=True` on those three and `False` on Greenswitch Group. The flag
stays in the model — it cost nothing, it let the build start before the answer arrived,
and it is what a future restructuring will turn.

## Consequences

- The structural question changed seed data, not code. Exactly as intended.
- Three sets of statutory obligations rather than one: three PAYE registrations, three
  pension employer codes, three NHF/NSITF/ITF streams. Stage 6.3's register is
  per-entity.
- Cross-entity assignment now implies an intercompany recharge. That is a finance
  policy, not a platform feature, but `Assignment` percentages are what it is calculated
  from.
- Cost allocation across entities becomes expressible, which the prototype could not do.
- Slightly more complex than a single `Employee` table — justified by the fact that a
  quarter of the current roster cannot be represented without it.
- Every query about "who works here" must be explicit about which of the three layers it
  means. Service functions in `apps/people/services.py` exist so that this is decided
  once rather than in each view.
