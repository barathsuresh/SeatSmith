"""Synthetic wedding generator for tests and benchmarks (always feasible by construction)."""
import math
import random


def make_event(n, tables, seed=0, slack=1.12, extra_apart=None):
    rng = random.Random(seed)
    guests, fams, i = [], [], 0
    while i < n:
        size = min(rng.choice([2, 3, 4, 4, 5, 6, 8]), n - i)
        fam = []
        for j in range(size):
            tags = (["elder"] if j == 0 and rng.random() < 0.15 else []) + (["child"] if j == size - 1 and size > 3 and rng.random() < 0.4 else [])
            guests.append({"id": f"g{i}", "name": f"Guest {i}", "group": f"F{len(fams)}", "tags": tags})
            fam.append(f"g{i}")
            i += 1
        fams.append(fam)
    base = math.ceil(n / tables * slack)
    caps = [max(2, base + rng.choice([-1, 0, 0, 1])) for _ in range(tables)]
    while sum(caps) < math.ceil(n * slack):
        caps[rng.randrange(tables)] += 1
    cons, seen = [], set()

    def add(kind, a, b, w=1):
        key = (kind, min(a, b), max(a, b))
        if a != b and key not in seen:
            seen.add(key)
            cons.append({"id": f"c{len(cons)}", "type": kind, "a": a, "b": b, "weight": w})

    for fam in fams:
        if len(fam) >= 2:
            add("together", fam[0], fam[1])
        if len(fam) >= 4:
            add("together", fam[2], fam[3])
    grp = {g["id"]: g["group"] for g in guests}
    pick = lambda: rng.choice(guests)["id"]
    for _ in range(extra_apart if extra_apart is not None else max(4, n // 10)):
        a, b = pick(), pick()
        if grp[a] != grp[b]:  # same-family apart could contradict a together link
            add("apart", a, b)
    for _ in range(max(4, n // 8)):
        add("prefer_same", pick(), pick(), rng.choice([1, 1, 2]))
    for _ in range(max(2, n // 20)):
        add("prefer_apart", pick(), pick())
    return {"guests": guests, "tables": [{"id": f"T{k + 1}", "capacity": c} for k, c in enumerate(caps)], "constraints": cons}
