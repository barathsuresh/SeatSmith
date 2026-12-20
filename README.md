# SeatSmith

Wedding seating that settles itself. Paste in a guest list and a few rules, get a valid plan in a second or two, and when a family RSVPs late, **re-plan while moving as few people as possible**.

Built for AWS Winter Hacks (idea: *Shaadi Seating Solver*): a winter wedding where grandparents sit away from the draught, two uncles stay at separate tables, and the plan survives last-minute changes.

- **Live app:** https://main.d5c54ghlf334q.amplifyapp.com (click **Try a demo wedding**)
- **Demo video:** https://youtu.be/BEAxLkzum60

## What it does

| Input | Rule kinds |
|---|---|
| Guests (name, family, tags `VIP` / `elder` / `child`) | **Hard:** must sit together, must not sit together, table capacity |
| Tables (count, per-table capacity, optional **warm** flag) | **Soft:** prefer same table, prefer different tables (weighted), keep a family on nearby tables, **seat `elder` guests at warm tables** (away from the draught) |

Output: a plan, a soft score (preferences met, family pairs together, elders at a warm table), or a **plain-language conflict** when no valid plan exists ("301 guests but only 40 seats across 2 tables", "A must not sit with B, but both must sit with C").

**Winter warm tables:** mark tables near the heater as warm. Everyone wants them, so elders get a weighted preference (2 points each, the same as a weight-2 rule; an elder added late may displace up to two seated guests) and the solver spends the scarce warm seats within capacity and all hard rules. When warm seats run out or a rule wins, the plan says "elders at a warm table: X of Y".

Import guests and rules from CSV (`samples/`). Add or remove a guest or rule, press **Re-plan (keep seats)**, and see exactly who moved.

## Numbers (measured)

Solver alone, one core, `python3 solver/bench.py`:

| Guests | Tables | Rules | Solve (median / max) | Re-plan after 1 guest change | Guests moved |
|---|---|---|---|---|---|
| 50 | 5 | 31 | 39 / 43 ms | 10 ms | 0 |
| 200 | 20 | 126 | 89 / 145 ms | 13 ms | 0 |
| 400 | 40 | 266 | 224 / 261 ms | 14 ms | 0 |

On AWS (400-guest demo, round trip through API Gateway, Step Functions and DynamoDB): **1.3 s median, 1.8 s worst** over 20 solves, 0.7 s median to re-plan, about 5 s for the very first request after a deploy or long idle (the keep-warm schedule avoids this).

At the limit, live: 1000 guests, 100 tables and about 650 rules solve in **1.9 s median, 2.0 s worst** (12 runs) and re-plan in 1.0 s; with 2000 rules, 2.6 s.

Hard cases: 160/160 exact-fit puzzles with ~150 must-not-sit rules on 40-200 guests solved, worst 1.6 s.

Load test (`loadtest/load.py`, 200-guest events): 12 simultaneous users, 0 failed plans. Capacity is limited by this project's Lambda concurrency quota of 10, so extra simultaneous plans queue (solve p95 about 8 s at 12 users). With 1000-guest events, 8 simultaneous users all succeed (worst 8.9 s) and 12 exceed the quota.

## How the solver works (`solver/`, pure Python, no dependencies)

1. **Merge** "must sit together" guests into blobs (union-find) and reject contradictions up front.
2. **Construct** a valid plan: backtracking, most-constrained blob first, with forward checking and a seat-waste prune. Hard instances fall back to tabu search (min-conflicts with a capacity penalty and restarts).
3. **Improve** with hill-climbing: move a blob or swap two, with incremental scoring.
4. **Re-plan:** pin everyone whose rules did not change, place only the changed guests (with a short ejection chain to make room), and fall back to a full build that still prefers old seats. The objective subtracts a penalty per moved guest.
5. An independent `verify()` re-checks every hard rule on every returned plan. Failures return conflicts, never an invalid plan.

36 tests, including warm-table cases (elders fill warm seats, hard rules still win, no change when no table is warm) and generated exact-fit puzzles that have a known valid answer.

## Where AWS fits

```
Amplify (React app) -> API Gateway (HTTP API) -> Lambda "api" -> Step Functions Express
                                                                  Load -> Solve | Resolve -> Save
                                                                  (each a Lambda)       |
                                                                                   DynamoDB
```

- **Amplify** hosts the front end.
- **API Gateway + Lambda** handle events, guests, tables and rules.
- **Step Functions (Express, synchronous)** runs generate and re-solve as a visible workflow: Load, then Solve or Resolve depending on whether a plan exists, then Save. Failures land in a Failed state and come back as a message. Data travels between states compressed, because Step Functions allows 256 KB per state and a full-size event is larger.
- **DynamoDB** (one table, TTL 7 days) stores events and plan versions. Saves are conditional, so a slower plan built from older data can never replace a newer one. Each event carries a revision; a second browser window notices changes within 15 s.
- **EventBridge** pings the functions every 5 minutes to avoid cold starts.
- Everything is **Terraform** (`infra/`), one `make deploy`.

## Run it

```bash
make test       # solver + backend tests (sets up backend/.venv on first run)
make deploy     # build, then terraform apply (needs AWS credentials)
cd frontend && ./deploy.sh      # build and publish the site to Amplify
cd frontend && npm install && npm run dev      # local UI against the deployed API (.env.local)
```

## Limits and honest notes

- No sign-in: an event is reachable by anyone with its link (the event id is in the address), and events expire after 7 days. Fine for a demo, not for real guest data.
- Limits per event: 1000 guests, 2000 rules, 100 tables.
- "Nearby tables" means neighbouring table numbers, not a drawn floor plan.
- Soft optimisation is a heuristic (not provably optimal); hard rules are always verified.
- Out of scope: drag-and-drop floor plans, payments, guest-facing invites, multi-user accounts.
