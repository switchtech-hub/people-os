# ADR-0003 — Payroll behind a provider interface

**Status:** Accepted · **Date:** 2026-09-02

## Context

The HR requirements report records in-platform payroll calculation as confirmed. The
v0.3 prototype assumed integration with a Nigerian provider API. The decision is
genuinely open and sits above the development team.

The cost difference is material. Building statutory computation means owning PAYE under
the Nigeria Tax Act 2025 bands, pension, NHF and every future rate change, indefinitely
— the bands changed on 1 January 2026 and the Consolidated Relief Allowance was
abolished. An integration is a fraction of the effort and the maintenance moves to the
vendor.

## Decision

Payroll sits behind `PayrollProvider` in `apps/pay/providers/base.py`.

Stage 9 builds `ScheduleExportProvider`, which produces the payment schedule and
statutory returns for a third party to execute. That is sufficient to run payroll and
commits us to neither answer.

If in-platform computation is chosen, `InternalProvider` is written against the same
interface. If a vendor is chosen, a vendor adapter is. Everything above the port —
salary structures, deductions, benefits, run approval, payslips, the audit export — is
provider-agnostic and gets built either way.

No tax rate is hard-coded outside a provider. Rates are effective-dated configuration.

## Consequences

- An unresolved business decision stops blocking an entire stage.
- One extra layer of indirection, which is the price of the option.
- If the answer is "build it", we will have deferred the most expensive part of the
  project until after everything else works — which is the right order regardless.
