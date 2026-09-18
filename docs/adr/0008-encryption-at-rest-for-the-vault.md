# ADR-0008 — Encryption at rest for the document vault

**Status:** Proposed · **Date:** 2026-09-18

## Context

`docs/05-SECURITY-AND-DATA-PROTECTION.md` places "encryption at rest for the document
vault" in Stage 3. The vault will hold contracts, identity documents, disciplinary
correspondence and bank letters — the most sensitive material the Group holds about its
staff, and the material a data subject access request or a tribunal will reach for.

There are two genuinely different answers and they protect against different things.

**Volume encryption**, provided by the platform. The disk is encrypted; the running
application sees plaintext. It defends against a disk or a backup leaving the building.
It does not defend against anything that can read the filesystem as the application —
an application compromise, a misconfigured backup job, an administrator with shell
access. It costs nothing to adopt and nothing to operate.

**Application-level encryption** of the file contents. The application holds a key and
encrypts each file before it is written. It defends against everything above, at the
price of key management: where the key lives, who can read it, how it is rotated, and
what happens to every stored document if it is lost. A lost key is not a degraded
service, it is the permanent loss of every contract the Group holds. It also removes
the option of an operator ever recovering a file by hand.

## Decision

**Not settled. Deferred to Funso, before Step 3.4 serves a document to anybody.**

Step 3.1 is built so that either answer remains available at no cost: file contents are
written through Django's storage API and read back the same way, so a storage backend
that encrypts is a settings change rather than a migration. Nothing in the model, the
form or the validators knows how bytes reach the disk.

What Step 3.1 does commit to, because it is right under either answer:

- Files are written under `MEDIA_ROOT`, which is `private-media/` — outside anything
  the web server is configured to serve. `MEDIA_URL` is set to `None` rather than
  left at Django's default of `/`, which would have made `file.url` return
  `/documents/<person>/<uuid>.pdf`: an address serving nothing today and looking
  exactly like one that should. With `None` it raises instead.
- The stored name is generated, never the uploader's.
- The checksum is recorded at upload, so tampering is detectable independently of how
  the bytes are stored.

## The question that decides it

Whether the threat we are actually insuring against is a disk leaving the building, or
somebody reaching the application. If it is the first, the platform's own encryption is
the whole answer and costs nothing. If it is the second, application-level encryption
is the only thing that helps, and the Group has to be able to answer where the key
lives and who can lose it.

## Consequences

Until this is decided, the vault is protected by access control, private storage and
the access log, and not by encryption of its contents. That is worth stating plainly
rather than leaving somebody to assume otherwise: **at the close of Step 3.1 the
documents are not encrypted by this application.**
