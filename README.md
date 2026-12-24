# FixRecall

**Which replies need a second look when an approved fix changes?** FixRecall records what a support agent used, validates the revision again at confirmation and separates confirmed exposure from missing evidence and unaffected controls.

This local release candidate pairs an English review workbench with a scoped FastAPI service. The four case screens use a saved synthetic replay. How It Works & Math explains the decision rules. Live Meko Hook has a separate sandbox with review history and audit downloads. The tenant API can run separately against live Meko. No customer messaging is connected.

## Start

Linux, Python 3.12 with pip or uv, Node.js 22.12+ on the 22.x line, npm and Bash. From a fresh checkout run

```bash
bash reproduce.sh --serve
```

Open [the workbench](http://127.0.0.1:8042). Omit the flag to install, build and test only. The production build uses the same-origin API. The standalone Vite development server uses illustrative fixtures. Do not expose the demo server publicly. Review endpoints are local, unauthenticated and exclusively for fictional records. Use a fresh directory for a new run. The saved snapshot stays immutable when a reviewer closes an item. The decision appears on its trace and persists in demo.sqlite.

## Choose a playground

- [Public preview](https://iksanpolo.github.io/fixrecall/) runs the correction exercise in browser memory. Leaving the tab inside the app resets the exercise.
- The local server defaults to FakeMeko. For a private test with your local Meko instance, set `FIXRECALL_MEKO_URL` and `FIXRECALL_MEKO_TOKEN` in the server environment. Use separate database files for real and simulated runs. Reserve tenant names `sandbox` and `sandbox-peer` for this shared demo.
- Start with `FIXRECALL_WORKER=1 bash reproduce.sh --serve` to process queued jobs while the server runs. A successful probe checks the MCP catalog. It cannot certify a particular write or REST revocation.
- With a local Meko CLI session, run `.venv/bin/python sandbox_check.py` to check live sandbox correction, two packs, automatic recovery from a simulated failed preflight and review readback. It cleans up its own packs. Interactive sandbox records and packs persist.

## Evaluate independently

- [Research evidence](RESEARCH.md) gives the sources, assumptions, denominators, negative findings and public-data replication steps.
- [Demo guide](DEMO.md) covers six screens, including the [public simulation](https://iksanpolo.github.io/fixrecall/) and private Meko checks.
- [API guide](backend/README.md) documents tenant provisioning, approval, trace receipts, sync, correction and failure recovery. The root requirements pin the tested environment.
- [Raw synthetic runs](evidence/) contain decisions and timings. The workbench exports aggregate metrics. No user records or third-party datasets are bundled.

### Live checks

Use a local test instance of Meko with the CLI on PATH, serving on loopback port 7777. The scripts read the local CLI credential without printing it. They create disposable test packs, revoke synthetic promotions, then remove the packs they created. Service conversation metadata may persist. Use a dedicated test environment. Both checks overwrite local evidence files, so run in a fresh copy for comparison.

```bash
.venv/bin/python live_check.py
.venv/bin/python replay.py
.venv/bin/python paraphrase_benchmark.py
```

For offline comparisons run `.venv/bin/python replay.py docs nearest sql` and `.venv/bin/python paraphrase_benchmark.py sql_exact sql_fts nearest_char`. The replay tests the storage and retrieval mechanism under a controlled rule set; `paraphrase_benchmark.py` additionally measures natural-language paraphrase recall, distractor false positives, and cross-tenant isolation across exact SQL, SQLite FTS5, character similarity, and live Meko. The live API test separately exercises the decision and correction service. A successful replay does not establish end-to-end autonomous resolution.

## Architecture and limits

1. The tenant service binds each organization to a Datapack. It filters retrieved evidence again using the active revision, version and environment in SQLite.
2. A proposed reply needs an exact approved source and an independent probability estimate with acceptable expected cost. Unknown context, conflicts and outages route to review.
3. Confirmation rechecks the source. Publishing a correction withdraws the old revision locally and creates a durable synchronization job in the same transaction. The sync endpoint or optional background worker advances the job. Uncertain writes require reconciliation.
4. A separate local display projects the saved CSV export case from the first Meko run. Its reply usage and missing trace are simulated. The dashboard does not write to live tenants or publish an approval.

SQLite is the tested database. PostgreSQL, production authentication, free-form generation, a sealed SaaS holdout and a recorded pitch remain outside this candidate. No speed, token or cost advantage over SQL is claimed.

The independent second fixture is described in [scenarios](scenarios/README.md). Run `.venv/bin/python episode_check.py` with local Meko to recreate its routing receipt. Run `.venv/bin/python stress.py` offline to inspect the release-shift counterexample. For the first replay, the docs identifier means a no-source control. The source archive includes no real ticket histories.
