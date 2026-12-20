import { useEffect, useMemo, useState } from "react";
import { GuestPick, useGuestIndex } from "./widgets.jsx";
import { TYPES, fmtMs, groupColors, parseTags } from "./lib.js";

function Stat({ n, label, sub }) {
  return (
    <div className="stat">
      <div className="stat-n">{n}</div>
      <div className="stat-l">{label}</div>
      {sub && <div className="stat-s">{sub}</div>}
    </div>
  );
}

// Last-minute change: apply it, then re-plan in one click.
function ChangePanel({ ev, busy, actions }) {
  const [mode, setMode] = useState("add");
  const [name, setName] = useState("");
  const [group, setGroup] = useState("");
  const [tags, setTags] = useState("");
  const [who, setWho] = useState("");
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [type, setType] = useState("apart");
  const idx = useGuestIndex(ev.guests);
  const families = useMemo(() => [...new Set(ev.guests.map((g) => g.group).filter(Boolean))].sort(), [ev.guests]);
  const [err, setErr] = useState("");

  const go = (fn) => async (e) => {
    e.preventDefault();
    setErr("");
    try {
      await actions.change(fn);
      setName(""); setTags(""); setWho(""); setA(""); setB("");
    } catch (x) { setErr(x.message); }
  };
  const need = (label, v) => {
    const id = idx.map.get(v.trim().toLowerCase());
    if (!id) throw new Error(`Pick ${label} from the list`);
    return id;
  };

  return (
    <section className="panel" aria-labelledby="change-h">
      <div className="panel-head">
        <h2 id="change-h">A last-minute change?</h2>
        <div className="seg" role="tablist">
          {[["add", "Add a guest"], ["remove", "Remove a guest"], ["rule", "New rule"]].map(([k, l]) => (
            <button key={k} role="tab" aria-selected={mode === k} className={mode === k ? "on" : ""} onClick={() => setMode(k)}>{l}</button>
          ))}
        </div>
      </div>
      {mode === "add" && (
        <form className="row wrap" onSubmit={go(() => actions.addGuests([{ name: name.trim(), group: group.trim(), tags: parseTags(tags) }]))}>
          <label className="field"><span>Name</span><input required value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Meera Iyer" /></label>
          <label className="field"><span>Family</span>
            <input list="fam" value={group} onChange={(e) => setGroup(e.target.value)} placeholder="Optional" />
            <datalist id="fam">{families.map((f) => <option key={f} value={f} />)}</datalist>
          </label>
          <label className="field"><span>Tags</span><input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="VIP, elder, child" /></label>
          <button className="btn primary" disabled={busy}>Add and re-plan</button>
        </form>
      )}
      {mode === "remove" && (
        <form className="row wrap" onSubmit={go(() => actions.removeGuest(need("a guest", who)))}>
          <GuestPick index={idx} label="Guest" value={who} onChange={setWho} />
          <button className="btn primary" disabled={busy}>Remove and re-plan</button>
        </form>
      )}
      {mode === "rule" && (
        <form className="row wrap" onSubmit={go(() => actions.addConstraints([{ type, a: need("guest one", a), b: need("guest two", b), weight: 1 }]))}>
          <GuestPick index={idx} label="Guest one" value={a} onChange={setA} />
          <label className="field"><span>Rule</span>
            <select value={type} onChange={(e) => setType(e.target.value)}>
              {Object.entries(TYPES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </label>
          <GuestPick index={idx} label="Guest two" value={b} onChange={setB} />
          <button className="btn primary" disabled={busy}>Add and re-plan</button>
        </form>
      )}
      {err && <div className="note warn" role="alert">{err}</div>}
    </section>
  );
}

export default function PlanView({ ev, diff, conflicts, timing, busy, dirty, actions, goto }) {
  const plan = ev.plan;
  const over = useMemo(() => {  // tables whose old seating no longer fits after the room was edited
    const n = {};
    Object.values(plan?.assignment || {}).forEach((t) => { n[t] = (n[t] || 0) + 1; });
    return ev.tables.filter((t) => (n[t.id] || 0) > t.capacity).length;
  }, [plan, ev.tables]);
  const [q, setQ] = useState("");
  const byId = useMemo(() => new Map(ev.guests.map((g) => [g.id, g])), [ev.guests]);
  const colors = useMemo(() => groupColors(ev.guests), [ev.guests]);
  const moved = useMemo(() => new Map((diff?.moved || []).map((m) => [m.guest, m.from])), [diff]);
  const added = useMemo(() => new Set((diff?.added || []).map((x) => x.guest)), [diff]);
  const needle = q.trim().toLowerCase();

  useEffect(() => {
    if (needle) document.querySelector(".guest.hit")?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [needle]);

  if (!ev.guests.length || !ev.tables.length) {
    return (
      <div className="empty">
        <h2>Add {!ev.guests.length ? "guests" : "tables"} to begin</h2>
        <p>You need at least one guest and one table before a plan can be made.</p>
        <button className="btn primary" onClick={() => goto(!ev.guests.length ? "guests" : "tables")}>
          Go to {!ev.guests.length ? "guests" : "tables"}
        </button>
      </div>
    );
  }

  const tableIds = new Set(ev.tables.map((t) => t.id));
  const isSeated = (g) => tableIds.has(plan.assignment[g.id]);
  const seated = plan ? ev.guests.filter(isSeated) : [];
  const unseated = plan ? ev.guests.filter((g) => !isSeated(g)) : [];
  const s = plan?.score;
  const sameTable = s?.group_pairs ? Math.round((100 * s.group_same_table) / s.group_pairs) : null;

  return (
    <>
      {conflicts.length > 0 && (
        <div className="note bad" role="alert">
          <strong>No valid plan exists yet.</strong>
          {conflicts.map((c, i) => <p key={i}>{c.message}</p>)}
          <p className="hint">Adjust the tables, guests or rules, then plan again. Your last good plan stays below until you do.</p>
        </div>
      )}

      <div className="toolbar">
        <div>
          {plan ? <span className="pill">Plan v{plan.version}</span> : <span className="pill muted">No plan yet</span>}
          {dirty && plan && <span className="pill warn">{over ? `Changes not planned yet · ${over} table${over === 1 ? "" : "s"} over capacity until you re-plan` : "Changes not planned yet"}</span>}
        </div>
        <div className="row">
          {plan && (
            <button className="btn" disabled={busy} onClick={() => actions.plan("resolve")}>
              Re-plan (keep seats)
            </button>
          )}
          <button className={plan ? "btn" : "btn primary big"} disabled={busy} onClick={() => actions.plan("solve")}>
            {plan ? "Plan from scratch" : "Generate seating plan"}
          </button>
        </div>
      </div>

      {plan && (
        <>
          <div className="stats">
            <Stat n={`${seated.length}/${ev.guests.length}`} label="guests seated" />
            <Stat n={s.soft_total ? `${s.soft_met}/${s.soft_total}` : "–"} label="preferences met" />
            <Stat n={sameTable === null ? "–" : `${sameTable}%`} label="family pairs together" sub={s.group_pairs ? `${Math.round((100 * s.group_nearby) / s.group_pairs)}% at the same or a neighbouring table` : ""} />
            {s.warm_tables > 0 && s.elders > 0 && <Stat n={`${s.elders_warm}/${s.elders}`} label="elders at a warm table" sub={s.elders_warm < s.elders ? "the rest: warm tables full, a rule, or family elsewhere" : ""} />}
            <Stat n={fmtMs(plan.stats.ms)} label="solver time" sub={timing ? `${fmtMs(timing.roundTrip)} round trip` : ""} />
          </div>

          {diff && (
            <div className="note ok diff" role="status">
              <strong>Re-planned: {diff.count === 0 ? "nobody else had to move" : `${diff.count} guest${diff.count === 1 ? "" : "s"} moved`}.</strong>{" "}
              {[
                diff.added.length > 0 && `New: ${diff.added.map((x) => `${x.name} → ${x.to}`).join(", ")}`,
                diff.moved.length > 0 && `Moved: ${diff.moved.map((m) => `${m.name} ${m.from} → ${m.to}`).join(", ")}`,
              ].filter(Boolean).join(" · ")}
            </div>
          )}

          {plan.unmet?.length > 0 && (
            <details className="note">
              <summary>{plan.unmet.length} preference{plan.unmet.length === 1 ? "" : "s"} not met</summary>
              <ul>
                {plan.unmet.map((u, i) => (
                  <li key={u.id || i}>{TYPES[u.type]}: {byId.get(u.a)?.name || "?"} &amp; {byId.get(u.b)?.name || "?"}</li>
                ))}
              </ul>
            </details>
          )}

          {unseated.length > 0 && (
            <div className="note warn" role="status">
              {unseated.length} guest{unseated.length === 1 ? " has" : "s have"} no seat yet: {unseated.slice(0, 6).map((g) => g.name).join(", ")}
              {unseated.length > 6 && "…"}. Re-plan to seat {unseated.length === 1 ? "them" : "them"}.
            </div>
          )}
        </>
      )}

      {plan && <ChangePanel ev={ev} busy={busy} actions={actions} />}

      {plan && (
        <>
          <div className="find">
            <label className="field"><span>Find a guest</span>
              <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Type a name to highlight their seat" />
            </label>
          </div>
          <div className="grid" aria-label="Tables">
            {ev.tables.map((t) => {
              const ids = (plan.tables[t.id] || []).filter((id) => byId.has(id));
              return (
                <article key={t.id} className="table-card">
                  <header>
                    <h3>{t.id}{t.warm && <span className="badge warm" title="Away from the draught">warm</span>}</h3>
                    <span className={ids.length > t.capacity ? "cap over" : "cap"}>{ids.length}/{t.capacity}</span>
                  </header>
                  <div className="pips" aria-hidden="true">
                    {Array.from({ length: t.capacity }, (_, i) => <i key={i} className={i < ids.length ? "full" : ""} />)}
                  </div>
                  <ul>
                    {ids.map((id) => {
                      const g = byId.get(id);
                      const cls = ["guest", moved.has(id) && "moved", added.has(id) && "new", needle && g.name.toLowerCase().includes(needle) && "hit"].filter(Boolean).join(" ");
                      return (
                        <li key={id} className={cls}>
                          <i className="dot" style={{ background: colors.get(g.group) || "#bbb" }} title={g.group || "No family"} />
                          <span className="gname">{g.name}</span>
                          {g.tags?.map((tg) => <em key={tg} className="tag">{tg}</em>)}
                          {moved.has(id) && <small className="from">from {moved.get(id)}</small>}
                          {added.has(id) && <small className="from">new</small>}
                        </li>
                      );
                    })}
                  </ul>
                </article>
              );
            })}
          </div>
        </>
      )}
    </>
  );
}
