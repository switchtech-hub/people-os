# ADR-0005 — Internal tool UI, not the Cinematic design system

**Status:** Accepted · **Date:** 2026-09-02

## Context

The studio's `Design_System_Template.docx` defines the Cinematic Web Platform visual
language — full-screen sections, Montserrat and Playfair, scroll animation. It is built
for marketing sites and it is the default for client work.

People OS is a dense internal tool, scanned and operated rather than read. The v0.3
prototype already established a different register: IBM Plex and Archivo, tight data
tables, a persistent sidebar.

## Decision

People OS uses an internal-tool visual system, following the prototype's direction, not
the Cinematic design system. Bootstrap 5.3 with a small project theme layer.

All vendor assets — Bootstrap, fonts, icons — are committed to
`peopleos/static/vendor/` and pinned. No CDN, per `DEVELOPMENT_GUIDELINES.md` §8 and
our Content-Security-Policy.

## Consequences

- A deliberate deviation from the studio default, recorded rather than drifted into.
- Screen density and scanability are the design priorities. No scroll animation.
- The vendor directory needs occasional manual updating, which is the cost of not
  depending on a third-party host for a system holding personal data.
