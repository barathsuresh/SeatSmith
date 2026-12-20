import copy
import random

from seatsmith import resolve, solve, verify
from seatsmith.gen import make_event

HANDFUL = 5


def base(n=80, t=10, seed=1):
    d = make_event(n, t, seed=seed)
    r = solve(d)
    assert r["ok"]
    return d, r["assignment"]


def test_add_guest_moves_nobody_existing():
    d, prev = base()
    d2 = copy.deepcopy(d)
    d2["guests"].append({"id": "new", "name": "New", "group": "F0"})
    r = resolve(d2, prev)
    assert r["ok"] and verify(d2, r["assignment"]) == []
    assert r["moved_count"] <= HANDFUL and [a["guest"] for a in r["added"]] == ["new"]


def test_remove_guest_moves_nobody():
    d, prev = base()
    d2 = copy.deepcopy(d)
    gone = d2["guests"].pop(5)["id"]
    d2["constraints"] = [c for c in d2["constraints"] if gone not in (c["a"], c["b"])]
    r = resolve(d2, prev)
    assert r["ok"] and r["moved_count"] == 0


def test_new_apart_for_tablemates_moves_a_handful():
    d, prev = base()
    by_t = {}
    for gid, t in prev.items():
        by_t.setdefault(t, []).append(gid)
    pair = next((a, b) for ids in by_t.values() for a in ids for b in ids
                if a < b and not any(c["type"] == "together" and {c["a"], c["b"]} == {a, b} for c in d["constraints"])
                and d["guests"][int(a[1:])]["group"] != d["guests"][int(b[1:])]["group"])
    d2 = copy.deepcopy(d)
    d2["constraints"].append({"id": "new", "type": "apart", "a": pair[0], "b": pair[1]})
    r = resolve(d2, prev)
    assert r["ok"] and verify(d2, r["assignment"]) == []
    assert 1 <= r["moved_count"] <= HANDFUL


def test_ejection_when_every_table_full():
    # 3 tables x 2 seats, 5 seated; add a guest who must avoid the only free-seat table's occupant
    d = {"guests": [{"id": x, "name": x, "group": x} for x in "abcde"],
         "tables": [{"id": f"T{i}", "capacity": 2} for i in (1, 2, 3)], "constraints": []}
    prev = {"a": "T1", "b": "T1", "c": "T2", "d": "T2", "e": "T3"}
    d["guests"].append({"id": "f", "name": "f", "group": "f"})
    d["constraints"].append({"type": "apart", "a": "f", "b": "e"})
    r = resolve(d, prev)
    assert r["ok"] and verify(d, r["assignment"]) == []
    assert r["moved_count"] <= 2


def test_resolve_infeasible_reports_conflict():
    d, prev = base(20, 4)
    d2 = copy.deepcopy(d)
    d2["constraints"] += [{"type": "apart", "a": "g0", "b": "g1"}] if False else []
    d2["tables"] = d2["tables"][:1]
    r = resolve(d2, prev)
    assert not r["ok"] and r["conflicts"]


def test_many_single_changes_stay_small():
    d, prev = base(120, 14, seed=4)
    rng, worst = random.Random(3), 0
    for i in range(15):
        d2 = copy.deepcopy(d)
        d2["guests"].append({"id": f"n{i}", "name": "N", "group": f"F{rng.randrange(20)}"})
        for _ in range(2):
            d2["constraints"].append({"type": rng.choice(["prefer_same", "prefer_apart"]), "a": f"n{i}", "b": f"g{rng.randrange(120)}"})
        r = resolve(d2, prev)
        assert r["ok"] and verify(d2, r["assignment"]) == []
        worst = max(worst, r["moved_count"])
    assert worst <= HANDFUL
