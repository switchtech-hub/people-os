# Vendored assets

Third-party assets are committed here and pinned by version. **No CDN** — we run a
strict Content-Security-Policy, and a system holding personal data should not fetch
executable code from a host we do not control at page load.

Enforced by `scripts/guardrails.py::check_no_cdn_references`.

| Asset | Version | Source |
|---|---|---|
| Bootstrap CSS + JS bundle | 5.3.3 | `https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/` |

## The source map comments are removed on purpose

Bootstrap's minified files end with a `sourceMappingURL` comment pointing at a `.map`
file. We do not ship the maps - they are several hundred kilobytes of use only to
somebody debugging Bootstrap itself - so the comment points at nothing.

That is not cosmetic. `CompressedManifestStaticFilesStorage` resolves every reference
inside a CSS file and raises `MissingFileError` when one is missing, so `collectstatic`
fails and the deployment never starts. It does not show up locally, where static files
are served unhashed.

**When you upgrade Bootstrap, strip both comments again**, or commit the `.map` files
alongside. Either is fine; a dangling reference is not.

To upgrade: download the new version into a new `bootstrap-<version>/` directory,
update the references in `templates/base.html`, delete the old directory in the same
commit, and note the change in the pull request.
