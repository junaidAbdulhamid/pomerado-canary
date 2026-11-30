# X post

Junaid can publish this himself. It is a thread. Each post is at most 280 characters.
Live Pomerado pass rate is not stated because no tool run completed.
Simulator figures are from `data/summary.json` and are not Pomerado's.

## Post 1 (239 characters)

@pomeradoai self-heals broken site tools. How often do they break, and how fast do they recover? I built Pomerado Canary: scheduled read-only runs, golden-output checks, public dashboard. https://junaidabdulhamid.github.io/pomerado-canary/

## Post 2 (225 characters)

Measured 2026-11-30, not a week of traffic. Keyless GET /v1/tools?limit=20 returned 20 tools, all read-only, 0 needing login. 3 run attempts came back sign_in_required before any job (61–156 ms). No pass rate. No repair time.

## Post 3 (225 characters)

The schedule also runs a local simulator, labeled as such, not Pomerado. 8 sim runs: golden pass 4 of 8 (50%), 2 silent failures, 2 hard errors, median repair 2276 ms. Repo: https://github.com/junaidAbdulhamid/pomerado-canary
