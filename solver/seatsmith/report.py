"""Independent plan verification and result assembly (works on guests, not blobs)."""
from collections import defaultdict


def verify(data, assignment):
    """Hard-constraint violations of {guest_id: table_id}. Empty list = valid plan."""
    out = []
    cap = {t["id"]: int(t["capacity"]) for t in data["tables"]}
    load = defaultdict(int)
    for g in data["guests"]:
        t = assignment.get(g["id"])
        if t not in cap:
            out.append(f"{g['id']} has no valid table")
        else:
            load[t] += 1
    out += [f"table {t} over capacity ({n}/{cap[t]})" for t, n in load.items() if n > cap[t]]
    for k in data.get("constraints", []):
        same = assignment.get(k["a"]) == assignment.get(k["b"])
        if k["type"] == "together" and not same:
            out.append(f"{k['a']} and {k['b']} must sit together")
        if k["type"] == "apart" and same:
            out.append(f"{k['a']} and {k['b']} must not sit together")
    return out


def failure(conflicts, ms=0.0, **extra):
    return {"ok": False, "assignment": {}, "tables": {}, "conflicts": conflicts,
            "score": None, "unmet": [], "stats": {"ms": round(ms, 1), **extra}}


def build_result(p, at, ms, **stats):
    asg = {g: p.table_ids[at[b]] for b, mem in enumerate(p.blobs) for g in mem}
    bad = verify(p.data, asg)
    if bad:  # solver bug guard: never hand back an invalid plan
        return failure([{"code": "internal", "message": "; ".join(bad[:5]), "guests": []}], ms, **stats)
    idx = {t: i for i, t in enumerate(p.table_ids)}
    tables = {t: [] for t in p.table_ids}
    for g in p.guest_list:
        tables[asg[g["id"]]].append(g["id"])
    met_n = met_w = tot_w = 0.0
    unmet, soft_n = [], 0
    for k in p.cons:
        if k["type"] not in ("prefer_same", "prefer_apart"):
            continue
        soft_n += 1
        w = float(k.get("weight", 1))
        same = asg[k["a"]] == asg[k["b"]]
        ok = same if k["type"] == "prefer_same" else not same
        tot_w += w
        if ok:
            met_n += 1
            met_w += w
        else:
            unmet.append({"id": k.get("id"), "type": k["type"], "a": k["a"], "b": k["b"], "weight": w})
    by_group = defaultdict(list)
    for g in p.guest_list:
        if g.get("group"):
            by_group[g["group"]].append(idx[asg[g["id"]]])
    pairs = same_t = near_t = 0
    for ts in by_group.values():
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                pairs += 1
                d = abs(ts[i] - ts[j])
                same_t += d == 0
                near_t += d <= 1
    warm_ids = {t["id"] for t in p.table_list if t.get("warm")}
    elders = [g for g in p.guest_list if g["id"] in p.elders]
    score = {
        "elders": len(elders), "elders_warm": sum(asg[g["id"]] in warm_ids for g in elders) if warm_ids else 0,
        "warm_tables": len(warm_ids),
        "soft_met": int(met_n), "soft_total": soft_n,
        "soft_weight_met": met_w, "soft_weight_total": tot_w,
        "group_pairs": pairs, "group_same_table": same_t, "group_nearby": near_t,
    }
    return {"ok": True, "assignment": asg, "tables": tables, "conflicts": [], "score": score,
            "unmet": unmet, "stats": {"ms": round(ms, 1), "blobs": len(p.blobs), **stats}}
