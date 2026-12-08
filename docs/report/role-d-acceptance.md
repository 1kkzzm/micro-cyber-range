# Role D — Acceptance handover (latest main)

## Docker Desktop integration verified on 30 November

A fresh isolated stack built from main `44decac` with the local defensive check changes completed the passive OSPF/IDS lab through REST, the real student terminal WebSocket, Celery/Beat and Chromium. Provisioning was observed RUNNING in 6.34 seconds. EVE and the database recorded SID 9000010 on eth1, one award of 200 points was persisted, and the open browser displayed the alert and score. Cross-sandbox reads returned 403 and the sensor terminal closed with 4403. Destroy succeeded in 2.09 seconds, followed by a check for zero sandbox containers and links.

The worker shared the test API's network namespace and used host PID access with network administration capabilities. This run used Docker Desktop on the current machine. The first configuration-to-alert-and-score observation took 28.32 seconds. A follow-up with a verified 5-second Beat schedule took 26.46 seconds, still above the 15-second UAT-04 target. [Runtime evidence](data/role-d-routing-monitor-uat.json) and [conditions](role-d.md#tích-hợp-lab-thụ-động-trên-docker-desktop).

The D1–D16 implementation notes retain the earlier archive verification context. The Docker Desktop routing and WAF acceptance runs below were performed afterward. Managed routing provisioning is now implemented on main. Its policy covers the passive routing lab and, since 08/12/2026, attacker nodes with declared attacks/campaign; the WAF/flag/port-check topology runs through direct Docker Orchestrator and still needs managed-policy integration. The managed campaign UAT script exists but has not been run on lab hardware yet.

The defensive code-review update was originally based on main snapshot `023ef52908605c944942f07cdd16af6d6d24edcc` from `micro-cyber-range-main (1).zip`; later Docker Desktop evidence uses source commit `44decac620a1737e7fc9aa196db2aca70aa7f0a8` plus documented local changes. These are source updates, not new Git commits. Earlier results remain identified as historical when not re-run.

## Changes

- D8/D10/D13: reject every negative process exit code (including negative signal return codes). Validate the entire stored check and hidden-check configuration before executing any probe. Malformed checks, invalid regular expressions, or checks with no positive success condition fail closed without preventing unrelated challenges from being graded. Existing explicit expected nonzero exit codes and per-sandbox award uniqueness remain unchanged.
- Added pure regression tests and a backend worker regression test. No new attack payloads or offensive automation were added; the existing lab assets are unchanged.
- D14: restored the original `data/scoreboard_latency.csv` from the previous supplied Role D archive. The PNG in both archives has identical SHA-256 `49ebff5a1bd49001c6b7eb4537741e6c151e7702007750c8666638f3ff8bea1b`. All 500 rows have HTTP status 200. Nearest-rank p50/p95/p99 are 9.198/12.938/17.005 ms; maximum 30.136 ms. This independently verifies the historical data, not a new live benchmark.

## Verification from the archived code-review session

| Check | Result |
|---|---|
| Backend defensive check suite | 25 passed |
| Pure check configuration regressions | 18 passed |
| Sample topology tests | 10 passed (also included in orchestrator suite) |
| Non-privileged orchestrator suite | 74 passed, 3 privileged tests deselected |
| Full backend suite | Timed out after partial progress; no complete result or fresh coverage claim |
| Frontend build in that review session | Not run; unavailable host/dependencies. Later Docker/IDS/browser results are listed below |

Python 3.13 with installed packages and selected compatible dependencies recovered from the original uploaded virtual environment was used. This is not a fresh locked dependency installation. The latest source documentation's 205 passed / 85.30% coverage is a historical lab-machine report, not a result from this editing session. The older backend log remains historical as well.

## D1–D16 acceptance checklist

Use the existing requirements in `../02-project-plan.md`, `../instructions-role-d.md`, and `../09-testing-benchmarks.md`. Test only on an authorized isolated lab. Record actual results, timestamps, commit ID and host configuration; do not report a pass without evidence.

| Ticket | Remaining evidence / acceptance | Status |
|---|---|---|
| D1 | Existing image checks on intended host | Previously reported; not re-run here |
| D2 | Provisioned Scenario 1 WAF acceptance | PASS on Docker Desktop through direct Docker Orchestrator; managed-runtime policy integration remains separate |
| D3 | Live sensor and mirror verification | PASS for the passive routing topology on Docker Desktop; evidence limited to ICMP SID 9000010 |
| D4 | Instructor-approved signature evidence from each documented lab case | SID 9000006 threshold and SID 9000010 live passive ICMP have evidence; every documented signature/case is not yet covered |
| D5 | Realtime output and final status on isolated lab | Real Docker stream passed 8/8; Celery/Redis end-to-end remains |
| D6 | Traffic profile and provisioning autostart | CLI/REST/worker verified for Role D; managed routing policy does not admit traffic nodes |
| D7 | Live alert ingestion and browser delivery | PASS for the passive routing topology; broader signature and rotation stress remain |
| D8 | Defensive configuration checks, including malformed records | Defensive configuration suites pass and live ping scoring is verified; other check kinds still need lab coverage |
| D9 | Flag injection and file copying on provisioned nodes | Docker container checks passed for copy, mode and user access; managed policy does not admit flag topology |
| D10 | Concurrent scoring, uniqueness, rate limit and live latency | PostgreSQL worker/manual-grade concurrency regression passes; live score observed in 28.32 s, above the 15 s target |
| D11 | Challenge and scoreboard browser tests | Browser flag/scoreboard and reconnect flows passed in earlier Chromium UAT; fresh WS scoreboard through gateway remains |
| D12 | Instructor and student UI authorization and realtime monitoring | Chromium displayed live IDS alert and score; attack/campaign event UAT remains |
| D13 | Anti-sharing and selective defensive checks | Cross-sandbox flag audit and r3 firewall UAT passed through direct Docker Orchestrator; managed policy integration remains |
| D14 | Fresh benchmark, UAT evidence and consolidated report | Historical CSV restored; remaining measurements pending |
| D15 | Existing campaign integration and defensive verification | Managed policy and UI campaign integration added 08/12/2026; authorized lab acceptance pending |
| D16 | Team-approved existing module integration and acceptance | msf payload attached to scenario 11 behind `CR_MSF_ENABLED`; authorized lab acceptance pending |

## Reproduce non-privileged checks on the project host

From the repository root, install locked dependencies using `uv sync --all-packages --frozen`, then:

```sh
(cd backend && uv run pytest)
(cd orchestrator && uv run pytest)
PYTHONPATH=backend:orchestrator uv run pytest -q -o addopts='' tests/unit/test_role_d_check_config.py
(cd frontend && npm ci && npm run build && npm test -- --run)
```

On the isolated native Ubuntu host, follow the project's existing deployment and UAT documents. Role B now provides the managed routing lifecycle. Check routing_policy.supports_runtime for the capabilities of the intended scenario before integrated acceptance. Do not expose the lab publicly. The existing scoring fixture is not evidence of live IDS behavior. Preserve raw logs, CSV measurements and screenshots from actual runs in `data/` and update the original report only when the measured results exist.

## UAT evidence worksheet

| UAT | Evidence required (see testing plan) | Fresh result | Evidence path |
|---|---|---|---|
| 01 | Clean install, admin login | Not run | — |
| 02 | Scenario import and preview | PASS for scenario 2 through instructor API | [Routing UAT evidence](data/role-d-routing-monitor-uat.json) |
| 03 | Student sandbox starts | PASS; RUNNING observed in 6.34 s | [Routing UAT evidence](data/role-d-routing-monitor-uat.json) |
| 04 | Defensive routing check and score update within 15 s | Functional PASS; first run 28.32 s, follow-up with 5-second Beat schedule 26.46 s, so latency target is unmet | [Routing UAT evidence](data/role-d-routing-monitor-uat.json) |
| 05 | Authorized instructor lab output and IDS alert visible | Not run for SSH brute-force/SID 9000002 | — |
| 06 | Selective firewall defensive check | Previously passed with a real r3 runtime; outside latest routing run | [Role D report](role-d.md#d13--firewall-trên-r3-của-scenario-2) |
| 07 | Cross-sandbox flag rejected and audited | Previously passed through the flag API; managed policy integration remains | [Role D UAT table](role-d.md#d14--đối-chiếu-10-ca-uat-của-nhóm) |
| 08 | Teardown leaves no orphan resources | PASS for sandbox-scoped containers and network links | [Routing UAT evidence](data/role-d-routing-monitor-uat.json) |
| 09 | Cross-sandbox access rejected | PASS for alerts, challenges, and topology endpoints exercised | [Routing UAT evidence](data/role-d-routing-monitor-uat.json) |
| 10 | Restricted terminal access rejected | PASS for `srv1` in earlier C terminal UAT; latest run also rejected IDS sensor (close code 4403) | [Earlier C terminal UAT](role-d.md#d11--vé-thật-từ-nhánh-c), [routing UAT](data/role-d-routing-monitor-uat.json) |

The repository is improved but is not certified as fully accepted. No results have been fabricated.

## D2 — WAF Scenario 1 trên Docker Desktop

Ngày 30/11/2026, `scripts/e2e_d2.py` dựng scenario 1 bằng Docker bridge và Orchestrator trực tiếp. Bài thử dùng bản sao topology bốn node `attacker`, `client`, `waf`, `webapp`, đã bỏ IDS/monitoring. Provision hoàn tất trong 14,07 giây. Ở baseline, SQLi qua WAF nhận HTTP 200 và UNION request lấy được synthetic flag; request hợp lệ cũng nhận 200. Sau khi chuyển `SecRuleEngine On`, `nginx -t` và reload đều thành công; SQLi trả 403, không có flag, còn request hợp lệ trả 200. Script đi đến nhánh teardown; truy vấn Docker tiếp theo không thấy container hoặc network mang label sandbox này. Giá trị flag không lưu vào artifact. [Dữ liệu và fingerprint đầu vào](data/role-d-waf-uat.json).

Kết quả nghiệm thu D2 qua Orchestrator trực tiếp trên Docker Desktop. Nó không chứng minh managed-runtime policy của B nhận topology WAF/flag và không bao gồm mirror IDS.
