# FoodBridge AI release verification

## Local evidence

Task 10.9 verified the integrated application with synthetic identities, donations and demand on disposable PostgreSQL/PostGIS. Task 10.10 checked the local release candidate and updated the public project descriptions. These results are local. GitHub Actions has yet to run against this unpublished candidate.

| Area | Verified result |
| --- | --- |
| Backend regression | Batch 5 passed all 336 pytest tests and all 36 existing verifier modules. Coverage included matching, concurrent allocation, concurrency and delivery transitions, admin reporting, authorization and notifications. |
| Database | Fresh migrations and seed passed. The 18 application tables match the sole Alembic head `c9e6f21b3a47`. The drift check reported zero application schema changes. |
| Frontend | Batch 6 passed all eight Node tests and a production build. Entry JavaScript was 299.58 kB and the largest chunk was 378.88 kB. |
| Chrome | Batch 5 exercised desktop and 400 px layouts, role portals, user and admin interactions, loading and failure states, inbox and session changes. Final browser runs reported zero application console errors. |
| Authorization | Batch 5 covered cross-role and cross-user access, inactive accounts, notification ownership, concurrent refresh, cleanup of invalid refresh state and logout during refresh. |
| Release checks | Batch 6 passed Ruff, pip check, manifest and lockfile checks, Compose configuration validation and development readiness checks. Python 3.11.9, Node 24.16.0 and PostGIS 3.5.2 were confirmed locally. |

In the deterministic workflow, Chrome registered and configured the donor, NGOs and volunteer. Admin verification, donation entry, urgency, processing, acceptance, dispatch and all three delivery journeys were exercised in the UI. The administrator account and the separate live-provider fixture were prepared programmatically. The live workflow was triggered in Chrome and the downstream handoffs were completed in Chrome with Groq disabled again.

Both donations reached `COMPLETED`. Each started with **100 meals / 25 kg**. The NGOs confirmed **40, 30 and 25 meals**, adding **95 meals / 23.75 kg** to inventory. The remaining **5 meals / 1.25 kg** stayed unallocated.

## Live Groq evidence

Model `openai/gpt-oss-20b` received the authorized tool definitions and observations from earlier tool calls. Recorded token usage and durations were visible through execution history.

| Attempt | Requests | Input tokens | Output tokens | Duration | Outcome |
| --- | ---: | ---: | ---: | ---: | --- |
| Initial | 4 | 2,312 | 476 | 5.219 s | Read-only calls exhausted the budget. The donation stayed prioritized with zero reservations. |
| Diagnostic retry | 4 | 2,746 | 1,311 | 6.875 s | Ranked eligible NGOs and persisted three allocations. All three were later accepted, delivered and confirmed. |

## Stabilization and release changes

- Batch 5 passed Flask's already-checked donation status to the orchestrator to reduce duplicate reads. The retry completed within the existing request budget.
- Alembic excludes extension-owned tables from its application schema comparison. Volunteer registration uses canonical dispatch values. Unverified NGOs see onboarding guidance before gated dashboard reads. Notification verifiers compare event count changes against pre-existing events.
- Batch 6 corrected unsupported landing-page claims and refreshed setup and architecture documentation. CI now runs the existing Node tests alongside the production build. Batch 6 made no changes to executable backend code and used the verified Batch 5 backend regression.

## Reproducing the checks

The [root README](../README.md) describes local setup. The [CI workflow](../.github/workflows/ci.yml) documents locked dependency installation and the disposable PostGIS subset. It provisions its own database, disables local dotenv loading and runs with Groq disabled. Seed prompts receive disposable generated values. Run any additional database verifier against a dedicated seeded fixture database and read its inputs and cleanup first.

## Release media remediation

- The replacement `Frontend/public/hero-video.mp4` was drawn programmatically with Canvas in a local Chrome process, encoded frame by frame with Chrome WebCodecs, and packaged as a video-only MP4 by the [generator](../Frontend/scripts/generate-hero.mjs). The graphics use seeded particles and periodic paths. No external footage, images, fonts, audio or branding were used in the clip. The generator needs Node.js and local Google Chrome and adds no application dependency.
- Output is **1280 × 720**, **336 frames**, **24 fps**, **14.000 s**, H.264 Baseline level 3.1 in MP4, with 4:2:0 chroma and zero audio tracks. It is **1,526,225 bytes**. SHA-256 is `1f652d0e338b47925d16c80593a420e8f941dbabb4fb157e9ca0be8472789f5a`. Encoder versions may produce different bytes on regeneration.
- The originals were backed up outside the repository and checksum-verified. The unused video copy and screenshot were removed from the working tree. Chrome verified the production landing page at **1440 px** and **400 px**. Media requests returned HTTP 206, native autoplay and looping passed, and the headline and navigation remained readable. A deliberate media 404 preserved the existing dark fallback. Normal playback produced zero application console errors.
- All eight frontend tests and the production build passed. The landing component, backend source, database fingerprints, schema revision and deployment artifact checksums were unchanged. Public history still contains the original media. History remediation and publication require separate approval.

## Integrity and limitations

- A read-only PostgreSQL snapshot and SHA-256 checks verified the same development revision, the same fingerprints for 18 application tables, and the same 19 deployment artifact checksums as Batch 5.
- The models were evaluated on synthetic data. Urgency supports prioritization and uses donor-reported fields. Demand estimates gross next-day meals. Neither evaluation establishes real-world performance or food safety.
- Refresh JWTs remain readable by same-origin scripts through sessionStorage. Issued tokens remain valid until expiry after local logout. ESLint is unavailable because a dependency and configuration are absent. Production operations and hosted CI for this candidate remain unverified.
