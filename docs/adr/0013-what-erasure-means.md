# ADR-0013 — What erasure means

**Status:** Open · **Date:** 2026-09-19 · **Blocks:** Step 6.5

## Context

Two things this system does are in direct conflict, and nothing had written that
down until Stage 6 was expanded.

**Everything here is append-only.** Of the twenty-eight models holding personal
data, twenty-six refuse deletion outright — `can_be_deleted()` returns `False`
and the model enforces it. The two that do not are Django's own `User` and
`admin.LogEntry`. That is not an accident of implementation; it is the property
the rest of the system rests on. A leave balance that can be explained, a
probation decision that cannot be rewritten after the fact, a log of who read
whose file that cannot be tidied — each of those is only worth something because
nothing can be removed.

**The Nigeria Data Protection Act 2023 requires deletion.** Personal data may
not be kept longer than the purpose requires. Step 6.4 has just built the
schedule that says how long that is, per record type, and Step 6.5 is supposed
to act on it.

Both cannot be true of the same row.

### The question, precisely

When a retention period runs out on somebody who left the Group eight years ago,
what happens to `accounts.AccessLog` — the row saying that on 3 March 2021,
Chidi opened Ada's file?

There are two readings and they differ by more than implementation effort.

**Delete the row.** The Act's plainest reading. The audit trail loses the
entries about that person entirely, and questions like "who has been through my
file" and "who had access to this in 2021" stop being answerable about anybody
whose retention has expired.

**Delete the subject, keep the event.** "A read happened on 3 March 2021" and
"it was Chidi reading Ada's file" are separable facts. The first is the audit
trail, the second is the personal data. Erasure removes the second and keeps the
first, so the log still shows that reads occurred and can no longer say whose.

### What each one costs, as things stand

**Delete the row.** Every link to a person is `PROTECT`, so nothing can be
deleted until everything pointing at it is dealt with first, in dependency
order, across twenty-eight models. That is the same ordering problem
`seed_demo --reset` has, and it is solvable — but it means erasure walks the
whole schema and every stage after this one adds to it.

More seriously: **it would make `can_be_deleted()` a lie.** The models refuse
deletion, so erasure would have to go around them, and a code path that goes
around the guarantee is a code path that can be called by mistake.

**Delete the subject, keep the event.** Twenty-two of the thirty-four links to a
person or an account are **not nullable**. Anonymising means a migration making
them nullable, or pointing them at a tombstone record. Neither is difficult; both
touch a lot of tables, and making a column nullable removes a constraint that is
currently doing real work — `Document.person` being required is part of how the
vault's visibility rule holds.

There is also a question about whether it is erasure at all. If somebody's
records can be re-identified by joining what remains — a leaving date, an
entity, a salary band — then nothing has been erased, and the Act is not
satisfied by a change that only looks like erasure.

## Decision

**Not made. This is a legal question and it is Folahan's, with advice.**

Step 6.5 is not written until it is answered. That is deliberate: if the answer
is "delete the row", then every append-only guarantee in this codebase needs
revisiting, several of them are load-bearing for the fair-hearing defence in
Stage 7, and it is far cheaper to learn that now than after erasure has been
built to the other assumption.

Step 6.4 shipped the schedule and acts on none of it, so nothing is waiting on
this to be useful. The register is already a complete list of what the Group
holds and what nobody has decided about it.

## What is needed to close this

1. Whether erasure under the Act is satisfied by removing the identifying link
   and keeping the event, or whether the record itself must go.
2. If the record must go: whether the audit trail is an exception the Act
   already recognises — a legal obligation to retain, or the Group's legitimate
   interest in being able to answer who read what.
3. Whether a legal hold — a live dispute, a case under Stage 7 — suspends
   retention, and who may place and lift one.
4. Whether a leaver can require erasure earlier than the schedule, and what the
   Group may refuse to erase.

## Consequences

Whichever answer comes back, 6.5 is built to one rule in one place, the way
`outcome_of_silence` was in Step 5.3: a named function that says what erasure
does to a record type, with its own tests, and nothing else in the module asking
the question.

If the answer is "keep the event": 6.5 is a migration making the twenty-two
links nullable, a tombstone or null on each, and an erasure log. The append-only
guarantees survive intact.

If the answer is "delete the row": `can_be_deleted()` needs a documented
exception rather than a bypass, the erasure has to walk the schema in dependency
order, and the fair-hearing question in Stage 7 needs revisiting before cases are
built — because a disciplinary record that can be erased on request is a
different thing from one that cannot.

Until then, nothing erases anything, and the retention page says so in its first
sentence.
