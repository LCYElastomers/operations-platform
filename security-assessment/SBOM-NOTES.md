# SBOM Notes

| Field | Value |
| --- | --- |
| Assessment date | 2026-11-11 |
| Branch / commit | `main` / `bc69037b8029508b84eb7741ebaa8449f620a23f` |
| SBOM status | **Not generated as CycloneDX/SPDX** during this assessment |
| Formal SBOM format | None produced |
| Generation tool | Not run (CycloneDX/syft/gh sbom not installed or approved for install) |

## What was produced instead

| Artifact | Location | Nature |
| --- | --- | --- |
| npm lockfile | `apps/web/package-lock.json` | Exact npm resolution (not a multi-format SBOM) |
| uv lockfile | `apps/api/uv.lock`, `connectors/access-finishing-sync/uv.lock` | Exact Python resolution |
| uv export (runtime API deps) | `evidence/sbom-api-uv-export.txt` | Package list with hashes from `uv export --frozen --no-dev` |
| npm audit JSON | `evidence/dependency-audit-npm.json` | Advisory overlay, not an SBOM |

## Difference between a package list and a formal SBOM

A lockfile or `uv export` lists resolved packages and versions. A formal SBOM (CycloneDX or SPDX) adds structured metadata: component identifiers (PURL), dependency relationships, licenses, supplier fields, and often vulnerability annotations in a standard schema consumed by auditor tooling.

## Recommended generation commands (when tooling is approved)

```bash
# Example: CycloneDX for npm (after installing @cyclonedx/cyclonedx-npm in an approved manner)
cd apps/web
npx @cyclonedx/cyclonedx-npm --output-file ../../security-assessment/evidence/sbom-web.cdx.json

# Example: CycloneDX for Python via cyclonedx-py / syft (choose org-approved tool)
cd apps/api
uv export --frozen --no-dev -o requirements-sbom.txt
# then: cyclonedx-py environment or syft packages dir:. -o cyclonedx-json=sbom-api.cdx.json
```

Do not install unapproved global tooling during a read-only assessment without change control.

## Scope notes for a future SBOM

| Include | Exclude / note |
| --- | --- |
| `apps/web` production npm deps | DevDependencies optional separate SBOM |
| `apps/api` runtime uv deps | Test-only dependency group |
| `connectors/access-finishing-sync` | Separate distributable |
| Container base images (`python:3.13-slim-bookworm`, `node:24-bookworm-slim`) | Image SBOM via syft/trivy |
| Host PostgreSQL, Nginx, Access runtime | Not in this repo |

## Relationship to dependency scan results

`npm audit` identified Next.js advisories (SEC-HIGH-001). An SBOM would not by itself fix vulnerabilities; it improves inventory completeness for recurrent scanning.

Python `pip-audit` / OSV was **not** run (`pip-audit` not installed). Recheck after tooling approval.

## Recommended maintenance frequency

- Generate SBOM on every production release tag
- Re-scan dependencies weekly or on every pull request once CI exists (SEC-INFO-001)
