"""Load test for the live API (standard library only).

    python3 loadtest/load.py https://xxxx.execute-api.us-east-1.amazonaws.com [guests] [levels...]

Each virtual user owns an event and behaves like the demo: seed -> solve -> N x (add guest, re-plan).
Reports, per concurrency level, status codes and latency percentiles per operation.
"""
import json
import random
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

BASE = sys.argv[1].rstrip("/")
GUESTS = int(sys.argv[2]) if len(sys.argv) > 2 else 200
LEVELS = [int(x) for x in sys.argv[3:]] or [1, 3, 5, 8, 12]
ROUNDS = 3  # add guest + re-plan, per user


RETRIES = Counter()


def call(method, path, body=None):
    """Like the web app: a 503/429 (service momentarily full) is retried up to 3 times with backoff."""
    data = None if body is None else json.dumps(body).encode()
    t0 = time.perf_counter()
    for attempt in range(4):
        req = urllib.request.Request(BASE + path, data=data, method=method, headers={"content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                payload, status = json.loads(r.read() or b"{}"), r.status
        except urllib.error.HTTPError as e:
            payload, status = {}, e.code
        except Exception:  # noqa: BLE001 - timeouts, resets
            payload, status = {}, 0
        if status in (503, 429) and attempt < 3:
            RETRIES[status] += 1
            time.sleep(0.4 * 2 ** attempt + random.random() * 0.3)
            continue
        break
    return status, payload, (time.perf_counter() - t0) * 1000


def user(i, log, lock):
    def rec(op, status, ms, payload=None):
        with lock:
            log.append((op, status, ms, payload))

    s, p, ms = call("POST", "/demo", {"guests": GUESTS})
    rec("demo", s, ms)
    if s != 201:
        return
    eid = p["id"]
    s, p, ms = call("POST", f"/events/{eid}/solve")
    rec("solve", s, ms, p)
    if s != 200:
        return
    for r in range(ROUNDS):
        s, _, ms = call("POST", f"/events/{eid}/guests", {"guests": [{"name": f"Late {i}-{r}", "group": "Sharma family"}]})
        rec("add_guest", s, ms)
        s, p, ms = call("POST", f"/events/{eid}/resolve")
        rec("resolve", s, ms, p)


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else float("nan")


def run_level(n):
    log, lock = [], threading.Lock()
    t0 = time.perf_counter()
    with ThreadPoolExecutor(n) as ex:
        list(ex.map(lambda i: user(i, log, lock), range(n)))
    wall = time.perf_counter() - t0
    codes = Counter(s for _, s, _, _ in log)
    retried = dict(RETRIES); RETRIES.clear()
    by_op = defaultdict(list)
    for op, s, ms, _ in log:
        if s in (200, 201):
            by_op[op].append(ms)
    bad = [p for op, s, _, p in log if op in ("solve", "resolve") and s == 200 and not p.get("ok")]
    bad_plans = len(bad)
    if bad:
        print("  sample failure:", json.dumps(bad[0])[:200])
    moved = [p.get("moved_count", 0) for op, s, _, p in log if op == "resolve" and s == 200 and p.get("ok")]
    print(f"\n=== {n} concurrent users, {GUESTS} guests each: {len(log)} requests in {wall:.1f}s "
          f"({len(log) / wall:.1f} req/s) | final status {dict(sorted(codes.items()))} | retried after {retried or 'none'} | failed plans: {bad_plans}"
          f" | guests moved per re-plan (max): {max(moved) if moved else '-'}")
    print(f"{'operation':10} {'ok':>4} {'p50 ms':>8} {'p95 ms':>8} {'max ms':>8}")
    for op in ("demo", "solve", "add_guest", "resolve"):
        xs = by_op[op]
        if xs:
            print(f"{op:10} {len(xs):>4} {statistics.median(xs):>8.0f} {pct(xs, .95):>8.0f} {max(xs):>8.0f}")


if __name__ == "__main__":
    print(f"target {BASE}")
    for n in LEVELS:
        run_level(n)
        time.sleep(3)
