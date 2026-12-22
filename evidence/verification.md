# Verification record · 22 December 2026

- Fresh Linux directory, Python 3.12 and Node 22. Clean virtual environment and npm ci using a populated package cache. The root reproduce.sh passed with 13 frontend tests and 36 Python tests. TypeScript and Vite production build succeeded. Starlette issued one deprecation warning for its HTTP test client.
- The Python checks cover static asset delivery, API snapshot consistency with the frontend fixture, duplicate review rejection, persistent review decisions, concurrency, search outage, source conflicts, unknown fields and tenant ownership.
- A separate local Meko run passed the two integration contracts in live_check.py for tenant isolation and correction with a stale draft, trace preservation and an unaffected control. The first implementation missed the source on a symptom-only query. The candidate indexes fix and scope metadata with the answer and includes version and deployment in the search query.
- BANKING77 hashes verified. Original benchmark and SQLite replay matched reference outputs. The rule checks passed 505 cost comparisons and 27 audit combinations. See banking.json for the additional calibration run.
- No independent production cohort, external reviewer study, measured token budget or live customer communication. Browser interaction with the final integrated build was not independently verified.
