"""Search engine: incremental State, backtracking construction, local-search swaps."""
import sys
import time

from .model import NEAR, conflict

EPS = 1e-9


class State:
    """Blob-to-table placement with incrementally maintained scoring tables.

    Objective = sum of aff(A,B) for blob pairs sharing a table
              + group_weight * same-group pair credit (1 same table, NEAR adjacent)
              + warm_weight * elders seated at warm tables
              - lam * guests moved away from their previous table (re-solve only).
    """

    def __init__(self, p, lam=0.0, seated=None, oc=None):
        nb, T = len(p.blobs), p.T
        self.p, self.lam = p, lam
        self.seated = seated or [0] * nb
        self.oc = oc or [{} for _ in range(nb)]  # blob -> {table idx: members previously there}
        self.at = [-1] * nb
        self.load = [0] * T
        self.aff_t = [[0.0] * T for _ in range(nb)]
        self.conf_t = [[0] * T for _ in range(nb)]
        self.gcnt = {g: [0] * T for g in p.groups}
        self.members_on = [set() for _ in range(T)]
        self.locked = set()

    # -- placement ----------------------------------------------------------
    def place(self, b, t):
        p = self.p
        self.at[b] = t
        self.load[t] += p.size[b]
        self.members_on[t].add(b)
        for x, w in p.aff[b].items():
            self.aff_t[x][t] += w
        for x in p.conf[b]:
            self.conf_t[x][t] += 1
        for g, k in p.gc[b]:
            self.gcnt[g][t] += k

    def unplace(self, b):
        p, t = self.p, self.at[b]
        self.at[b] = -1
        self.load[t] -= p.size[b]
        self.members_on[t].discard(b)
        for x, w in p.aff[b].items():
            self.aff_t[x][t] -= w
        for x in p.conf[b]:
            self.conf_t[x][t] -= 1
        for g, k in p.gc[b]:
            self.gcnt[g][t] -= k

    def move(self, b, t):
        self.unplace(b)
        self.place(b, t)

    def reset(self, assign):
        for b, t in enumerate(self.at):
            if t >= 0:
                self.unplace(b)
        for b, t in enumerate(assign):
            if t >= 0:
                self.place(b, t)

    # -- feasibility --------------------------------------------------------
    def fits(self, b, t):
        return self.load[t] + self.p.size[b] <= self.p.cap[t] and self.conf_t[b][t] == 0

    def swap_ok(self, b, c):
        p, s, t = self.p, self.at[b], self.at[c]
        if self.load[t] - p.size[c] + p.size[b] > p.cap[t] or self.load[s] - p.size[b] + p.size[c] > p.cap[s]:
            return False
        return (self.conf_t[b][t] - (c in p.conf[b]) == 0) and (self.conf_t[c][s] - (b in p.conf[c]) == 0)

    def why_not(self, b):
        """Human reasons a blob fits on no table (used in conflict messages)."""
        p, out = self.p, []
        for t in range(p.T):
            if self.load[t] + p.size[b] > p.cap[t]:
                out.append(f"{p.table_ids[t]} has {p.cap[t] - self.load[t]} free seat(s)")
            else:
                who = [p.name[g] for x in self.members_on[t] if x in p.conf[b] for g in p.blobs[x][:2]]
                out.append(f"{p.table_ids[t]} seats {', '.join(who[:3])} who must not sit with them")
        return out

    # -- scoring ------------------------------------------------------------
    def near(self, g, u):
        c = self.gcnt[g]
        v = c[u]
        if u > 0:
            v += NEAR * c[u - 1]
        if u < self.p.T - 1:
            v += NEAR * c[u + 1]
        return v

    def gain_at(self, b, t):
        """Score of putting unplaced blob b on table t (includes re-solve stay bonus)."""
        p = self.p
        g = self.aff_t[b][t]
        if p.gc[b]:
            g += p.gw * sum(k * self.near(gn, t) for gn, k in p.gc[b])
        if p.tb:
            g += p.tb[b][t]
        if self.lam:
            g += self.lam * self.oc[b].get(t, 0)
        return g

    def delta_move(self, b, t):
        p, s = self.p, self.at[b]
        d = self.aff_t[b][t] - self.aff_t[b][s]
        if p.gc[b]:
            adj = abs(t - s) == 1
            g = 0.0
            for gn, k in p.gc[b]:
                g += k * (self.near(gn, t) - (NEAR * k if adj else 0)) - k * (self.near(gn, s) - k)
            d += p.gw * g
        if p.tb:
            d += p.tb[b][t] - p.tb[b][s]
        if self.lam:
            d += self.lam * (self.oc[b].get(t, 0) - self.oc[b].get(s, 0))
        return d

    def objective(self):
        p, tot = self.p, 0.0
        for b, t in enumerate(self.at):
            if t >= 0:
                tot += sum(w for x, w in p.aff[b].items() if x > b and self.at[x] == t)
                if p.tb:
                    tot += p.tb[b][t]
        for c in self.gcnt.values():
            same = sum(n * (n - 1) / 2 for n in c)
            adj = sum(c[i] * c[i + 1] for i in range(len(c) - 1)) * NEAR
            tot += p.gw * (same + adj)
        return tot


class NodeCap(Exception):
    pass


def _search(p, st, order, rng, node_cap, deadline, tight, best):
    """Backtracking placement of blobs in `order`. True on success, False if exhausted.
    Raises NodeCap when budget runs out (result unknown)."""
    n, T, nodes = len(order), p.T, 0
    sizes = [p.size[b] for b in order]
    sufmin, sufmax, sufsum = [0] * (n + 1), [0] * (n + 1), [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        sufmin[i] = min(sizes[i], sufmin[i + 1] or sizes[i])
        sufmax[i] = max(sizes[i], sufmax[i + 1])
        sufsum[i] = sizes[i] + sufsum[i + 1]
    spare = sum(p.cap) - sufsum[0]  # seats that may go unused

    def dead_end(i):
        """True if blobs order[i:] cannot all fit: a gap smaller than the smallest blob is wasted."""
        if i >= n:
            return False
        free = [p.cap[t] - st.load[t] for t in range(T)]
        if sufmax[i] > max(free):
            return True
        return sum(f for f in free if f < sufmin[i]) > spare

    def rec(i):
        nonlocal nodes
        if i == n:
            return True
        nodes += 1
        if nodes > node_cap or (not nodes & 511 and time.perf_counter() > deadline):
            raise NodeCap
        b = order[i]
        cands = [t for t in range(T) if st.fits(b, t)]
        if not cands:
            if i > best.get("depth", -1):
                best.update(depth=i, blob=b, reasons=st.why_not(b))
            return False
        if tight:  # best-fit; equal empty tables are interchangeable for feasibility
            seen, keep = set(), []
            for t in cands:
                if st.load[t] == 0:
                    if p.cap[t] in seen:
                        continue
                    seen.add(p.cap[t])
                keep.append(t)
            cands = sorted(keep, key=lambda t: (p.cap[t] - st.load[t] - p.size[b], rng.random()))
        else:  # best soft gain, emptiest table on ties (keeps tables balanced)
            cands.sort(key=lambda t: (-round(st.gain_at(b, t), 9), st.load[t] / p.cap[t]))
        for t in cands:
            st.place(b, t)
            if not dead_end(i + 1) and rec(i + 1):
                return True
            st.unplace(b)
        return False

    sys.setrecursionlimit(max(sys.getrecursionlimit(), n + 500))
    ok = rec(0)
    best["nodes"] = best.get("nodes", 0) + nodes
    return ok


def _search_mrv(p, st, rng, node_cap, deadline, best):
    """Dynamic most-constrained-first backtracking with forward checking.

    Each step seats the blob with the fewest feasible tables and fails at once if any blob has none.
    Costs O(blobs * tables) per node, so it is only used on small events, where dense rules make a
    fixed order thrash. Exhausting it without NodeCap proves no plan exists."""
    T, nb, nodes = p.T, len(p.blobs), 0
    spare = sum(p.cap) - sum(p.size)
    left = set(range(nb))

    def rec():
        nonlocal nodes
        if not left:
            return True
        nodes += 1
        if nodes > node_cap or (not nodes & 63 and time.perf_counter() > deadline):
            raise NodeCap
        free = [p.cap[t] - st.load[t] for t in range(T)]
        smallest = min(p.size[b] for b in left)
        if max(p.size[b] for b in left) > max(free) or sum(f for f in free if f < smallest) > spare:
            return False
        pick = pick_c = pick_key = None
        for b in left:
            c = [t for t in range(T) if st.fits(b, t)]
            if not c:
                if nb - len(left) > best.get("depth", -1):
                    best.update(depth=nb - len(left), blob=b, reasons=st.why_not(b))
                return False
            key = (len(c), -p.size[b], rng.random())
            if pick is None or key < pick_key:
                pick, pick_c, pick_key = b, c, key
        seen, keep = set(), []
        for t in pick_c:  # equal empty tables are interchangeable for feasibility
            if st.load[t] == 0:
                if p.cap[t] in seen:
                    continue
                seen.add(p.cap[t])
            keep.append(t)
        keep.sort(key=lambda t: (p.cap[t] - st.load[t] - p.size[pick], rng.random()))
        left.discard(pick)
        for t in keep:
            st.place(pick, t)
            if rec():
                return True
            st.unplace(pick)
        left.add(pick)
        return False

    sys.setrecursionlimit(max(sys.getrecursionlimit(), nb + 500))
    try:
        return rec()
    finally:
        best["nodes"] = best.get("nodes", 0) + nodes


RESTART_AFTER = 400  # tabu iterations without a new best before starting over (tuned on planted dense cases)


def _tabu(p, st, rng, deadline):
    """Tabu search over (rule violations + overloaded seats), the graph-colouring heuristic with a
    capacity penalty. Moves single blobs; capacity may be broken on the way. Never proves infeasibility.
    On success loads the plan into `st` and returns True."""
    nb, T = len(p.blobs), p.T
    size, cap, conf = p.size, p.cap, p.conf
    at, load = [-1] * nb, [0] * T
    cnt = [[0] * T for _ in range(nb)]  # cnt[b][t] = blobs on t that must not sit with b
    on = [set() for _ in range(T)]
    confl, over = set(), set()  # blobs in a violated rule; tables over capacity

    def put(b, t):
        at[b] = t
        load[t] += size[b]
        on[t].add(b)
        if load[t] > cap[t]:
            over.add(t)
        for x in conf[b]:
            cnt[x][t] += 1
            if at[x] == t:
                confl.add(x)
        if cnt[b][t]:
            confl.add(b)

    def drop(b):
        t = at[b]
        load[t] -= size[b]
        on[t].discard(b)
        if load[t] <= cap[t]:
            over.discard(t)
        confl.discard(b)
        for x in conf[b]:
            cnt[x][t] -= 1
            if at[x] == t and not cnt[x][t]:
                confl.discard(x)

    def start():  # greedy start, overflow allowed; randomised so a restart explores somewhere new
        for b in range(nb):
            if at[b] >= 0:
                drop(b)
                at[b] = -1
        for b in sorted(range(nb), key=lambda b: (-size[b], rng.random())):
            t = min(range(T), key=lambda t: (max(0, load[t] + size[b] - cap[t]), cnt[b][t], rng.random()))
            put(b, t)
        return sum(cnt[b][at[b]] for b in range(nb)) // 2 + sum(load[t] - cap[t] for t in over)

    cost = start()
    best_cost, tabu, it, since_best = cost, {}, 0, 0
    while cost:
        it += 1
        since_best += 1
        if since_best > RESTART_AFTER:  # stuck in a basin: restart rather than wander
            cost = start()
            best_cost, tabu, since_best = cost, {}, 0
            continue
        if not it & 63 and time.perf_counter() > deadline:
            return False
        if over and (not confl or rng.random() < 0.5):
            b = rng.choice(tuple(on[rng.choice(tuple(over))]))
        else:
            b = rng.choice(tuple(confl))
        s = at[b]
        so = max(0, load[s] - size[b] - cap[s]) - max(0, load[s] - cap[s])
        cand = []
        for t in range(T):
            if t == s:
                continue
            d = cnt[b][t] - cnt[b][s] + so + max(0, load[t] + size[b] - cap[t]) - max(0, load[t] - cap[t])
            if tabu.get((b, t), 0) <= it or cost + d < best_cost:
                cand.append((d, rng.random(), t))
        if not cand:
            continue
        d, _, t = (rng.choice(cand) if rng.random() < 0.02 else min(cand))
        drop(b)
        put(b, t)
        tabu[(b, s)] = it + rng.randint(8, 20)
        cost += d
        if cost < best_cost:
            best_cost, since_best = cost, 0
    st.reset(at)
    return True


def use_mrv_tabu_ok(p):
    return any(p.conf)  # tabu only helps when there are must-not-sit rules


def build_plan(p, st, rng, deadline):
    """Construct a hard-valid placement. Returns (ok, conflicts, nodes)."""
    nb = len(p.blobs)
    best = {}
    base = sorted(range(nb), key=lambda b: (-p.size[b], -len(p.conf[b]), -len(p.aff[b])))
    proven = False
    use_mrv = nb * p.T <= 4000  # per-node cost grows with blobs x tables
    final = deadline
    deadline = time.perf_counter() + 0.3 * (final - time.perf_counter())  # exact search first, tabu gets the rest
    for attempt in range(1000):
        st.reset([-1] * nb)
        mrv = use_mrv and attempt % 2 == 1
        if attempt == 0:
            order, tight, cap = base, False, 30000
        else:
            tight, cap = True, 20000
            if attempt % 2:
                order = sorted(range(nb), key=lambda b: (-p.size[b], -len(p.conf[b]), rng.random()))
            else:
                order = sorted(range(nb), key=lambda b: (-len(p.conf[b]), -p.size[b], rng.random()))
        try:
            found = _search_mrv(p, st, rng, cap, deadline, best) if mrv else _search(p, st, order, rng, cap, deadline, tight, best)
            if found:
                return True, [], best.get("nodes", 0)
            proven = True  # exhausted without hitting the cap: no plan exists
            break
        except NodeCap:
            if time.perf_counter() > deadline:
                break
    if not proven and use_mrv_tabu_ok(p) and _tabu(p, st, rng, final):
        return True, [], best.get("nodes", 0)
    b = best.get("blob")
    if b is None:
        return False, [conflict("no_plan", "No valid plan found within the time budget.")], best.get("nodes", 0)
    mem = p.blobs[b]
    names = ", ".join(p.name[g] for g in mem[:4]) + ("..." if len(mem) > 4 else "")
    lead = ("No valid seating plan exists" if proven else
            "No valid plan found in the time budget (one may still exist: try a few more seats or relax a rule)")
    reasons = best["reasons"]
    more = f"; +{len(reasons) - 6} more tables" if len(reasons) > 6 else ""
    msg = f"{lead}: could not seat {names}. " + "; ".join(reasons[:6]) + more + "."
    return False, [conflict("no_plan", msg, mem)], best.get("nodes", 0)


def local_search(st, rng, deadline, patience=30000):
    """Hill-climb with blob moves and swaps; hard constraints are never violated."""
    p = st.p
    nb, T, at = len(p.blobs), p.T, st.at
    if nb < 2 or T < 2:
        return 0
    since = it = steps = 0
    while since < patience:
        it += 1
        if not it & 255 and time.perf_counter() > deadline:
            break
        b = rng.randrange(nb)
        s = at[b]
        if rng.random() < 0.4:
            t = rng.randrange(T)
            if t != s and st.fits(b, t) and st.delta_move(b, t) > EPS:
                st.move(b, t)
                since = 0
                steps += 1
            else:
                since += 1
        else:
            c = rng.randrange(nb)
            t = at[c]
            if t == s or not st.swap_ok(b, c):
                since += 1
                continue
            d = st.delta_move(b, t)
            st.move(b, t)
            d += st.delta_move(c, s)
            st.move(c, s)
            if d > EPS:
                since = 0
                steps += 1
            else:
                st.move(c, t)
                st.move(b, s)
                since += 1
    return steps
