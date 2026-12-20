"""Warm tables: guests tagged `elder` softly prefer tables marked warm (away from the draught)."""
import copy

from seatsmith import resolve, solve, verify
from seatsmith.gen import make_event


def room(elders, others, caps, warm=(), extra=()):
    """Each elder has their own family and `others` is spread across those families, so without the
    warm bonus the elders would be scattered by family ties rather than gathered at warm tables."""
    guests = [{"id": f"e{i}", "name": f"Elder {i}", "group": f"F{i}", "tags": ["elder"]} for i in range(elders)]
    guests += [{"id": f"o{i}", "name": f"Other {i}", "group": f"F{i % max(elders, 1)}"} for i in range(others)]
    tables = [{"id": f"T{i + 1}", "capacity": c, "warm": (i + 1) in warm} for i, c in enumerate(caps)]
    return {"guests": guests, "tables": tables, "constraints": list(extra)}


def warm_elders(d, r):
    warm = {t["id"] for t in d["tables"] if t["warm"]}
    return sum(r["assignment"][g["id"]] in warm for g in d["guests"] if "elder" in g.get("tags", []))


def test_elders_fill_the_warm_table_when_it_has_room():
    d = room(elders=3, others=9, caps=[4, 4, 4, 4], warm={1})
    d_off = {**d, "warm_weight": 0}
    assert warm_elders(d_off, solve(d_off)) < 3  # without the bonus, family ties keep the elders apart
    r = solve(d)
    assert r["ok"] and verify(d, r["assignment"]) == []
    assert warm_elders(d, r) == 3
    assert r["score"]["elders"] == 3 and r["score"]["elders_warm"] == 3 and r["score"]["warm_tables"] == 1


def test_scarce_warm_seats_are_all_used_by_elders():
    d = room(elders=6, others=6, caps=[3, 3, 3, 3], warm={1})  # only 3 warm seats for 6 elders
    d_off = {**d, "warm_weight": 0}
    assert warm_elders(d_off, solve(d_off)) < 3
    r = solve(d)
    assert r["ok"] and verify(d, r["assignment"]) == []
    assert warm_elders(d, r) == 3  # the warm table is full of elders, none wasted on others


def test_hard_rules_beat_warmth():
    # Elders 0 and 1 must not share a table, and the warm table fits only one of them.
    d = room(elders=2, others=4, caps=[3, 3], warm={1}, extra=[{"type": "apart", "a": "e0", "b": "e1"}])
    r = solve(d)
    assert r["ok"] and verify(d, r["assignment"]) == []
    assert warm_elders(d, r) == 1


def test_oversized_together_group_is_not_forced_warm():
    together = [{"type": "together", "a": "e0", "b": f"e{i}"} for i in range(1, 4)]
    d = room(elders=4, others=4, caps=[3, 5], warm={1}, extra=together)  # the 4 elders cannot fit warm T1 (3 seats)
    r = solve(d)
    assert r["ok"] and verify(d, r["assignment"]) == []
    assert warm_elders(d, r) == 0


def test_no_warm_tables_or_no_elders_changes_nothing():
    d = make_event(60, 8, seed=3)
    plain = solve(d)
    tagged = copy.deepcopy(d)
    for g in tagged["guests"][:10]:
        g["tags"] = ["elder"]
    assert solve(tagged)["assignment"] == plain["assignment"]  # elders but no warm tables
    warm_only = copy.deepcopy(d)
    for g in warm_only["guests"]:
        g["tags"] = [t for t in g.get("tags", []) if t != "elder"]
    warm_only["tables"][0]["warm"] = True
    r = solve(warm_only)
    assert r["ok"] and r["score"]["elders"] == 0


def test_new_elder_gets_a_warm_seat_without_moving_others():
    d = room(elders=2, others=6, caps=[4, 4, 4], warm={1})
    prev = solve(d)["assignment"]
    d2 = copy.deepcopy(d)
    d2["guests"].append({"id": "late", "name": "Late Elder", "group": "A", "tags": ["elder"]})
    r = resolve(d2, prev)
    assert r["ok"] and verify(d2, r["assignment"]) == []
    assert r["assignment"]["late"] == "T1"
    assert r["moved_count"] <= 2  # at most a swap to make the warm seat free


def test_marking_a_table_warm_moves_only_what_is_needed():
    d = make_event(80, 10, seed=2)
    for g in d["guests"][:12]:
        g["tags"] = ["elder"]
    prev = solve(d)["assignment"]
    d2 = copy.deepcopy(d)
    d2["tables"][0]["warm"] = True
    d2["tables"][1]["warm"] = True
    r = resolve(d2, prev)
    assert r["ok"] and verify(d2, r["assignment"]) == []
    assert r["moved_count"] <= 2 * 12  # only elders swapping into warm seats (and the guests they trade with)
    assert r["score"]["elders_warm"] >= min(12, 24) // 2


def test_new_elder_displaces_one_guest_from_a_full_warm_table():
    """The move penalty plus a family wish used to outweigh warmth, so late elders stayed at cold tables."""
    d = room(elders=0, others=7, caps=[4, 4], warm={1})
    prev = {f"o{i}": "T1" if i < 4 else "T2" for i in range(7)}  # warm T1 is full, T2 has one free seat
    d["guests"].append({"id": "late", "name": "Late Elder", "group": "New", "tags": ["elder"]})
    d["constraints"].append({"type": "prefer_same", "a": "late", "b": "o5", "weight": 1.5})
    r = resolve(d, prev)
    assert r["ok"] and verify(d, r["assignment"]) == []
    assert r["assignment"]["late"] == "T1" and r["moved_count"] <= 2
    again = resolve(d, r["assignment"])
    assert again["moved_count"] == 0  # settled: the next re-plan does not undo it


def test_new_apart_rule_moves_the_other_guest_not_the_warm_elder():
    family = lambda ids, g: [{"id": i, "name": i, "group": g} for i in ids]
    d = {"guests": [{"id": "e", "name": "e", "group": "G", "tags": ["elder"]}] + family(["m"], "M")
                   + family(["g0", "g1", "g2"], "G") + family(["f0", "f1"], "F"),
         "tables": [{"id": "T1", "capacity": 2, "warm": True}, {"id": "T2", "capacity": 4}, {"id": "T3", "capacity": 4}],
         "constraints": [{"type": "apart", "a": "m", "b": "g0"}, {"type": "apart", "a": "e", "b": "m"}]}
    prev = {"e": "T1", "m": "T1", "g0": "T3", "g1": "T3", "g2": "T3", "f0": "T2", "f1": "T2"}
    r = resolve(d, prev)
    assert r["ok"] and verify(d, r["assignment"]) == []
    assert r["assignment"]["e"] == "T1" and r["moved_count"] == 1
