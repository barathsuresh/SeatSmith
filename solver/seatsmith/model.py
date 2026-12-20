"""Problem model: validates input and collapses must-sit-together guests into blobs.

Input shape (plain JSON-able dicts):
  guests:      [{id, name, group?, tags?}]
  tables:      [{id, capacity, warm?}]     list order = position (nearby = adjacent index)
               warm = away from the draught: guests tagged "elder" prefer these (soft, `warm_weight` each)
  constraints: [{id?, type, a, b, weight?}]
               type: together | apart (hard), prefer_same | prefer_apart (soft)
  group_weight: per same-group pair credit (default 0.1)
  warm_weight:  bonus per elder seated at a warm table (default 2.0)
"""
from collections import Counter, deque

HARD_TYPES = ("together", "apart")
SOFT_TYPES = ("prefer_same", "prefer_apart")
NEAR = 0.5  # credit for a same-group pair on adjacent tables (1.0 = same table)


def conflict(code, message, guests=()):
    return {"code": code, "message": message, "guests": list(guests)}


class Problem:
    """Blob-level view of an input. If `conflicts` is non-empty no plan can exist."""

    def __init__(self, data):
        self.data = data
        self.conflicts = []
        self.guest_list = data.get("guests", [])
        self.table_list = data.get("tables", [])
        self.cons = data.get("constraints", [])
        self.gw = float(data.get("group_weight", 0.1))
        self.ww = float(data.get("warm_weight", 2.0))
        self.T = len(self.table_list)
        self.table_ids = [t["id"] for t in self.table_list]
        self.name = {g["id"]: g.get("name", g["id"]) for g in self.guest_list}
        self.cap = []
        self._check_refs()
        if not self.conflicts:
            self._build_blobs()
            self._build_warmth()
            self._check_capacity()

    # -- validation ---------------------------------------------------------
    def _check_refs(self):
        c = self.conflicts
        ids = [g["id"] for g in self.guest_list]
        dup = [i for i, n in Counter(ids).items() if n > 1]
        if dup:
            c.append(conflict("duplicate_guest", f"Duplicate guest ids: {', '.join(map(str, dup))}.", dup))
        tdup = [i for i, n in Counter(self.table_ids).items() if n > 1]
        if tdup:
            c.append(conflict("duplicate_table", f"Duplicate table ids: {', '.join(map(str, tdup))}."))
        for t in self.table_list:
            try:
                cap = int(t["capacity"])
                if cap < 1:
                    raise ValueError
                self.cap.append(cap)
            except (KeyError, TypeError, ValueError):
                self.cap.append(0)
                c.append(conflict("bad_table", f"Table {t.get('id')} needs a capacity of at least 1."))
        known = set(ids)
        for k in self.cons:
            kind = k.get("type")
            if kind not in HARD_TYPES + SOFT_TYPES:
                c.append(conflict("bad_constraint", f"Unknown constraint type {kind!r}."))
                continue
            missing = [x for x in (k.get("a"), k.get("b")) if x not in known]
            if missing:
                c.append(conflict("unknown_guest", f"Constraint {kind} refers to unknown guest(s): {', '.join(map(str, missing))}.", missing))
            elif k["a"] == k["b"]:
                c.append(conflict("bad_constraint", f"Constraint {kind} pairs {self.name[k['a']]} with themselves.", [k["a"]]))

    def _build_blobs(self):
        ids = [g["id"] for g in self.guest_list]
        parent = {i: i for i in ids}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        self.together_adj = {i: [] for i in ids}
        for k in self.cons:
            if k["type"] == "together":
                parent[find(k["a"])] = find(k["b"])
                self.together_adj[k["a"]].append(k["b"])
                self.together_adj[k["b"]].append(k["a"])
        by_root = {}
        for i in ids:  # guest order keeps blobs deterministic
            by_root.setdefault(find(i), []).append(i)
        self.blobs = list(by_root.values())
        self.blob_of = {g: b for b, mem in enumerate(self.blobs) for g in mem}
        self.size = [len(m) for m in self.blobs]
        grp = {g["id"]: g.get("group") for g in self.guest_list}
        self.gc = [list(Counter(grp[g] for g in m if grp[g]).items()) for m in self.blobs]
        self.groups = {g for pairs in self.gc for g, _ in pairs}
        nb = len(self.blobs)
        self.conf = [set() for _ in range(nb)]  # blobs that must not share a table
        self.aff = [dict() for _ in range(nb)]  # soft: +w prefer same, -w prefer apart
        for k in self.cons:
            a, b = self.blob_of[k["a"]], self.blob_of[k["b"]]
            w = float(k.get("weight", 1))
            if k["type"] == "apart":
                if a == b:
                    self.conflicts.append(self._linked_apart(k["a"], k["b"]))
                else:
                    self.conf[a].add(b)
                    self.conf[b].add(a)
            elif a != b and k["type"] in SOFT_TYPES:
                w = w if k["type"] == "prefer_same" else -w
                self.aff[a][b] = self.aff[a].get(b, 0.0) + w
                self.aff[b][a] = self.aff[b].get(a, 0.0) + w

    def _build_warmth(self):
        """tb[b][t] = bonus for blob b on table t: warm_weight per elder member on a warm table. None if unused."""
        self.warm = [bool(t.get("warm")) for t in self.table_list]
        elder = {g["id"] for g in self.guest_list if "elder" in {str(x).strip().lower() for x in (g.get("tags") or [])}}
        self.elders = elder
        self.tb = None
        if any(self.warm) and elder and self.ww:
            self.tb = [[self.ww * sum(g in elder for g in m) if w else 0.0 for w in self.warm] for m in self.blobs]

    def _linked_apart(self, a, b):
        prev, q = {a: None}, deque([a])
        while q:
            x = q.popleft()
            for y in self.together_adj[x]:
                if y not in prev:
                    prev[y] = x
                    q.append(y)
        path, x = [], b
        while x is not None:
            path.append(x)
            x = prev[x]
        names = " - ".join(self.name[g] for g in reversed(path))
        return conflict(
            "apart_inside_together",
            f"{self.name[a]} and {self.name[b]} must not sit together, but must-sit-together links join them ({names}).",
            path,
        )

    def _check_capacity(self):
        mx = max(self.cap, default=0)
        if self.guest_list and not self.T:
            self.conflicts.append(conflict("no_tables", "There are no tables yet. Add at least one table before planning."))
            return
        for b, m in enumerate(self.blobs):
            if self.size[b] > mx:
                names = ", ".join(self.name[g] for g in m[:5]) + ("..." if len(m) > 5 else "")
                self.conflicts.append(conflict(
                    "group_too_big",
                    f"{self.size[b]} guest{'s' if self.size[b] != 1 else ''} must sit together ({names}) but the largest table seats {mx}.", m))
        total = sum(self.cap)
        if len(self.guest_list) > total:
            self.conflicts.append(conflict(
                "not_enough_seats", f"{len(self.guest_list)} guests but only {total} seats across {self.T} tables."))
