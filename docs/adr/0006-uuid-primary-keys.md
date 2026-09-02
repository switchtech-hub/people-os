# ADR-0006 — UUID primary keys on business models

**Status:** Accepted · **Date:** 2026-09-02

## Context

`ProjectBaseModel` needs a primary key type. Sequential integers are the Django default
and are marginally faster to index.

This system holds personal records, and identifiers appear in URLs. A sequential key
tells anyone who sees `/people/17/` roughly how many people the Group employs and in
what order they joined, and it makes enumeration trivial: an access-control mistake on
one view becomes a full extract rather than a single record.

At 26 people growing to perhaps 150, the index-size argument does not bite.

## Decision

`ProjectBaseModel.id` is a `UUIDField` with `default=uuid.uuid4`, non-editable.

`User` carries the same, for the same reason.

## Consequences

- Identifiers in URLs are opaque and cannot be enumerated or counted.
- An entity-scoping bug leaks one record rather than the whole table. It is still a bug,
  and `EntityScopedMixin` still exists — this is defence in depth, not a substitute.
- Slightly larger indexes and less readable database rows during debugging. Acceptable
  at this scale.
- Test fixtures and factories must not assume ordering by primary key. Order explicitly.
