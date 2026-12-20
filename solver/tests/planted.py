"""Instances with a known valid plan and ZERO spare seats: the solver must find one."""
import random


def planted(n, tables, seed, together_p=0.6, apart=150):
    rng = random.Random(seed)
    guests = [{"id": f"g{i}", "name": f"G{i}", "group": f"F{i // 4}"} for i in range(n)]
    ids = [g["id"] for g in guests]
    rng.shuffle(ids)
    cuts = sorted(rng.sample(range(1, n), tables - 1))
    parts = [ids[a:b] for a, b in zip([0] + cuts, cuts + [n])]
    where = {g: t for t, p in enumerate(parts) for g in p}
    cons = []
    for p in parts:  # together chains inside a table
        i = 0
        while i < len(p) - 1:
            k = rng.randint(1, min(5, len(p) - 1 - i))
            if rng.random() < together_p:
                cons += [{"type": "together", "a": p[i], "b": p[i + j]} for j in range(1, k + 1)]
            i += k + 1
    while sum(c["type"] == "apart" for c in cons) < apart:  # apart across planted tables
        a, b = rng.sample(ids, 2)
        if where[a] != where[b]:
            cons.append({"type": "apart", "a": a, "b": b})
    tabs = [{"id": f"T{t + 1}", "capacity": len(p)} for t, p in enumerate(parts)]
    return {"guests": guests, "tables": tabs, "constraints": cons}
