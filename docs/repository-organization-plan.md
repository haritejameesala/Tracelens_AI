# Repository organization plan

- Preserve `backend/`, `frontend/`, `migrations/`, and `observability/`; their current boundaries match runtime responsibilities and Docker/Railway configuration.
- Keep the existing `backend/demo_seed.py` and `backend/demo_smoke.py` as the canonical data/setup and verification implementations. Add thin executable scripts/docs only if they avoid duplicated workflow logic.
- Add concise judge-oriented documentation under `docs/` and scenario expectations under `demo/` only where they complement README coverage.
- Add GitHub Actions CI only after confirming no workflow exists; use PostgreSQL service health checks, project migrations, pytest/Ruff, and frontend npm ci/test/build. No cloud credentials.
- Preserve existing user changes and untracked files; never stage or print secrets. Keep deterministic local demo distinct from opt-in live provider stack.
