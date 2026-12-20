<h1 align="center">SeatSmith</h1>

<p align="center">
  <b>Wedding seating that settles itself.</b><br>
  Add your guests and a few rules, get a valid table plan in seconds,<br>
  and when a family RSVPs late, re-plan while moving as few people as possible.
</p>

<p align="center">
  <a href="https://main.d5c54ghlf334q.amplifyapp.com"><b>Live app</b></a> &nbsp;·&nbsp;
  <a href="https://youtu.be/BEAxLkzum60"><b>Demo video</b></a> &nbsp;·&nbsp;
  <a href="#getting-started"><b>Run it yourself</b></a>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-7A2517"></a>
  <img alt="Built on AWS" src="https://img.shields.io/badge/built%20on-AWS-E7A441">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-555">
  <img alt="React 19" src="https://img.shields.io/badge/react-19-555">
</p>

<p align="center">
  <a href="https://youtu.be/BEAxLkzum60"><img src="docs/cover.png" alt="Watch the SeatSmith demo" width="720"></a>
</p>

## The problem

Seating a big wedding is a puzzle usually solved by hand. Families want to sit together, two uncles must never share a table, grandparents should be away from the winter draught, and everyone wants the same warm tables. Then someone RSVPs the night before, and one change unravels the whole plan.

Built for **AWS Winter Hacks** (WeMakeDevs × AWS Builder Center), idea: *Shaadi Seating Solver*.

## Features

- **Hard rules that never break:** must sit together, must not sit together, table capacity.
- **Soft preferences:** same table or different tables, with weights, and families kept close.
- **Winter warm tables:** mark tables away from the draught, and guests tagged `elder` are steered to them.
- **Minimal-move re-planning:** after a late RSVP, a drop-out or a new rule, see exactly who moved and from where.
- **Plain-language conflicts:** "301 guests but only 20 seats across 2 tables", instead of a broken plan.
- **CSV import** for guests and rules (see [`samples/`](samples/)), and a one-click 300-guest demo.

![A generated plan: 300 guests seated, with warm tables marked](docs/plan.png)

## Try it

1. Open the [live app](https://main.d5c54ghlf334q.amplifyapp.com) and click **Try a demo wedding**.
2. Click **Generate seating plan**.
3. Add a late guest with the tag `elder`, then click **Add and re-plan**.

## Architecture

```mermaid
flowchart LR
    U([Browser]) --> A[AWS Amplify<br>React app]
    U --> G[API Gateway<br>HTTP API]
    G --> API[Lambda: api]
    API --> D[(DynamoDB)]
    API --> SF
    subgraph SF [Step Functions Express]
        L[Load] --> M{Plan exists?}
        M -- no --> S[Solve]
        M -- yes --> R[Re-solve]
        S --> V[Save]
        R --> V
    end
    L --> D
    V --> D
    EB[EventBridge<br>every 5 min] -. keep warm .-> API
```

| Service | Role |
|---|---|
| **Amplify Hosting** | Serves the web app |
| **API Gateway** | HTTP API with CORS and per-route throttling |
| **Lambda** | Python 3.12 on arm64: the API and each workflow step |
| **Step Functions** | Runs Load, then Solve or Re-solve, then Save, with retries and a readable failure state |
| **DynamoDB** | One on-demand table for events and plan versions, expiring after 7 days |
| **EventBridge** | Scheduled ping to avoid cold starts |
| **IAM, CloudWatch Logs** | Scoped roles and 7-day logs |

Two details worth knowing:

- Step Functions allows 256 KB per state and a large wedding exceeds that, so event data travels between steps **compressed**.
- Plans are saved with **conditional writes**, so a slower plan built from older data never replaces a newer one. A second browser window notices changes within 15 seconds.

## How the solver works

Pure Python with no solver libraries, in [`solver/`](solver/).

1. **Merge** "must sit together" guests into blocks (union-find) and reject contradictions up front.
2. **Construct** a valid plan by backtracking, most-constrained block first. Hard cases fall back to tabu search.
3. **Improve** by moving and swapping blocks, scoring each change incrementally.
4. **Re-plan** by pinning everyone whose rules did not change and placing only the rest, with a penalty for every guest moved.
5. **Verify** every hard rule independently before a plan is returned.

## Performance

Solver alone on a laptop, one core (`python3 solver/bench.py`):

| Guests | Tables | Rules | Solve (median / max) | Re-plan after 1 guest change | Guests moved |
|---:|---:|---:|---:|---:|---:|
| 50 | 5 | 31 | 37 / 41 ms | 9 ms | 0 |
| 200 | 20 | 126 | 86 / 138 ms | 13 ms | 0 |
| 400 | 40 | 266 | 215 / 251 ms | 13 ms | 0 |

End to end on AWS (API Gateway, Step Functions, Lambda, DynamoDB):

| Event size | Solve | Re-plan |
|---|---|---|
| 400 guests, 40 tables | 1.3 s median, 1.8 s worst | 0.7 s |
| 1000 guests, 100 tables | 1.9 s median, 2.0 s worst | 1.0 s |

The first request after a deploy takes about 5 s (cold start).

**Concurrency:** this AWS project has a Lambda quota of 10. With 200-guest events, 12 simultaneous users had no failed plans. With 1000-guest events, 8 all succeeded and 12 exceeded the quota. See [`loadtest/load.py`](loadtest/load.py).

## Getting started

**You need:** Python 3.12, Node 20.19 or newer, and for deployment, Terraform 1.5 or newer and the AWS CLI with credentials.

### Test

```bash
make test
```

Runs 36 solver tests and 33 backend tests (AWS is mocked), and sets up `backend/.venv` on first run. One timed puzzle test with very dense rules can occasionally fail on a busy machine.

### Run the web app locally

```bash
cd frontend
cp .env.example .env.local   # points at the live API; change it to your own
npm install
npm run dev
```

### Deploy to your own AWS account

```bash
terraform -chdir=infra init
make deploy                  # build the Lambda package, then terraform apply
cd frontend
npm install
./deploy.sh                  # build the site and publish it to Amplify
```

Resources go to `us-east-1` by default (see `infra/variables.tf`). Remove everything with `make destroy`.

## Project layout

```
solver/     seating solver, tests and benchmark
backend/    Lambda handlers: API and workflow steps
frontend/   React + Vite web app
infra/      Terraform and the Step Functions definition
loadtest/   concurrent-user load test
samples/    example CSV files
```

## API

| Method and path | Purpose |
|---|---|
| `POST /events`, `POST /demo` | Create a blank or demo event |
| `GET /events/{id}`, `GET /events/{id}/status` | Read an event, or poll for changes |
| `PUT /events/{id}/tables` | Set tables, capacities and warm flags |
| `POST /events/{id}/guests`, `DELETE /events/{id}/guests/{gid}` | Add or remove guests |
| `POST /events/{id}/constraints`, `DELETE /events/{id}/constraints/{cid}` | Add or remove rules |
| `POST /events/{id}/solve`, `POST /events/{id}/resolve` | Plan from scratch, or re-plan keeping seats |

## Limits

- **No sign-in.** Anyone with an event's link can view and edit it, so do not use real guest data.
- Events expire after 7 days.
- Per event: 1000 guests, 2000 rules, 100 tables.
- "Nearby tables" means neighbouring table numbers, not a drawn floor plan.
- Preferences are optimised heuristically, not proven optimal. Hard rules are always verified.
- Not included: drag-and-drop floor plans, payments, guest invitations, multi-user accounts.

## License

[MIT](LICENSE) © 2026 Barath Suresh
