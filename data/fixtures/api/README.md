# API response fixtures (contract test) — owner: M1

One file per endpoint in integration contract §8/§8.1. These are **snapshots of
`frontend/src/fixtures/`**, which M4 built the UI against — per contract §8.1, where an
endpoint's shape is not spelled out in the contract, *M4's fixture is the contract and the
endpoint owner conforms to it*. Backend owners: diff your real response against the file
here; if they disagree, your endpoint is wrong.

| file | endpoint | owner |
|---|---|---|
| documents_upload.json | POST /api/documents/upload | M2 |
| documents_ingest.json | POST /api/documents/{id}/ingest | M2 |
| documents_status.json | GET /api/documents/{id}/status | M2 |
| documents_list.json | GET /api/documents | M2 |
| documents_sections.json | GET /api/documents/{id}/sections | M2 |
| documents_delete.json | DELETE /api/documents/{id} | M2 |
| query.json / query_not_found.json | POST /api/query | M3 |
| validate.json | POST /api/validate | M3 |
| skills_generate.json | POST /api/skills/generate | M1 |
| skills_publish.json | POST /api/skills/publish | M1 |
| registry_skills.json | GET /api/registry/skills | M1 |
| registry_search.json | GET /api/registry/search?q= | M1 |
| registry_skill_domain.json | GET /api/registry/skills/{domain} | M1 |
| health.json | GET /api/health | M2 |

**Keep `frontend/src/fixtures/` as the editable source** and refresh these snapshots from it,
so there is only ever one source of truth.

Verified 2026-08-04: the four M1 endpoints return every key present in their fixture, and
`documents_sections.json` validates against `DocumentManifest`.
