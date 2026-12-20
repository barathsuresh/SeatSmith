"""Shared DynamoDB helpers. Single table: PK=EVENT#<id>, SK=META | TABLE#nnn | GUEST#id | CON#id | PLAN#nnnnnn."""
import base64
import json
import os
import time
import zlib
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

TTL_SECONDS = 7 * 86400  # demo data expires on its own
MAX_GUESTS, MAX_CONSTRAINTS, MAX_TABLES = 1000, 2000, 100
_table = None


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return _table


def pk(event_id):
    return f"EVENT#{event_id}"


def ttl():
    return int(time.time()) + TTL_SECONDS


def to_ddb(o):  # DynamoDB rejects float
    return json.loads(json.dumps(o), parse_float=Decimal)


def from_ddb(o):
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    if isinstance(o, dict):
        return {k: from_ddb(v) for k, v in o.items()}
    if isinstance(o, list):
        return [from_ddb(v) for v in o]
    return o


def pack(o):
    """Step Functions caps every state's data at 256 KB; a 1000-guest, 2000-rule event is bigger than that uncompressed."""
    return base64.b64encode(zlib.compress(json.dumps(o).encode())).decode()


def unpack(s):
    return json.loads(zlib.decompress(base64.b64decode(s)))


def query(event_id, lo, hi, **kw):
    items = []
    args = {"KeyConditionExpression": Key("PK").eq(pk(event_id)) & Key("SK").between(lo, hi), "ConsistentRead": True, **kw}
    while True:
        r = table().query(**args)
        items += r.get("Items", [])
        if not r.get("LastEvaluatedKey"):
            return items
        args["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def count(event_id, prefix):
    return sum(r["Count"] for r in _pages(event_id, prefix))


def _pages(event_id, prefix):
    args = {"KeyConditionExpression": Key("PK").eq(pk(event_id)) & Key("SK").begins_with(prefix), "Select": "COUNT", "ConsistentRead": True}
    while True:
        r = table().query(**args)
        yield r
        if not r.get("LastEvaluatedKey"):
            return
        args["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def get_meta(event_id):
    item = table().get_item(Key={"PK": pk(event_id), "SK": "META"}).get("Item")
    if not item:
        raise HttpError(404, "Event not found")
    return from_ddb(item)


def plan_sk(version):
    return f"PLAN#{int(version):06d}"


def get_plan(event_id, version):
    if not version:
        return None
    item = table().get_item(Key={"PK": pk(event_id), "SK": plan_sk(version)}).get("Item")
    return json.loads(item["body"]) if item else None


def load_event(event_id):
    """Returns (meta, solver_input). CON# < GUEST# < META, so one range query gets all three; the table
    rows come from a second query, so re-read until the revision did not move in between."""
    for _ in range(3):
        rows = from_ddb(query(event_id, "CON#", "META"))
        meta = next((r for r in rows if r["SK"] == "META"), None)
        if not meta:
            raise HttpError(404, "Event not found")
        guests = sorted((r for r in rows if r["SK"].startswith("GUEST#")), key=lambda r: r["seq"])
        cons = [r for r in rows if r["SK"].startswith("CON#")]
        tables = sorted(from_ddb(query(event_id, "TABLE#", "TABLE#~")), key=lambda r: r["pos"])
        if get_meta(event_id).get("rev", 0) == meta.get("rev", 0):
            break
    data = {
        "guests": [{"id": g["id"], "name": g["name"], "group": g.get("group"), "tags": g.get("tags", [])} for g in guests],
        "tables": [{"id": t["id"], "capacity": t["capacity"], "warm": bool(t.get("warm"))} for t in tables],
        "constraints": [{"id": c["id"], "type": c["type"], "a": c["a"], "b": c["b"], "weight": c.get("weight", 1)} for c in cons],
    }
    return meta, data


def bump_rev(event_id):
    """Every change to guests, tables or rules bumps the revision; plans record the revision they used."""
    r = table().update_item(Key={"PK": pk(event_id), "SK": "META"}, UpdateExpression="ADD rev :one",
                            ExpressionAttributeValues={":one": 1}, ReturnValues="UPDATED_NEW")
    return int(r["Attributes"]["rev"])


def warm(event):
    """Scheduled keep-warm ping: build the DynamoDB client and open its TLS connection so the real request does not pay."""
    if isinstance(event, dict) and event.get("warmup"):
        table().get_item(Key={"PK": "WARM", "SK": "WARM"})
        return True
    return False
