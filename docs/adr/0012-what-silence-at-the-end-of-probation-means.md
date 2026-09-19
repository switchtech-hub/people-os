# ADR-0012 — What silence at the end of a probation means

**Status:** Open · **Date:** 2026-09-19

## Context

A probation period reaches its end date and nothing has been recorded. No
confirmation, no non-confirmation, no extension. This is not a hypothetical: it
is the ordinary failure, because the date falls in a busy month and the decision
belongs to somebody who has fifteen other things to do.

The platform has to behave *some* way on the day after. There are three
candidates and they are not equivalent.

**Silence confirms.** The person is confirmed in post by the passage of time.
This is the reading most favourable to the employee and is what many Nigerian
contracts are taken to mean in practice. It also gives somebody rights nobody
decided to give them, on a date nobody looked at.

**Silence extends.** The probation simply continues until somebody gets round to
it. This is the reading that feels administratively natural and is the one with
a direct problem: **unilateral extension of a probation has been held unlawful
by the National Industrial Court.** A system that extends by default is
automating the thing the court struck down.

**Silence means nothing, and the absence is the failure.** The probation stays
open, stays on the page, keeps alerting, and no outcome is inferred.

The first two are statements about the Group's contracts and its exposure. The
third is a statement about the software.

## Decision

**Not ours to make. Interim behaviour is the third reading.**

Step 5.3 implements "silence means nothing" because it is the only one of the
three that is safe whichever way the answer turns out. It infers no rights, it
automates no unlawful act, and it makes the gap loud instead of quiet. If the
Group's answer turns out to be "silence confirms", nothing recorded under this
behaviour has to be undone — the decision simply gets made late and says so.

The question is with the Executive Director, with legal advice, and the input
that settles it is the standard contract wording: whether it says anything at
all about what happens at the end of a probation period.

## Consequences

The rule lives in one named function, `lifecycle/probation.py::outcome_of_silence`.
It returns `None` today. Whichever answer comes back is a change to that function
and to its tests, and nothing else in the module asks the question.

Two things follow from the interim behaviour and are deliberate:

- **An overdue probation never ages off the list.** One nobody decided in March
  is still undecided in September. A page that stops showing it has made the
  problem invisible rather than solved it.
- **Extension is absent, not disabled, where the contract is silent.** A greyed
  out third button still teaches somebody that extending is a thing the Group
  does. `Probation.contract_allows_extension` is off by default and HR has to
  assert the contractual basis before the option exists at all.

If the answer is "silence confirms", one more thing is needed that this step does
not build: the confirmation still has to produce a letter, and a letter nobody
wrote is not evidence of anything. Confirming by silence in the record without
issuing anything to the person would be the worst of the three outcomes.
