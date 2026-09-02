# ADR-0007 — Anonymous disclosure, separate from grievance

**Status:** Proposed — needs a decision from the Executive Director before Stage 7.5
**Date:** 2026-09-02

## Context

The Executive Director asked for "an anonymous platform for grievance registration"
alongside the case management the Industrial Court requires.

The concept is right. The word "anonymous" carries three problems that have to be
settled before anything is built, because getting them wrong is worse than not offering
the channel at all.

**One. At twenty-six people, anonymity by name is not anonymity.** A grievance that
describes an incident identifies its author by content, whoever's name is on it. Six
people work in GX and all report to the same lead. Promising anonymity we cannot deliver
is a worse outcome than promising confidentiality we can.

**Two. An anonymous allegation cannot by itself support discipline.** Everything else in
Stage 7 exists because the NICN requires a written query, a panel, and a genuine
opportunity for the accused to respond to specific allegations. An anonymous report can
legitimately *trigger an investigation*; it cannot be the evidence the investigation
relies on. If the two are built as one feature, the platform will invite people to use
an un-actionable route for a complaint that needed the actionable one.

**Three. Anonymous is a technical property, not a setting.** It means the system is
*unable* to identify the reporter — not that it chooses not to display them. A user
foreign key, a session id, an IP address, an access-log row, or a timestamp precise
enough to correlate with a login all defeat it. Anything short of that is confidential,
and should be called confidential.

## Decision (proposed)

Build **two distinct routes**, named honestly, not one route with a checkbox.

**Route A — Grievance, named and confidential.** The employee identifies themselves. HR
sees the name; nobody else does without the employee's agreement. Full case timeline,
panel, decision, appeal. This is the route that can actually resolve a complaint, and
the interface should say so.

**Route B — Anonymous disclosure.** For reporting wrongdoing rather than seeking a
personal remedy. Genuinely unlinked:

- no foreign key to `User`, and submission from an unauthenticated page
- no IP address, user agent or session identifier stored
- no `AccessLog` row tying the submission to a person
- timestamp stored to the day, not the second
- a random claim code returned to the reporter, so they can check for a response later
  without identifying themselves — the standard pattern, and cheap

Route B is delivered to a **named pair** of recipients, not one person. If the only
recipient is the Executive Director, the channel cannot be used to report the Executive
Director, which is the case it most needs to cover.

The submission form must state plainly, before the reporter writes anything: *we may not
be able to act on this without more detail, and we cannot come back to you to ask.*

## Consequences

- Two smaller features rather than one confused one, and each says what it can do.
- Route B genuinely cannot be de-anonymised — which also means it cannot be undone. A
  malicious or mistaken report cannot be traced. That is the accepted cost of the
  channel, and it is why Route A must be the more attractive path for an ordinary
  complaint.
- An anonymous report still contains personal data about the person it names. That data
  needs a lawful basis and a retention period under the NDPA, set in Stage 6.4.
- Switch has built anonymous grievance intake before, on the Niger and Sokoto grievance
  platforms. Reuse that pattern rather than inventing one.

## What the ED needs to decide

1. Two routes, or one? (Recommendation: two.)
2. Who receives Route B — which two people?
3. Is Route B in scope for Stage 7, or a later addition once cases are working?
