"""HTTP API Lambda (API Gateway HTTP API, payload v2). One function, routed by routeKey."""
import base64
import json
import logging
import os
import time
import uuid
from decimal import Decimal

import boto3

import demo
from common import (MAX_CONSTRAINTS, MAX_GUESTS, MAX_TABLES, HttpError, bump_rev, count, from_ddb, get_meta, get_plan,
                    load_event, pk, query, table, ttl, unpack, warm)

log = logging.getLogger()
log.setLevel(logging.INFO)
HARD_SOFT = ("together", "apart", "prefer_same", "prefer_apart")
MAX_BODY = 1_000_000
_sfn = None


# -- input validation --------------------------------------------------------
def _text(v, field, n, required=True):
    if v in (None, ""):
        if required:
            raise HttpError(400, f"{field} is required")
        return None
    if not isinstance(v, str) or len(v.strip()) == 0 or len(v) > n:
        raise HttpError(400, f"{field} must be text up to {n} characters")
    return v.strip()


def _object(body):
    if not isinstance(body, dict):
        raise HttpError(400, "Send a JSON object")
    return body


def _items(body, key):
    items = body.get(key) if isinstance(body, dict) and key in body else body
    items = items if isinstance(items, list) else [items]
    if not items or not all(isinstance(i, dict) for i in items):
        raise HttpError(400, f"Send an object or a list of objects (or {{\"{key}\": [...]}})")
    return items


def _int(v, field):
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        raise HttpError(400, f"{field} must be a whole number")


def _new_id(prefix):
    return prefix + uuid.uuid4().hex[:8]


def _batch(items=(), deletes=()):
    with table().batch_writer() as w:
        for it in items:
            w.put_item(Item=it)
        for k in deletes:
            w.delete_item(Key=k)


# -- routes ------------------------------------------------------------------
def create_event(_p, body):
    eid = uuid.uuid4().hex[:10]
    name = _text(_object(body).get("name"), "name", 80, required=False) or "My wedding"
    table().put_item(Item={"PK": pk(eid), "SK": "META", "name": name, "activeVersion": 0, "planCounter": 0,
                           "createdAt": int(time.time()), "ttl": ttl()})
    return 201, {"id": eid, "name": name}


def create_demo(_p, body):
    n = _int(_object(body).get("guests", 300), "guests")
    if not 10 <= n <= 400:
        raise HttpError(400, "guests must be between 10 and 400")
    d = demo.build(n)
    eid = uuid.uuid4().hex[:10]
    ids = {g["id"]: _new_id("g") for g in d["guests"]}
    now, t = int(time.time()), ttl()
    rows = [{"PK": pk(eid), "SK": "META", "name": "Demo wedding", "activeVersion": 0, "planCounter": 0, "rev": 1, "createdAt": now, "ttl": t}]
    rows += [{"PK": pk(eid), "SK": f"GUEST#{ids[g['id']]}", "id": ids[g["id"]], "name": g["name"], "group": g["group"],
              "tags": g["tags"], "seq": now * 10**9 + i, "ttl": t} for i, g in enumerate(d["guests"])]
    rows += [{"PK": pk(eid), "SK": f"TABLE#{i:03d}", "id": tb["id"], "capacity": tb["capacity"], "warm": bool(tb.get("warm")),
              "pos": i, "ttl": t} for i, tb in enumerate(d["tables"])]
    for c in d["constraints"]:
        cid = _new_id("c")
        rows.append({"PK": pk(eid), "SK": f"CON#{cid}", "id": cid, "type": c["type"], "a": ids[c["a"]], "b": ids[c["b"]],
                     "weight": c["weight"], "ttl": t})
    _batch(rows)
    return 201, {"id": eid, "guests": len(d["guests"]), "tables": len(d["tables"]), "constraints": len(d["constraints"])}


def get_event(p, _b):
    meta, data = load_event(p["id"])
    plan = get_plan(p["id"], meta.get("activeVersion"))
    return {"id": p["id"], "name": meta["name"], **data, "plan": plan, "planVersion": meta.get("activeVersion", 0), "rev": meta.get("rev", 0)}


def event_status(p, _b):
    """Cheap poll: lets a client notice changes made in another window without reloading everything."""
    m = get_meta(p["id"])
    return {"rev": m.get("rev", 0), "planVersion": m.get("activeVersion", 0)}


def put_tables(p, body):
    get_meta(p["id"])
    tables = _object(body).get("tables")
    n = _int(body.get("count"), "count") if tables is None else len(tables) if isinstance(tables, list) else 0
    if not 1 <= n <= MAX_TABLES:  # checked before building the list: count can be any number
        raise HttpError(400, f"Between 1 and {MAX_TABLES} tables")
    if tables is None:
        tables = [{"capacity": body.get("capacity")}] * n
    caps, warm = [], []
    for t in tables:
        cap = _int(_object(t).get("capacity"), "Table capacity")
        if not 1 <= cap <= 50:
            raise HttpError(400, "Table capacity must be between 1 and 50")
        caps.append(cap)
        warm.append(t.get("warm") is True)  # away from the draught: elders prefer these tables
    t = ttl()
    rows = [{"PK": pk(p["id"]), "SK": f"TABLE#{i:03d}", "id": f"T{i + 1}", "capacity": c, "warm": warm[i], "pos": i, "ttl": t}
            for i, c in enumerate(caps)]
    keep = {r["SK"] for r in rows}  # BatchWriteItem rejects a key that is both put and deleted
    stale = [{"PK": r["PK"], "SK": r["SK"]} for r in query(p["id"], "TABLE#", "TABLE#~", ProjectionExpression="PK, SK")
             if r["SK"] not in keep]
    _batch(rows, stale)
    return {"tables": [{"id": f"T{i + 1}", "capacity": c, "warm": warm[i]} for i, c in enumerate(caps)], "rev": bump_rev(p["id"])}


def add_guests(p, body):
    get_meta(p["id"])
    items = _items(body, "guests")
    if count(p["id"], "GUEST#") + len(items) > MAX_GUESTS:
        raise HttpError(400, f"At most {MAX_GUESTS} guests per event")
    now, t, rows = time.time_ns(), ttl(), []
    for i, g in enumerate(items):
        tags = g.get("tags") or []
        if not isinstance(tags, list) or len(tags) > 5 or not all(isinstance(x, str) and len(x) <= 20 for x in tags):
            raise HttpError(400, "tags must be a list of up to 5 short strings")
        gid = _new_id("g")
        rows.append({"PK": pk(p["id"]), "SK": f"GUEST#{gid}", "id": gid, "name": _text(g.get("name"), "name", 80),
                     "group": _text(g.get("group"), "group", 60, required=False) or "", "tags": tags, "seq": now + i, "ttl": t})
    _batch(rows)
    return 201, {"guests": [{k: r[k] for k in ("id", "name", "group", "tags")} for r in rows], "rev": bump_rev(p["id"])}


def delete_guest(p, _b):
    get_meta(p["id"])
    gid = p["gid"]
    drop = [{"PK": pk(p["id"]), "SK": f"GUEST#{gid}"}]
    drop += [{"PK": r["PK"], "SK": r["SK"]} for r in query(p["id"], "CON#", "CON#~") if gid in (r["a"], r["b"])]
    _batch(deletes=drop)
    return {"deleted": gid, "constraintsRemoved": len(drop) - 1, "rev": bump_rev(p["id"])}


def add_constraints(p, body):
    get_meta(p["id"])
    items = _items(body, "constraints")
    if count(p["id"], "CON#") + len(items) > MAX_CONSTRAINTS:
        raise HttpError(400, f"At most {MAX_CONSTRAINTS} constraints per event")
    t, rows = ttl(), []
    for c in items:
        kind, a, b = c.get("type"), c.get("a"), c.get("b")
        if kind not in HARD_SOFT:
            raise HttpError(400, f"type must be one of {', '.join(HARD_SOFT)}")
        _text(a, "a", 40)
        _text(b, "b", 40)
        if a == b:
            raise HttpError(400, "A constraint needs two different guests")
        try:
            w = float(c.get("weight", 1))
        except (TypeError, ValueError, OverflowError):
            raise HttpError(400, "weight must be a number")
        if not 0.01 <= w <= 100:
            raise HttpError(400, "weight must be between 0.01 and 100")
        cid = _new_id("c")
        rows.append({"PK": pk(p["id"]), "SK": f"CON#{cid}", "id": cid, "type": kind, "a": a, "b": b, "weight": Decimal(str(w)), "ttl": t})
    _batch(rows)
    return 201, {"constraints": [from_ddb({k: r[k] for k in ("id", "type", "a", "b", "weight")}) for r in rows], "rev": bump_rev(p["id"])}


def delete_constraint(p, _b):
    get_meta(p["id"])
    _batch(deletes=[{"PK": pk(p["id"]), "SK": f"CON#{p['cid']}"}])
    return {"deleted": p["cid"], "rev": bump_rev(p["id"])}


def sfn_client():
    global _sfn
    _sfn = _sfn or boto3.client("stepfunctions")
    return _sfn


def start_workflow(event_id, mode):
    """Run the Express state machine synchronously and return its output dict."""
    r = sfn_client().start_sync_execution(stateMachineArn=os.environ["STATE_MACHINE_ARN"],
                                  input=json.dumps({"eventId": event_id, "mode": mode}))
    if r["status"] != "SUCCEEDED":
        log.error("workflow %s: %s %s", r["status"], r.get("error"), r.get("cause"))
        raise HttpError(502, "Planner failed, please retry")
    out = json.loads(r["output"])
    return unpack(out["plan"]) if "plan" in out else out  # the Failed state answers in plain JSON


def _plan(mode):
    def run(p, _b):
        get_meta(p["id"])
        return start_workflow(p["id"], mode)
    return run


ROUTES = {
    "POST /events": create_event,
    "POST /demo": create_demo,
    "GET /events/{id}": get_event,
    "GET /events/{id}/status": event_status,
    "PUT /events/{id}/tables": put_tables,
    "POST /events/{id}/guests": add_guests,
    "DELETE /events/{id}/guests/{gid}": delete_guest,
    "POST /events/{id}/constraints": add_constraints,
    "DELETE /events/{id}/constraints/{cid}": delete_constraint,
    "POST /events/{id}/solve": _plan("solve"),
    "POST /events/{id}/resolve": _plan("resolve"),
}


def handler(event, _ctx):
    if warm(event):
        sfn_client().start_sync_execution(stateMachineArn=os.environ["STATE_MACHINE_ARN"], input='{"warmup": true}')  # warms Step Functions + Load
        return {"warm": True}
    try:
        fn = ROUTES.get(event["routeKey"])
        if not fn:
            raise HttpError(404, "Not found")
        raw = event.get("body") or ""
        if len(raw) > MAX_BODY:
            raise HttpError(413, "Request too large")
        try:
            if event.get("isBase64Encoded"):
                raw = base64.b64decode(raw).decode()
            body = json.loads(raw) if raw else {}
        except ValueError:
            raise HttpError(400, "Body must be valid JSON")
        out = fn(event.get("pathParameters") or {}, body)
        status, payload = out if isinstance(out, tuple) else (200, out)
    except HttpError as e:
        status, payload = e.status, {"error": e.message}
    except Exception:  # noqa: BLE001 - never leak internals
        log.exception("unhandled")
        status, payload = 500, {"error": "Internal error"}
    return {"statusCode": status, "headers": {"content-type": "application/json"}, "body": json.dumps(payload, default=str)}
