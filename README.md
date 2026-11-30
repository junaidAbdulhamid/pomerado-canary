# Pomerado Canary

A read-only monitor for [Pomerado](https://pomerado.ai) site tools. It rotates checks, records latency and repair events, and flags a run the host called successful when the payload fails a golden-output check.

Pomerado turns websites into tools for agents and repairs a tool when the site changes. Canary asks a narrower question: on a given day, did a read-only call come back, how long did it take, did a repair run, and did the payload still match the shape the tool promises?

This is not a Pomerado status page. It does not write to any website. It does not post, email, or open issues on Pomerado's repos.

## What was measured on 2026-11-30

These are the calls this repo made. Nothing else is claimed.

| Call | Result |
| --- | --- |
| `GET /v1/tools?limit=20` at 03:34:48 UTC | HTTP 200. 20 tools. All `effect: read`. None require a login. Notice code `sign_in_to_see_all_tools`. A next-page cursor was present. |
| `POST /v1/runs/read-only` for Wefunder "List live offerings" | HTTP 401 `sign_in_required` in 156 ms. No job. |
| `POST /v1/runs/read-only` for McMaster-Carr "Look up catalog products" | HTTP 401 `sign_in_required` in 61 ms. No job. |
| Keyless MCP `run_read_only_website_tool` for Google Flights SFO→JFK on 2026-12-04 | HTTP 200 with tool error `sign_in_required` in 116 ms. No job. |
| Keyless MCP `find_website_tool` for a flight search | Returned public read-only tools with `login_required: false`, including Search one-way flights. |
| One more keyless MCP run of the Wefunder tool | Same `sign_in_required` error. Latency was not recorded, so it is not in the table or the pass-rate denominator. |

No Pomerado tool run completed, so there is **no pass rate** and **no repair time** for Pomerado. The three timed refusals are excluded from the pass rate on purpose. A refusal before a job exists is not a failed site tool.

Pomerado's docs describe keyless runs of public read-only tools (`POST /v1/runs/read-only` and `https://mcp.pomerado.ai/mcp/keyless`). On this day the catalog and search worked without a key, and creating a run did not.

### Local simulator (not Pomerado)

Seed 7, 8 runs, same golden checker the live client uses:

| | |
| --- | --- |
| Passed golden checks | 4 of 8 (50%) |
| Silent failures (success + empty payload) | 2 |
| Hard errors (no repair) | 2 |
| Repairs that then passed | 2, durations 2204 ms and 2348 ms |
| Median repair | 2276 ms |
| Latency min / median / max | 298 / 449 / 2838 ms |

The two repaired runs are Northwind Auto. The simulator renames a result node, patches the reader, and reruns the same read. That clock is local. It is not evidence about Pomerado.

## Dashboard

`docs/index.html` is the static dashboard. GitHub Pages, once enabled from the `main` branch `/docs` folder, serves it at:

https://junaidabdulhamid.github.io/pomerado-canary/

Live and simulator numbers are in separate panels. They are never added together.

![Dashboard](docs/screenshots/dashboard-desktop.png)

## Run it

Python 3.11 or newer. No third-party packages.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m canary run --mode recorded
PYTHONPATH=src python3 -m canary run --mode sim --seed 7 --repeats 2
PYTHONPATH=src python3 -m canary dashboard
PYTHONPATH=src python3 -m canary xpost
PYTHONPATH=src python3 -m canary serve --port 47321
```

`recorded` replays `fixtures/recorded/attempts.json` and does not call the network. `sim` replaces simulator rows in `data/runs.jsonl` and leaves the recorded Pomerado attempts in place.

One signed-in read, only if you have a key. The client sends `Authorization: Bearer` and uses `POST /v1/runs/read-only`. It will not call a write, build, cancel, or login route, and it stops after a `sign_in_required`, `try_limit_reached`, or `quota_exceeded`.

```bash
POMERADO_API_KEY=pom_... PYTHONPATH=src python3 -m canary run --mode live --max-live 1
PYTHONPATH=src python3 -m canary dashboard
```

`--max-live` is capped at 3.

## Schedule

`.github/workflows/canary.yml` runs the tests on every push to `main`. Once a day at 15:17 UTC, and on manual dispatch, it runs the **simulator only**, rebuilds the dashboard, and commits that sweep. The workflow does not call `api.pomerado.ai`. A daily live cron would spend the keyless quota and, on this API, would just record more refusals until a key is configured.

## Silent failures

A silent failure is a run whose status is `succeeded` while the payload breaks a check declared in `checks/rotation.json`: a missing field, a wrong type, an empty list, or an empty list whose tool-defined empty-reason is missing. An empty list with a non-empty reason is an honest empty and passes.

Repair duration is recorded only when a run was observed in `maintenance.status = repairing` and then reached a terminal state. The final `repaired` flag without that interval is counted as a repair observed, not as a timed repair.

Job ids are stripped before anything is written. Pomerado's docs say a keyless job id lets anyone read that run.

## Layout

- `src/canary/client.py` — REST client and keyless MCP client
- `src/canary/golden.py` — golden-output checks
- `src/canary/simulator.py` — local self-healing site tools
- `src/canary/runner.py` — recorded, sim, and live modes
- `checks/rotation.json` — the read-only rotation and its checks
- `fixtures/recorded/attempts.json` — the measured refusals
- `docs/index.html` — the dashboard

## Publish to GitHub

This tree is ready to push. Creating `junaidAbdulhamid/pomerado-canary` from the agent did not succeed. On a machine whose `gh` session is Junaid's user account (not a GitHub App installation), from this directory:

```bash
gh repo create pomerado-canary --public --source=. --remote=github --push
gh api --method POST repos/junaidAbdulhamid/pomerado-canary/pages \
  -f build_type=legacy \
  -f source[branch]=main \
  -f source[path]=/docs
```

The credential available to cloud agents here is a GitHub App installation token. `GET /user` returns `Resource not accessible by integration`. `POST /user/repos` returns HTTP 403, and the response asks for `administration=write` and `repository_creation=write`. The app token that was present could see only `junaidAbdulhamid/Agentic-Rag-Application`. The Cursor GitHub connection that can read Junaid's repositories does not expose a create-repository call. No repository was created under any account.

## X

`X_POST.md` is a three-post thread generated from `data/summary.json`. Publish it yourself. The live posts do not state a Pomerado pass rate.
