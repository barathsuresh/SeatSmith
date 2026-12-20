"""Minimum-move repair: pin everyone, place only what changed, eject as few guests as needed."""
from .engine import State, build_plan


def _eject_option(st, b, t):
    """Cheapest set of unlocked blobs to evict from table t so b fits there, or None."""
    p = st.p
    if p.size[b] > p.cap[t]:
        return None
    blockers = [x for x in st.members_on[t] if x in p.conf[b]]
    if any(x in st.locked for x in blockers):
        return None
    ej = list(blockers)
    need = p.size[b] - (p.cap[t] - st.load[t] + sum(p.size[x] for x in blockers))
    if need > 0:
        rest = sorted((x for x in st.members_on[t] if x not in blockers and x not in st.locked),
                      key=lambda x: p.size[x])
        one = next((x for x in rest if p.size[x] >= need), None)
        if one is not None:
            ej.append(one)
        else:
            for x in reversed(rest):
                ej.append(x)
                need -= p.size[x]
                if need <= 0:
                    break
            if need > 0:
                return None
    if len(ej) > 3:
        return None
    return sum(st.seated[x] for x in ej), t, ej


def _try_place(st, b, depth):
    p = st.p
    cands = [t for t in range(p.T) if st.fits(b, t)]
    if cands:
        st.place(b, max(cands, key=lambda t: (st.gain_at(b, t), -st.load[t] / p.cap[t])))
        return True
    if depth == 0:
        return False
    st.locked.add(b)
    options = sorted(o for t in range(p.T) if (o := _eject_option(st, b, t)))
    for _, t, ej in options[:6]:  # ejection chain: evict, seat b, re-seat the evicted
        snap = list(st.at)
        for x in ej:
            st.unplace(x)
        st.place(b, t)
        if all(_try_place(st, x, depth - 1) for x in sorted(ej, key=lambda x: -p.size[x])):
            st.locked.discard(b)
            return True
        st.reset(snap)
    st.locked.discard(b)
    return False


def repair(p, previous, lam, rng, deadline):
    """Returns (state, mode, nodes) or (None, conflicts, nodes)."""
    nb = len(p.blobs)
    tidx = {t: i for i, t in enumerate(p.table_ids)}
    seated, oc = [0] * nb, [{} for _ in range(nb)]
    for b, mem in enumerate(p.blobs):
        for g in mem:
            if g in previous:
                seated[b] += 1
                t = tidx.get(previous[g])
                if t is not None:
                    oc[b][t] = oc[b].get(t, 0) + 1
    if p.tb:  # a new elder's warm seat is worth up to two moves, or the move penalty would keep late elders cold
        p.tb = [row if seated[b] else [w + 2 * lam if w else 0.0 for w in row] for b, row in enumerate(p.tb)]
    warmth = lambda b: max((p.tb[b][t] for t in oc[b]), default=0) if p.tb else 0  # between equals, an elder who is already warm keeps the seat
    order = sorted(range(nb), key=lambda b: (-p.size[b], -warmth(b), -len(p.conf[b])))
    st = State(p, lam, seated, oc)
    dirty = []
    for b in order:  # pin blobs whose seated members all sit at one table
        t = max(oc[b], key=oc[b].get) if oc[b] else None
        if t is not None and oc[b][t] == seated[b] and st.fits(b, t):
            st.place(b, t)
        else:
            dirty.append(b)
    if all(_try_place(st, b, 2) for b in dirty):
        return st, "patch", 0
    st = State(p, lam, seated, oc)  # patch failed: full solve that still prefers old seats
    ok, conflicts, nodes = build_plan(p, st, rng, deadline)
    return (st, "full", nodes) if ok else (None, conflicts, nodes)
