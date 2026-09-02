# ADR-0004 — Server-rendered Django, not a single-page application

**Status:** Accepted · **Date:** 2026-09-02

## Context

The house stack is Django with server-rendered templates and Bootstrap. A SPA would
require an API layer, a separate front-end build, its own auth handling and a second
skill set — and the studio standard requires an ADR before any such escape hatch.

## Decision

Server-rendered Django templates with Bootstrap 5.3 and vanilla JavaScript. No React,
no build step, no client-side router.

## Consequences

- Permission checks live in one place — the view. In a SPA they exist in two, and the
  client-side one is decoration. For a system whose main risk is showing the wrong
  person's salary, this matters more than interactivity.
- One developer can hold the whole stack.
- Some screens will be less fluid than a SPA equivalent. For an internal tool used by
  26 people, that is an acceptable trade.
- If a specific screen genuinely needs rich interactivity, it gets a small island of
  JavaScript and its own ADR — not a rewrite.
