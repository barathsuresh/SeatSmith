"""Public entry points: solve() and resolve(). Pure functions, JSON in / JSON out."""
import random
import time

from .engine import State, build_plan, local_search
from .model import Problem
from .report import build_result, failure


def solve(data, time_limit=1.0, seed=0):
    t0 = time.perf_counter()
    p = Problem(data)
    if p.conflicts:
        return failure(p.conflicts, (time.perf_counter() - t0) * 1000)
    rng = random.Random(seed)
    st = State(p)
    # hard instances may search up to 2x the budget; easy ones finish at once and a proven-impossible one returns early
    ok, conflicts, nodes = build_plan(p, st, rng, t0 + time_limit * 2)
    if not ok:
        return failure(conflicts, (time.perf_counter() - t0) * 1000, nodes=nodes)
    steps = local_search(st, rng, t0 + time_limit)
    return build_result(p, st.at, (time.perf_counter() - t0) * 1000, nodes=nodes, search_steps=steps)


def _diff(previous, assignment, p):
    names = p.name
    moved = [{"guest": g, "name": names[g], "from": previous[g], "to": t}
             for g, t in assignment.items() if g in previous and previous[g] != t]
    added = [{"guest": g, "name": names[g], "to": t} for g, t in assignment.items() if g not in previous]
    return moved, added


def resolve(data, previous, lam=0.75, time_limit=1.0, seed=0):
    """Re-plan `data` (already containing the change) keeping guests where `previous` seated them.

    lam = score a guest must gain to justify moving; higher = fewer moves.
    """
    from .resolve import repair

    t0 = time.perf_counter()
    p = Problem(data)
    if p.conflicts:
        return failure(p.conflicts, (time.perf_counter() - t0) * 1000)
    rng = random.Random(seed)
    st, mode, nodes = repair(p, previous, lam, rng, t0 + time_limit)
    if st is None:
        return failure(mode, (time.perf_counter() - t0) * 1000, nodes=nodes)
    steps = local_search(st, rng, t0 + time_limit, patience=8000)
    res = build_result(p, st.at, (time.perf_counter() - t0) * 1000, mode=mode, nodes=nodes, search_steps=steps)
    if res["ok"]:
        res["moved"], res["added"] = _diff(previous, res["assignment"], p)
        res["moved_count"] = len(res["moved"])
    return res
