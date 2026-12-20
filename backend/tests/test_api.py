import json
import os
import sys

import boto3
import pytest
from moto import mock_aws

SRC = os.path.join(os.path.dirname(__file__), "..", "dist")  # built package: handlers + seatsmith
sys.path.insert(0, SRC)


@pytest.fixture
def app(monkeypatch):
    for k, v in {"AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "x", "AWS_DEFAULT_REGION": "us-east-1",
                 "TABLE_NAME": "seatsmith-test", "SOLVER_TIME_LIMIT": "0.5"}.items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="seatsmith-test", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "PK", "AttributeType": "S"}, {"AttributeName": "SK", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}])
        import api, common, workflow
        common._table = None

        def state(data):  # Step Functions: JSON between states, at most 256 KB
            raw = json.dumps(data)
            assert len(raw.encode()) <= 262144, "States.DataLimitExceeded"
            return json.loads(raw)

        class FakeSfn:  # what the Express state machine does, in-process
            def start_sync_execution(self, stateMachineArn, input):
                s = state(workflow.step_load(json.loads(input), None))
                s["result"] = (workflow.step_resolve if s["useResolve"] else workflow.step_solve)(s, None)
                return {"status": "SUCCEEDED", "output": json.dumps(state(workflow.step_save(state(s), None)))}

        monkeypatch.setenv("STATE_MACHINE_ARN", "arn:fake")
        monkeypatch.setattr(api, "_sfn", FakeSfn())
        yield api


def call(api, route, path_params=None, body=None):
    r = api.handler({"routeKey": route, "pathParameters": path_params or {}, "body": json.dumps(body) if body is not None else None}, None)
    return r["statusCode"], json.loads(r["body"])


def test_full_flow_solve_then_resolve(app):
    st, ev = call(app, "POST /events", body={"name": "Test"})
    assert st == 201
    p = {"id": ev["id"]}
    assert call(app, "PUT /events/{id}/tables", p, {"count": 3, "capacity": 4})[0] == 200
    st, r = call(app, "POST /events/{id}/guests", p, [{"name": n, "group": "A" if i < 4 else "B"} for i, n in enumerate("abcdefgh")])
    ids = [g["id"] for g in r["guests"]]
    assert st == 201 and len(ids) == 8
    call(app, "POST /events/{id}/constraints", p, [{"type": "together", "a": ids[0], "b": ids[1]},
                                                  {"type": "apart", "a": ids[0], "b": ids[4]}])
    st, plan = call(app, "POST /events/{id}/solve", p)
    assert st == 200 and plan["ok"] and plan["version"] == 1
    a = plan["assignment"]
    assert a[ids[0]] == a[ids[1]] and a[ids[0]] != a[ids[4]]

    # change, then re-solve: nobody should move for one added guest
    st, g = call(app, "POST /events/{id}/guests", p, {"name": "late", "group": "A"})
    st, plan2 = call(app, "POST /events/{id}/resolve", p)
    assert plan2["ok"] and plan2["version"] == 2 and plan2["moved_count"] == 0 and len(plan2["added"]) == 1

    st, got = call(app, "GET /events/{id}", p)
    assert got["planVersion"] == 2 and got["plan"]["version"] == 2 and len(got["guests"]) == 9


def test_infeasible_returns_conflicts_not_error(app):
    _, ev = call(app, "POST /events", body={})
    p = {"id": ev["id"]}
    call(app, "PUT /events/{id}/tables", p, {"count": 2, "capacity": 2})
    _, r = call(app, "POST /events/{id}/guests", p, [{"name": x} for x in "abcde"])
    st, plan = call(app, "POST /events/{id}/solve", p)
    assert st == 200 and not plan["ok"] and plan["conflicts"][0]["code"] == "not_enough_seats"
    assert call(app, "GET /events/{id}", p)[1]["plan"] is None  # failures are not stored


def test_resolve_without_plan_falls_back_to_solve(app):
    _, ev = call(app, "POST /demo", body={"guests": 40})
    p = {"id": ev["id"]}
    st, plan = call(app, "POST /events/{id}/resolve", p)
    assert plan["ok"] and plan["mode"] == "resolve" and "moved" not in plan


def test_delete_guest_removes_its_constraints(app):
    _, ev = call(app, "POST /events", body={})
    p = {"id": ev["id"]}
    _, r = call(app, "POST /events/{id}/guests", p, [{"name": "a"}, {"name": "b"}, {"name": "c"}])
    a, b, c = (g["id"] for g in r["guests"])
    call(app, "POST /events/{id}/constraints", p, [{"type": "apart", "a": a, "b": b}, {"type": "prefer_same", "a": b, "b": c}])
    st, out = call(app, "DELETE /events/{id}/guests/{gid}", {**p, "gid": a})
    assert out["constraintsRemoved"] == 1
    assert len(call(app, "GET /events/{id}", p)[1]["constraints"]) == 1


def test_demo_400_guests_solves_in_budget(app):
    _, ev = call(app, "POST /demo", body={"guests": 400})
    assert ev["constraints"] >= 100
    st, plan = call(app, "POST /events/{id}/solve", {"id": ev["id"]})
    assert plan["ok"] and plan["stats"]["ms"] < 2000


@pytest.mark.parametrize("route,path,body,msg", [
    ("POST /events/{id}/guests", {}, {"name": ""}, "name is required"),
    ("POST /events/{id}/guests", {}, {"name": "x", "tags": "vip"}, "tags"),
    ("POST /events/{id}/constraints", {}, {"type": "nope", "a": "x", "b": "y"}, "type must be"),
    ("POST /events/{id}/constraints", {}, {"type": "apart", "a": "x", "b": "x"}, "two different"),
    ("PUT /events/{id}/tables", {}, {"count": 3, "capacity": 99}, "capacity"),
    ("PUT /events/{id}/tables", {}, {"count": 0, "capacity": 5}, "Between 1"),
    ("PUT /events/{id}/tables", {}, {"count": 10**12, "capacity": 5}, "Between 1"),
    ("PUT /events/{id}/tables", {}, {"count": 2}, "capacity must be"),
    ("PUT /events/{id}/tables", {}, {"tables": 5}, "Between 1"),
    ("PUT /events/{id}/tables", {}, {"tables": [5]}, "JSON object"),
    ("PUT /events/{id}/tables", {}, {"tables": [{"capacity": float("inf")}]}, "capacity must be"),
    ("PUT /events/{id}/tables", {}, [1], "JSON object"),
    ("POST /events/{id}/constraints", {}, {"type": "prefer_same", "a": "x", "b": "y", "weight": 10**400}, "weight must be"),
    ("POST /demo", {}, {"guests": "abc"}, "guests must be"),
    ("POST /demo", {}, [1], "JSON object"),
    ("POST /events", {}, [1], "JSON object"),
])
def test_validation(app, route, path, body, msg):
    _, ev = call(app, "POST /events", body={})
    st, out = call(app, route, {"id": ev["id"], **path}, body)
    assert st == 400 and msg in out["error"]


def test_unknown_event_and_route(app):
    assert call(app, "GET /events/{id}", {"id": "nope"})[0] == 404
    assert call(app, "POST /events/{id}/solve", {"id": "nope"})[0] == 404
    assert call(app, "GET /nothing")[0] == 404
    r = app.handler({"routeKey": "POST /events", "body": "{bad"}, None)
    assert r["statusCode"] == 400


def test_replacing_tables_never_puts_and_deletes_same_key(app, monkeypatch):
    # real DynamoDB rejects duplicate keys in one BatchWriteItem; moto does not, so check the call itself
    _, ev = call(app, "POST /events", body={})
    p = {"id": ev["id"]}
    call(app, "PUT /events/{id}/tables", p, {"count": 5, "capacity": 4})
    seen = []
    real = app._batch
    monkeypatch.setattr(app, "_batch", lambda items=(), deletes=(): (seen.append((items, deletes)), real(items, deletes)))
    for count in (3, 8):  # shrink, then grow
        call(app, "PUT /events/{id}/tables", p, {"count": count, "capacity": 4})
    for items, deletes in seen:
        assert not {i["SK"] for i in items} & {d["SK"] for d in deletes}
    assert [t["id"] for t in call(app, "GET /events/{id}", p)[1]["tables"]] == [f"T{i}" for i in range(1, 9)]
    assert len(seen[0][1]) == 2  # shrinking 5 -> 3 deletes exactly the two extra tables


# -- concurrent edits ---------------------------------------------------------
def _setup(app, n=8):
    _, ev = call(app, "POST /events", body={})
    p = {"id": ev["id"]}
    call(app, "PUT /events/{id}/tables", p, {"count": 3, "capacity": 4})
    call(app, "POST /events/{id}/guests", p, [{"name": f"g{i}", "group": "A"} for i in range(n)])
    return p


def test_every_change_bumps_the_revision_and_status_reports_it(app):
    p = _setup(app)
    st1 = call(app, "GET /events/{id}/status", p)[1]
    assert st1["rev"] == 2 and st1["planVersion"] == 0      # tables, then guests
    _, r = call(app, "POST /events/{id}/guests", p, {"name": "late"})
    assert r["rev"] == 3
    _, ev = call(app, "GET /events/{id}", p)
    assert ev["rev"] == 3 and call(app, "GET /events/{id}/status", p)[1]["rev"] == 3
    _, plan = call(app, "POST /events/{id}/solve", p)
    assert plan["rev"] == 3
    assert call(app, "GET /events/{id}/status", p)[1]["planVersion"] == 1


def test_plan_from_stale_data_never_replaces_a_fresher_one(app):
    import workflow
    p = _setup(app)
    a = workflow.step_load({"eventId": p["id"], "mode": "solve"}, None)        # window A reads rev 2
    call(app, "POST /events/{id}/guests", p, {"name": "added in window B"})    # B changes the event -> rev 3
    b = workflow.step_load({"eventId": p["id"], "mode": "solve"}, None)        # B plans from rev 3
    assert (a["rev"], b["rev"]) == (2, 3)
    b["result"] = workflow.step_solve(b, None)
    a["result"] = workflow.step_solve(a, None)
    saved_b = app.unpack(workflow.step_save(b, None)["plan"])    # B finishes first
    saved_a = app.unpack(workflow.step_save(a, None)["plan"])    # A finishes last, but from older data
    assert "stale" not in saved_b and saved_a["stale"] is True
    got = call(app, "GET /events/{id}", p)[1]
    assert got["plan"]["version"] == saved_b["version"] and got["plan"]["rev"] == 3
    assert len(got["plan"]["assignment"]) == 9  # includes the guest A never saw


def test_same_data_later_save_wins_and_earlier_does_not_regress(app):
    import workflow
    p = _setup(app)
    a = workflow.step_load({"eventId": p["id"], "mode": "solve"}, None)
    b = workflow.step_load({"eventId": p["id"], "mode": "solve"}, None)
    for s in (a, b):
        s["result"] = workflow.step_solve(s, None)
    va = app.unpack(workflow.step_save(a, None)["plan"])["version"]
    vb = app.unpack(workflow.step_save(b, None)["plan"])["version"]
    assert vb > va and call(app, "GET /events/{id}", p)[1]["plan"]["version"] == vb


def test_plan_computed_before_an_edit_is_active_but_flagged_as_behind(app):
    import workflow
    p = _setup(app)
    call(app, "POST /events/{id}/solve", p)
    s = workflow.step_load({"eventId": p["id"], "mode": "resolve"}, None)
    call(app, "POST /events/{id}/constraints", p, {"type": "apart", "a": "x", "b": "y"})  # rev moves on
    s["result"] = workflow.step_resolve(s, None)
    saved = app.unpack(workflow.step_save(s, None)["plan"])
    assert "stale" not in saved                       # still the freshest plan anyone has
    ev = call(app, "GET /events/{id}", p)[1]
    assert ev["plan"]["rev"] < ev["rev"]              # the UI uses this to show "changes not planned yet"


def test_workflow_steps_answer_warmup_pings_without_work(app):
    import workflow
    for fn in (workflow.step_load, workflow.step_solve, workflow.step_resolve, workflow.step_save):
        assert fn({"warmup": True}, None) == {"warm": True}


def test_api_warmup_runs_a_noop_workflow_execution(app, monkeypatch):
    calls = []
    class FakeSfn:
        def start_sync_execution(self, **kw): calls.append(kw)
    monkeypatch.setattr(app, "_sfn", FakeSfn())
    monkeypatch.setenv("STATE_MACHINE_ARN", "arn:fake")
    assert app.handler({"warmup": True}, None) == {"warm": True}
    assert calls and json.loads(calls[0]["input"]) == {"warmup": True}


# -- warm tables ---------------------------------------------------------------
def test_warm_tables_are_stored_returned_and_used_by_the_solver(app):
    _, ev = call(app, "POST /events", body={})
    p = {"id": ev["id"]}
    s, r = call(app, "PUT /events/{id}/tables", p, {"tables": [{"capacity": 4, "warm": True}, {"capacity": 4}, {"capacity": 4}]})
    assert s == 200 and [t["warm"] for t in r["tables"]] == [True, False, False]
    guests = [{"name": f"Elder {i}", "group": f"F{i}", "tags": ["elder"]} for i in range(3)]
    guests += [{"name": f"Other {i}", "group": f"F{i % 3}"} for i in range(9)]
    call(app, "POST /events/{id}/guests", p, guests)
    assert [t["warm"] for t in call(app, "GET /events/{id}", p)[1]["tables"]] == [True, False, False]
    s, plan = call(app, "POST /events/{id}/solve", p)
    assert s == 200 and plan["ok"]
    assert plan["score"]["elders"] == 3 and plan["score"]["elders_warm"] == 3 and plan["score"]["warm_tables"] == 1


def test_warm_flag_must_be_a_real_boolean_and_defaults_off(app):
    _, ev = call(app, "POST /events", body={})
    p = {"id": ev["id"]}
    _, r = call(app, "PUT /events/{id}/tables", p, {"count": 2, "capacity": 5})
    assert [t["warm"] for t in r["tables"]] == [False, False]
    _, r = call(app, "PUT /events/{id}/tables", p, {"tables": [{"capacity": 5, "warm": "yes"}, {"capacity": 5, "warm": 1}]})
    assert [t["warm"] for t in r["tables"]] == [False, False]  # only an actual true counts


def test_demo_wedding_has_warm_tables_and_elders_sit_there(app):
    _, d = call(app, "POST /demo", body={"guests": 200})
    ev = call(app, "GET /events/{id}", {"id": d["id"]})[1]
    warm = [t["id"] for t in ev["tables"] if t["warm"]]
    assert len(warm) == max(1, len(ev["tables"]) // 10)
    _, plan = call(app, "POST /events/{id}/solve", {"id": d["id"]})
    assert plan["ok"] and plan["score"]["elders"] > 0
    assert plan["score"]["elders_warm"] >= plan["score"]["elders"] - 2  # the demo is random: a strong wish may keep one out


def test_event_at_the_advertised_limits_can_be_planned_and_replanned(app):
    import random
    rng = random.Random(1)
    _, ev = call(app, "POST /events", body={})
    p = {"id": ev["id"]}
    call(app, "PUT /events/{id}/tables", p, {"count": 100, "capacity": 11})
    gs = call(app, "POST /events/{id}/guests", p, [{"name": f"Guest Number {i}", "group": f"Family {i // 6}"} for i in range(1000)])[1]["guests"]
    ids = [g["id"] for g in gs]
    rules = [dict(zip("ab", rng.sample(ids, 2)), type="prefer_same") for _ in range(2000)]  # most cannot be met: the biggest plan
    assert call(app, "POST /events/{id}/constraints", p, rules)[0] == 201
    for route in ("solve", "resolve"):
        st, plan = call(app, f"POST /events/{{id}}/{route}", p)
        assert st == 200 and plan["ok"] and len(plan["assignment"]) == 1000
    assert call(app, "POST /events/{id}/guests", p, {"name": "one too many"})[0] == 400
    assert call(app, "GET /events/{id}", p)[1]["plan"]["version"] == 2
