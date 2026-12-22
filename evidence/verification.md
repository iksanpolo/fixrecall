# Verification record · 22 December 2026

- Fresh Linux directory, Python 3.12 and Node 22. Clean virtual environment and npm ci using a populated package cache. The root reproduce.sh passed with 13 frontend tests and 36 Python tests. TypeScript and Vite production build succeeded. The initial Starlette test-client warning was later removed by using the shared HTTPX ASGI test helper.
- The Python checks cover static asset delivery, API snapshot consistency with the frontend fixture, duplicate review rejection, persistent review decisions, concurrency, search outage, source conflicts, unknown fields and tenant ownership.
- A separate local Meko run passed the two integration contracts in live_check.py for tenant isolation and correction with a stale draft, trace preservation and an unaffected control. The first implementation missed the source on a symptom-only query. The candidate indexes fix and scope metadata with the answer and includes version and deployment in the search query.
- BANKING77 hashes verified. Original benchmark and SQLite replay matched reference outputs. The rule checks passed 505 cost comparisons and 27 audit combinations. See banking.json for the additional calibration run.
- No independent production cohort, external reviewer study, measured token budget or live customer communication. Browser interaction with the final integrated build was not independently verified.

## Final parallel audit

The release rerun completed a fresh install, 14 frontend tests, the production build and 44 Python tests. A separate integration check exercised a saved escalation and four controls with a temporary database. After that check the UI was updated to display the reason on reopen and identify historical flags explicitly. These display changes have component tests. A full visual browser pass of the revised release remains pending.

Five extra adversarial tests initially found three failures. The fixes validate oversized costs, avoid overflow in relative-time weighting and recheck current retrieved conflicts before confirming a reply. A sixth test blocks new confirmations on retrieval failure while preserving historical idempotency. Existing replies retain their saved status. A conflicting update observed during lookup invalidates the draft if it changes the active set. All six tests pass. The live integration checks were rerun after the change. The new conflict and outage scenarios specifically use the deterministic adapter.
