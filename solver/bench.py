"""Benchmark: python bench.py   (50 / 200 / 400 guests; solve and one-guest re-solve)."""
import copy
import statistics
import time

from seatsmith import resolve, solve, verify
from seatsmith.gen import make_event

CASES = [(50, 5), (200, 20), (400, 40)]
RUNS = 5


def main():
    print(f"{'guests':>6} {'tables':>6} {'cons':>5} | {'solve ms (med/max)':>20} | {'resolve ms (med/max)':>21} | {'moved (max)':>11} | valid")
    for n, t in CASES:
        d = make_event(n, t, seed=n)
        solves, resolves, moved, valid = [], [], [], True
        for i in range(RUNS):
            t0 = time.perf_counter()
            r = solve(d, seed=i)
            solves.append((time.perf_counter() - t0) * 1000)
            valid &= r["ok"] and not verify(d, r["assignment"])
            d2 = copy.deepcopy(d)
            d2["guests"].append({"id": "late", "name": "Late", "group": f"F{i}"})
            d2["constraints"].append({"type": "apart", "a": "late", "b": "g0"})
            t0 = time.perf_counter()
            r2 = resolve(d2, r["assignment"], seed=i)
            resolves.append((time.perf_counter() - t0) * 1000)
            valid &= r2["ok"] and not verify(d2, r2["assignment"])
            moved.append(r2["moved_count"])
        print(f"{n:>6} {t:>6} {len(d['constraints']):>5} | {statistics.median(solves):>9.0f} /{max(solves):>8.0f} | "
              f"{statistics.median(resolves):>10.0f} /{max(resolves):>8.0f} | {max(moved):>11} | {valid}")


if __name__ == "__main__":
    main()
