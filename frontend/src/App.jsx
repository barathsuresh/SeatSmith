import { useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import PlanView from "./PlanView.jsx";
import { ConstraintsTab, GuestsTab, TablesTab } from "./Tabs.jsx";

const KEY = "seatsmith.event";
const TABS = [["plan", "Plan"], ["guests", "Guests"], ["tables", "Tables"], ["rules", "Rules"]];

const hashId = () => location.hash.match(/^#([0-9a-f]{10})$/)?.[1] || "";

export default function App() {
  const [ev, setEv] = useState(null);
  const [tab, setTab] = useState("plan");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [conflicts, setConflicts] = useState([]);
  const [diff, setDiff] = useState(null);
  const [timing, setTiming] = useState(null);
  const [info, setInfo] = useState("");
  const [opening, setOpening] = useState("");  // id of the event being loaded, or that failed to load
  const [openErr, setOpenErr] = useState("");
  const evRef = useRef(ev), busyRef = useRef(busy), openingRef = useRef("");
  evRef.current = ev; busyRef.current = busy;

  // The address holds the event id (#id), so an event can be bookmarked, shared, and reached with Back.
  const open = (e) => {
    localStorage.setItem(KEY, e.id);
    evRef.current = e;
    if (hashId() !== e.id) location.hash = e.id;
    setEv(e); setDiff(null); setConflicts([]); setTiming(null); setTab("plan"); setInfo(""); setErr("");
  };
  const load = async (id) => {
    openingRef.current = id;
    setEv(null); setOpening(id); setOpenErr("");
    try {
      const e = await api.getEvent(id);
      if (openingRef.current === id) { open(e); setOpening(""); }
    } catch (x) {
      if (openingRef.current !== id) return;
      if (x.status !== 404) { setOpenErr(x.message); return; }  // a blip, not a missing event: keep it and offer a retry
      if (localStorage.getItem(KEY) === id) localStorage.removeItem(KEY);
      history.replaceState(null, "", location.pathname + location.search);
      setOpening(""); setErr("That event was not found. Events are deleted 7 days after they are created.");
    }
  };

  useEffect(() => {
    const onHash = () => {
      const id = hashId();
      if (id && id !== evRef.current?.id) load(id);
      else if (!id) { openingRef.current = ""; setOpening(""); setEv(null); setErr(""); setInfo(""); }
    };
    const id = hashId() || localStorage.getItem(KEY);
    if (id) { history.replaceState(null, "", `#${id}`); load(id); }
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  // A plan is behind when the event has changed since the data it was computed from.
  const dirty = !!ev?.plan && (ev.plan.rev ?? 0) < (ev.rev ?? 0);

  // A conflict message or 'who moved' note describes the data as it was when planned: any edit makes it out of date.
  useEffect(() => { setConflicts([]); setDiff(null); }, [ev?.rev]);

  // Notice changes made in another window: poll a tiny status endpoint, reload only when it moved.
  useEffect(() => {
    if (!ev) return undefined;
    const check = async () => {
      const cur = evRef.current;
      if (!cur || busyRef.current || document.hidden) return;
      try {
        const s = await api.status(cur.id);
        const now = evRef.current;
        if (now?.id !== cur.id || busyRef.current) return;
        if (s.rev !== (now.rev ?? 0) || s.planVersion !== (now.plan?.version ?? 0)) {
          const fresh = await api.getEvent(cur.id);
          if (evRef.current?.id !== cur.id || busyRef.current) return;
          setEv(fresh); setDiff(null); setConflicts([]);
          setInfo("This event was changed in another window. You are looking at the latest version.");
        }
      } catch { /* offline or throttled: try again next tick */ }
    };
    const timer = setInterval(check, 15000);
    document.addEventListener("visibilitychange", check);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", check); };
  }, [ev?.id]);

  // run(): show progress, capture errors. Returns null on failure.
  const run = async (label, fn) => {
    setBusy(label); setErr("");
    try { return await fn(); }
    catch (e) { setErr(e.message); return null; }
    finally { setBusy(""); }
  };

  // Apply a server answer only if its event is still the one on screen (the user may have left meanwhile).
  const patch = (fn) => setEv((e) => (e?.id === ev.id ? { ...e, ...fn(e) } : e));

  const doPlan = async (mode) => {
    const t0 = performance.now();
    const r = await api[mode](ev.id);
    if (evRef.current?.id !== ev.id) return r;
    setTiming({ roundTrip: performance.now() - t0 });
    if (r.ok && r.stale) {  // another window saved a plan from newer data while this one was planning
      const fresh = await api.getEvent(ev.id);
      patch(() => fresh); setDiff(null); setConflicts([]);
      setInfo("Someone changed this event while it was being planned. Showing the newest plan; plan again to include your latest change.");
    } else if (r.ok) {
      patch(() => ({ plan: r }));
      setConflicts([]);
      setDiff(mode === "resolve" && r.moved ? { moved: r.moved, added: r.added, count: r.moved_count } : null);
    } else setConflicts(r.conflicts);
    return r;
  };

  const actions = {
    run,
    plan: (mode) => run(mode === "solve" ? "Planning seats…" : "Re-planning, keeping guests where they are…", () => doPlan(mode)),
    async change(fn) {
      setBusy("Applying the change and re-planning…"); setErr("");
      try { await fn(); setTab("plan"); await doPlan("resolve"); } finally { setBusy(""); }
    },
    async addGuests(list) {
      const r = await api.addGuests(ev.id, list);
      patch((e) => ({ guests: [...e.guests, ...r.guests], rev: r.rev }));
      return r.guests;
    },
    async removeGuest(gid) {
      const r = await api.delGuest(ev.id, gid);
      patch((e) => ({ guests: e.guests.filter((g) => g.id !== gid), constraints: e.constraints.filter((c) => c.a !== gid && c.b !== gid), rev: r.rev }));
    },
    async addConstraints(list) {
      const r = await api.addCons(ev.id, list);
      patch((e) => ({ constraints: [...e.constraints, ...r.constraints], rev: r.rev }));
    },
    async removeConstraint(cid) {
      const r = await api.delCon(ev.id, cid);
      patch((e) => ({ constraints: e.constraints.filter((c) => c.id !== cid), rev: r.rev }));
    },
    async saveTables(tables) {
      const r = await api.putTables(ev.id, tables);
      patch(() => ({ tables: r.tables, rev: r.rev }));
    },
  };

  const startDemo = () => run("Setting up a 300-guest wedding…", async () => open(await api.getEvent((await api.demo(300)).id)));
  const startBlank = () => run("Creating event…", async () => {
    const e = await api.createEvent("My wedding");
    open({ id: e.id, name: e.name, guests: [], tables: [], constraints: [], plan: null });
    setTab("guests");
  });
  const leave = () => { location.hash = ""; };  // the event stays reachable: Back, its link, or the button on the home page
  const last = localStorage.getItem(KEY);

  return (
    <>
      {busy && <div className="busy" role="status" aria-live="polite"><span className="spin" />{busy}</div>}
      <header className="top">
        <div className="page bar">
          <a className="brand" href="/" onClick={(e) => { e.preventDefault(); if (ev) setTab("plan"); }}>
            <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="#7A2517" /><circle cx="16" cy="16" r="6" fill="#E7A441" /><g fill="#FBF6EC"><circle cx="16" cy="6" r="2" /><circle cx="16" cy="26" r="2" /><circle cx="6" cy="16" r="2" /><circle cx="26" cy="16" r="2" /></g></svg>
            SeatSmith
          </a>
          {ev && (
            <>
              <nav aria-label="Sections">
                {TABS.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} aria-current={tab === k ? "page" : undefined} onClick={() => setTab(k)}>{l}{k === "guests" ? ` ${ev.guests.length}` : k === "rules" ? ` ${ev.constraints.length}` : ""}</button>)}
              </nav>
              <button className="btn quiet" onClick={leave}>New event</button>
            </>
          )}
        </div>
      </header>

      <main className="page">
        {info && <div className="note warn" role="status">{info} <button className="btn quiet" onClick={() => setInfo("")}>Dismiss</button></div>}
        {err && <div className="note bad" role="alert">{err} <button className="btn quiet" onClick={() => setErr("")}>Dismiss</button></div>}

        {!ev && !opening && (
          <section className="hero">
            <p className="kicker">Wedding seating, settled</p>
            <h1>Seat 400 guests without the <em>family drama</em>.</h1>
            <p className="sub">Add your guests and a few rules. SeatSmith builds a table plan where every must-sit-together and must-not-sit-together holds, then re-plans in a blink when someone drops out or falls out.</p>
            <div className="row">
              <button className="btn primary big" disabled={!!busy} onClick={startDemo}>Try a demo wedding</button>
              <button className="btn big" disabled={!!busy} onClick={startBlank}>Start blank</button>
              {last && <button className="btn quiet" disabled={!!busy} onClick={() => { location.hash = last; }}>Reopen your last event</button>}
            </div>
            <ul className="facts">
              <li><strong>Hard rules never break.</strong> If no plan exists, you get the exact reason.</li>
              <li><strong>Changes move a handful of guests.</strong> Not the whole room.</li>
              <li><strong>Runs on AWS.</strong> Lambda, Step Functions and DynamoDB behind API Gateway.</li>
            </ul>
          </section>
        )}
        {opening && !openErr && <p className="lede">Opening your event…</p>}
        {opening && openErr && (
          <div className="note bad" role="alert">
            Could not open your event. It is still saved. Check your connection and try again. ({openErr}){" "}
            <button className="btn" onClick={() => load(opening)}>Try again</button>{" "}
            <button className="btn quiet" onClick={() => { location.hash = ""; }}>Home</button>
          </div>
        )}

        {ev && (
          <>
            <div className="title"><h1>{ev.name}</h1></div>
            {tab === "plan" && <PlanView ev={ev} diff={diff} conflicts={conflicts} timing={timing} busy={!!busy} dirty={dirty} actions={actions} goto={setTab} />}
            {tab === "guests" && <GuestsTab ev={ev} busy={!!busy} actions={actions} />}
            {tab === "tables" && <TablesTab key={ev.tables.map((t) => t.capacity + (t.warm ? "w" : "")).join()} ev={ev} busy={!!busy} actions={actions} />}
            {tab === "rules" && <ConstraintsTab ev={ev} busy={!!busy} actions={actions} />}
          </>
        )}
      </main>
    </>
  );
}
