"""Step Functions task handlers: Load -> (Solve | Resolve) -> Save. Event data and plans travel packed (see common.pack)."""
import json
import os
import time

from botocore.exceptions import ClientError

from common import get_plan, load_event, pack, pk, plan_sk, table, ttl, unpack, warm
from seatsmith import resolve, solve

LIMIT = lambda: float(os.environ.get("SOLVER_TIME_LIMIT", "1.0"))  # noqa: E731


def step_load(event, _ctx):
    if warm(event):
        return {"warm": True}
    meta, data = load_event(event["eventId"])
    previous = None
    if event.get("mode") == "resolve":
        plan = get_plan(event["eventId"], meta.get("activeVersion"))
        previous = plan["assignment"] if plan else None
    return {"eventId": event["eventId"], "mode": event.get("mode", "solve"), "input": pack({"data": data, "previous": previous}),
            "useResolve": previous is not None, "rev": meta.get("rev", 0)}


def step_solve(event, _ctx):
    if warm(event):
        return {"warm": True}
    return pack(solve(unpack(event["input"])["data"], time_limit=LIMIT()))


def step_resolve(event, _ctx):
    if warm(event):
        return {"warm": True}
    i = unpack(event["input"])
    return pack(resolve(i["data"], i["previous"], time_limit=LIMIT()))


def step_save(event, _ctx):
    if warm(event):
        return {"warm": True}
    res, eid = unpack(event["result"]), event["eventId"]
    if not res["ok"]:
        return {"plan": pack(res)}  # conflicts are an answer, not something to store
    meta = {"PK": pk(eid), "SK": "META"}
    ver = int(table().update_item(Key=meta, UpdateExpression="ADD planCounter :one", ExpressionAttributeValues={":one": 1},
                                  ReturnValues="UPDATED_NEW")["Attributes"]["planCounter"])
    rev = int(event["rev"])
    res = {**res, "version": ver, "mode": event["mode"], "rev": rev, "createdAt": int(time.time())}
    table().put_item(Item={"PK": pk(eid), "SK": plan_sk(ver), "version": ver, "body": json.dumps(res), "ttl": ttl()})
    try:  # a plan built from older data, or an older save of the same data, never replaces the active plan
        table().update_item(Key=meta, UpdateExpression="SET activeVersion = :v, activeRev = :r",
                            ConditionExpression="attribute_not_exists(activeRev) OR activeRev < :r OR (activeRev = :r AND activeVersion < :v)",
                            ExpressionAttributeValues={":v": ver, ":r": rev})
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        res["stale"] = True  # saved for history, not active: the caller should reload the event
    return {"plan": pack(res)}
