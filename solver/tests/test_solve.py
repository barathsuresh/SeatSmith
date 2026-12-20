import random

from seatsmith import solve, verify
from seatsmith.engine import State
from seatsmith.gen import make_event
from seatsmith.model import Problem


def g(i, group="A"):
    return {"id": i, "name": i.upper(), "group": group}


def tables(*caps):
    return [{"id": f"T{k + 1}", "capacity": c} for k, c in enumerate(caps)]


def con(kind, a, b, w=1):
    return {"type": kind, "a": a, "b": b, "weight": w}


# -- validation: every failure explains itself ---------------------------------
def test_group_too_big():
    d = {"guests": [g("a"), g("b"), g("c")], "tables": tables(2, 2),
         "constraints": [con("together", "a", "b"), con("together", "b", "c")]}
    r = solve(d)
    assert not r["ok"] and r["conflicts"][0]["code"] == "group_too_big"
    assert "3 guests must sit together" in r["conflicts"][0]["message"]


def test_apart_inside_together_names_the_chain():
    d = {"guests": [g("a"), g("b"), g("c")], "tables": tables(5),
         "constraints": [con("together", "a", "b"), con("together", "b", "c"), con("apart", "a", "c")]}
    r = solve(d)
    assert r["conflicts"][0]["code"] == "apart_inside_together"
    assert "A - B - C" in r["conflicts"][0]["message"]


def test_not_enough_seats_and_bad_refs():
    assert solve({"guests": [g("a"), g("b")], "tables": tables(1)})["conflicts"][0]["code"] == "not_enough_seats"
    d = {"guests": [g("a")], "tables": tables(2), "constraints": [con("apart", "a", "zzz")]}
    assert solve(d)["conflicts"][0]["code"] == "unknown_guest"


def test_apart_clique_larger_than_tables_is_proven_infeasible():
    d = {"guests": [g("a"), g("b"), g("c")], "tables": tables(5, 5),
         "constraints": [con("apart", "a", "b"), con("apart", "b", "c"), con("apart", "a", "c")]}
    r = solve(d)
    assert not r["ok"] and r["conflicts"][0]["code"] == "no_plan"
    assert "No valid seating plan exists" in r["conflicts"][0]["message"]


# -- solving --------------------------------------------------------------------
def test_hard_constraints_hold_and_soft_met():
    d = {"guests": [g(x, "A" if x < "d" else "B") for x in "abcdef"], "tables": tables(3, 3),
         "constraints": [con("together", "a", "b"), con("apart", "a", "d"), con("prefer_same", "c", "e", 2)]}
    r = solve(d)
    assert r["ok"] and verify(d, r["assignment"]) == []
    assert r["score"]["soft_met"] == 1 and r["unmet"] == []


def test_tight_exact_packing():
    sizes = [5, 4, 4, 3, 3, 3, 2, 2]  # 26 guests into tables 9+9+8 exactly
    guests, cons, k = [], [], 0
    for s in sizes:
        ids = [f"x{k + j}" for j in range(s)]
        guests += [g(i, f"F{k}") for i in ids]
        cons += [con("together", ids[0], i) for i in ids[1:]]
        k += s
    d = {"guests": guests, "tables": tables(9, 9, 8), "constraints": cons}
    r = solve(d)
    assert r["ok"] and verify(d, r["assignment"]) == []


def test_empty_event():
    assert solve({"guests": [], "tables": tables(4)})["ok"]


def test_deterministic_for_seed():
    d = make_event(40, 6, seed=2)
    assert solve(d, seed=5)["assignment"] == solve(d, seed=5)["assignment"]


def test_random_instances_valid_or_explained():
    rng = random.Random(7)
    for s in range(25):
        n = rng.randint(5, 60)
        d = make_event(n, rng.randint(2, 8), seed=s, slack=rng.choice([1.0, 1.05, 1.2]), extra_apart=rng.randint(0, n))
        r = solve(d, time_limit=0.3)
        if r["ok"]:
            assert verify(d, r["assignment"]) == []
        else:
            assert r["conflicts"] and r["conflicts"][0]["message"]


def test_incremental_delta_equals_full_objective():
    p = Problem(make_event(60, 8, seed=3))
    rng, st = random.Random(1), None
    st = State(p)
    for b in range(len(p.blobs)):
        st.place(b, rng.randrange(p.T))
    for _ in range(300):
        b, t = rng.randrange(len(p.blobs)), rng.randrange(p.T)
        if t == st.at[b]:
            continue
        before, d = st.objective(), st.delta_move(b, t)
        st.move(b, t)
        assert abs(st.objective() - before - d) < 1e-9


def test_no_tables_message_is_plain():
    r = solve({"guests": [g("a"), g("b")], "tables": [], "constraints": []})
    assert r["conflicts"][0]["code"] == "no_tables" and "Add at least one table" in r["conflicts"][0]["message"]


def test_singular_group_message():
    d = {"guests": [g("a"), g("b")], "tables": tables(1), "constraints": [con("together", "a", "b")]}
    assert "2 guests must sit together" in solve(d)["conflicts"][0]["message"]
