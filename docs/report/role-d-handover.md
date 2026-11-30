# Role D — Security, Attack & Scoring: handover

This handover records changes to the supplied working tree, not a Git commit or a fresh deployment. Requirements are from `docs/02-project-plan.md` (D1–D16), `docs/instructions-role-d.md`, `docs/07-api.md`, `docs/09-testing-benchmarks.md`, and `docs/report/role-d.md`. Earlier lab measurements and reports are preserved as historical evidence, not new results.

## Changes in this package

- D5: `DockerRuntime.exec_stream` decodes UTF-8 incrementally, streams bounded output, inspects the actual exit status, and closes the stream. `run_attack` publishes complete lines before execution ends, stores a capped transcript and final status, and records initialization/execution failures. Container labels are checked against the sandbox. The API and worker reject unknown override keys or changes to the configured target/URL.
- D5/D15: one active attack or campaign per sandbox; manual submissions return HTTP 409 if another is queued/running. Campaigns use immutable Celery chain signatures in declared YAML order; periodic execution remains disabled by default. Queue failure records FAILED for queued entries. Abrupt worker termination/chain interruption recovery remains an operational follow-up.
- D7: malformed IDS records do not abort parsing for the additional invalid types handled; the offset is saved after database commit, before best-effort notification. The browser refetches alerts on reconnect and displays signature IDs.
- D8/D10/D13/D15: execution errors and timeouts cannot count as successful defensive probes; malformed check plans fail individually, and notification failures do not roll back committed points. Existing award uniqueness `(sandbox_id, challenge_id)` is retained, as specified by `docs/06-database.md`.
- D12: active run output opens automatically; student WebSocket streams omit staff-only attack/campaign events while preserving IDS and check notifications.
- Packaging: `.dockerignore` added; `.env`, Git internals, databases, dependency environments, private key files and caches excluded from the ZIP. `.env.example` retained. No new exploit payloads were added; the existing optional Metasploit image and scenario assets are preserved.

## Requirements and acceptance status

Update 30 November 2026: later Docker Desktop evidence is recorded in [the acceptance update](role-d-acceptance.md). D2 passed through the direct Docker Orchestrator; D3/D7/D12 passive IDS integration passed on the managed routing lab and Chromium; the PostgreSQL D10 worker/manual-grade race regression passed. UAT-04 took 28.32 seconds, then 26.46 seconds with a verified 5-second Beat schedule, both above the 15-second target. The WAF/flag topology is not yet accepted by the managed runtime policy.

| Ticket | Implementation / evidence | Remaining acceptance |
|---|---|---|
| D1 | Existing images and verification script retained | Build and probe all images on target host |
| D2 | Scenario 1 WAF acceptance passed on Docker Desktop through direct Docker Orchestrator | Managed-runtime policy integration |
| D3 | Live tc mirror, Suricata EVE, Beat ingestion and Chromium alert verified on passive-routing topology | Other signatures and topologies |
| D4 | Existing rules retained | Capture separate real EVE evidence for required signatures |
| D5 | Streaming and failure-state fixes; mocked regression tests passed | Real Docker stream, timeout, Redis/Celery integration |
| D6 | Existing traffic profiles, start/stop and autostart retained | Provisioning integration and live DNS profile verification |
| D7 | Live EVE → database → browser verified on passive-routing topology | Rotation/concurrency stress and broader signatures |
| D8 | Existing check planner; failure regression tests passed | Run every probe in actual lab |
| D9 | Existing path traversal protection, flag injection and tests retained | Fresh provisioned-node verification |
| D10 | PostgreSQL concurrent worker/manual-grade regression passes; live score persisted | Meet UAT-04 15-second target; Redis notification was mocked in the race test |
| D11 | Existing challenges and scoreboard retained | Frontend build/tests and live scoreboard |
| D12 | Chromium displayed alert from live sensor/worker | Attack/campaign output browser UAT |
| D13 | Existing flag-sharing audit and selective firewall checks retained; targeted tests passed | Real r3/OSPF provisioning UAT |
| D14 | This status matrix, fresh test results and historical report retained | Collect missing UAT and benchmark evidence; no simulated measurements |
| D15 | Sequential chain, active-run guard and failed-probe checks | Actual Celery chain/Beat and defensive check acceptance |
| D16 | Existing optional image and original assets retained | Validate approved module/image in isolated lab; not newly implemented or accepted here |

## Reproduce on an authorized Ubuntu lab

1. Copy `.env.example` to `.env` and configure strong unique secrets/passwords. Do not reuse values from the original archive. Keep campaign scheduling disabled unless the instructor explicitly authorizes it. Do not expose this lab to the public internet.
2. Install Python dependencies with `uv sync --all-packages --frozen`.
3. Run `cd backend && uv run pytest`, and separately `cd orchestrator && uv run pytest` from the root.
4. Run `cd frontend && npm ci && npm run build && npm test -- --run` (use a Node version satisfying the lockfile). Consult `frontend/package.json` for the exact scripts.
5. For the standalone scoring smoke test, follow `docs/instructions-role-d.md`: start `docker-compose.scoring.yml`, check readiness, then run `scripts/smoke_scoring.py` in the API container.
6. For the integrated deployment, follow `docs/11-deployment.md` and the UAT table in `docs/09-testing-benchmarks.md`. Role B provides a managed routing lifecycle on main 44decac; integration of the original Role D scenarios must account for the capabilities allowed by routing_policy.supports_runtime. Record actual runtime evidence in `docs/report/data`.

## Verification from the earlier archive review

This environment snapshot predates the Docker Desktop runs recorded in the later acceptance update. Its statements below describe that earlier review session only.

The environment had no Docker daemon or cached frontend dependencies. An offline frozen `uv sync` also failed because dependency wheels were unavailable. Python tests were run with the environment's Python 3.13 and compatible dependencies extracted from the uploaded Python environment, rather than a clean locked Python 3.12 installation. This is not a substitute for the target-host CI and privileged tests.

- Full backend suite before the final WebSocket filter and manual-run overlap guard: 204 passed, coverage 83.90% (70% threshold met). Those final changes were included in the subsequent targeted 41-test run.
- Fresh non-privileged orchestrator suite: 74 passed, 3 privileged tests deselected.
- Fresh final targeted backend suite (`test_attack_engine.py`, `test_defensive_checks.py`, `test_services.py`, `test_ws_events.py`): 41 passed.
- Frontend dependency install: blocked offline; build and Vitest not run.
- That review session did not execute live Docker, Suricata, PostgreSQL, or browser acceptance tests. Later Docker Desktop evidence is linked above.

## Latest main follow-up

See [Role D acceptance handover](role-d-acceptance.md) for the subsequent defensive grading fixes, restored benchmark data and fresh verification results.
