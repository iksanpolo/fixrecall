# Changelog

All notable changes to FixRecall are documented in this file.

## [0.3.0] - 2026-12-22

### Added
- Natural-language paraphrase and selective-correction benchmark (`paraphrase_benchmark.py`) comparing exact SQL, SQLite FTS5 keyword search, character similarity, and live Meko semantic Datapack retrieval across 96 unseen paraphrase, distractor, missing-context, and cross-tenant cases.
- GitHub Actions CI workflow (`.github/workflows/ci.yml`) running Python tests, offline benchmark checks, Vitest, and TypeScript/Vite production builds.
- MIT `LICENSE` and release changelog.

### Verified
- Live Meko semantic retrieval, REST revocation on revision updates, and per-tenant Datapack isolation.
- English-only public repository hygiene audit.

## [0.2.0] - 2026-12-22

### Added
- Scoped episode check (`episode_check.py`) and delayed-feedback stress test (`stress.py`).
- Hardened confirmation revalidation, numeric safety checks, and 44 backend + 14 frontend automated tests.
- Complete research documentation (`RESEARCH.md`) and demo walkthrough (`DEMO.md`).

## [0.1.0] - 2026-12-22

### Added
- Initial FixRecall review workbench (React + TypeScript + Vite) and FastAPI scoped correction service with live Meko integration.
