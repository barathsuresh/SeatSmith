import { useMemo, useState } from "react";
import { CsvBox, GuestPick, useGuestIndex } from "./widgets.jsx";
import { TYPES, constraintsFromCSV, groupColors, guestsFromCSV, parseTags } from "./lib.js";

export function GuestsTab({ ev, busy, actions }) {
  const [name, setName] = useState("");
  const [group, setGroup] = useState("");
  const [tags, setTags] = useState("");
  const [q, setQ] = useState("");
  const colors = useMemo(() => groupColors(ev.guests), [ev.guests]);
  const shown = ev.guests.filter((g) => `${g.name} ${g.group}`.toLowerCase().includes(q.toLowerCase()));

  const add = async (e) => {
    e.preventDefault();
    const ok = await actions.run("Adding…", () => actions.addGuests([{ name: name.trim(), group: group.trim(), tags: parseTags(tags) }]));
    if (ok !== null) { setName(""); setTags(""); }
  };
  const importCsv = async (text) => {
    const parsed = guestsFromCSV(text);
    const key = (g) => `${g.name.trim().toLowerCase()}|${(g.group || "").trim().toLowerCase()}`;
    const seen = new Set(ev.guests.map(key));
    const items = parsed.items.filter((g) => !seen.has(key(g)) && seen.add(key(g)));  // same name + family = same person
    const skipped = parsed.items.length - items.length;
    if (items.length) {
      const r = await actions.run("Importing guests…", () => actions.addGuests(items));
      if (r === null) return { text: "Import failed.", errors: [], failed: true };
    }
    const n = items.length;
    return { text: `Imported ${n} guest${n === 1 ? "" : "s"}.${skipped ? ` Skipped ${skipped} already in the list.` : ""}`, errors: parsed.errors };
  };

  return (
    <>
      <form className="panel row wrap" onSubmit={add}>
        <label className="field"><span>Name</span><input required value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="field"><span>Family / group</span><input value={group} onChange={(e) => setGroup(e.target.value)} placeholder="e.g. Sharma family" /></label>
        <label className="field"><span>Tags</span><input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="VIP, elder, child" /></label>
        <button className="btn primary" disabled={busy}>Add guest</button>
      </form>
      <CsvBox title="Import guests from CSV" hint="Columns: name, group, tags (tags separated by ; ). A header row is optional." onImport={importCsv} busy={busy} />
      <div className="find"><label className="field"><span>Filter {ev.guests.length} guests</span><input type="search" value={q} onChange={(e) => setQ(e.target.value)} /></label></div>
      <ul className="list">
        {shown.map((g) => (
          <li key={g.id}>
            <i className="dot" style={{ background: colors.get(g.group) || "#bbb" }} />
            <span className="grow"><strong>{g.name}</strong> <span className="muted">{g.group}</span> {g.tags?.map((t) => <em key={t} className="tag">{t}</em>)}</span>
            <button className="btn quiet" disabled={busy} onClick={() => actions.run("Removing…", () => actions.removeGuest(g.id))} aria-label={`Remove ${g.name}`}>Remove</button>
          </li>
        ))}
        {!shown.length && <li className="muted">No guests{q ? " match" : " yet"}.</li>}
      </ul>
    </>
  );
}

export function TablesTab({ ev, busy, actions }) {
  const [count, setCount] = useState(ev.tables.length || 10);
  const uneven = new Set(ev.tables.map((t) => t.capacity)).size > 1;
  const [cap, setCap] = useState(uneven ? "" : ev.tables[0]?.capacity || 10);  // blank = keep the mixed sizes
  const [custom, setCustom] = useState("");
  const [warmText, setWarmText] = useState(() => ev.tables.flatMap((t, i) => (t.warm ? [i + 1] : [])).join(", "));
  const [err, setErr] = useState("");
  const seats = ev.tables.reduce((n, t) => n + t.capacity, 0);

  const save = async (e) => {
    e.preventDefault();
    setErr("");
    let caps;
    if (custom.trim()) {
      caps = custom.split(/[,\s]+/).filter(Boolean).map(Number);
      if (caps.some((n) => !Number.isInteger(n) || n < 1 || n > 50)) return setErr("Capacities must be whole numbers from 1 to 50.");
    } else if (cap === "") {
      if (Number(count) !== ev.tables.length) return setErr("Enter the seats each, or list the exact capacities.");
      caps = ev.tables.map((t) => t.capacity);
    } else caps = Array(Number(count)).fill(Number(cap));
    const warmNums = warmText.split(/[,\s]+/).filter(Boolean).map(Number);
    const bad = warmNums.find((n) => !Number.isInteger(n) || n < 1 || n > caps.length);
    if (bad !== undefined) return setErr(`Warm tables are table numbers from 1 to ${caps.length}, like "1, 2".`);
    const warm = new Set(warmNums);
    await actions.run("Saving tables…", () => actions.saveTables(caps.map((capacity, i) => ({ capacity, warm: warm.has(i + 1) }))));
  };

  return (
    <>
      <p className="lede">{ev.tables.length} tables · {seats} seats for {ev.guests.length} guests. Table order is the room order: neighbours are the tables next to each other.</p>
      <form className="panel row wrap" onSubmit={save}>
        <label className="field"><span>Number of tables</span><input type="number" min="1" max="100" value={count} onChange={(e) => setCount(e.target.value)} /></label>
        <label className="field"><span>Seats each</span><input type="number" min="1" max="50" value={cap} onChange={(e) => setCap(e.target.value)} placeholder={uneven ? "Mixed" : ""} /></label>
        <label className="field grow"><span>Or exact capacities, in order</span><input value={custom} onChange={(e) => setCustom(e.target.value)} placeholder="12, 12, 10, 10, 8" /></label>
        <label className="field grow"><span>Warm tables (away from the draught), by number</span><input value={warmText} onChange={(e) => setWarmText(e.target.value)} placeholder="1, 2" /></label>
        <button className="btn primary" disabled={busy}>Save tables</button>
      </form>
      <p className="hint">Guests tagged <em className="tag">elder</em> are steered to warm tables. Hard rules and table sizes always win, and strong preferences or family ties sometimes do.</p>
      {err && <div className="note warn" role="alert">{err}</div>}
      <div className="chips">{ev.tables.map((t) => <span key={t.id} className={t.warm ? "chip warm" : "chip"}>{t.id} · {t.capacity}{t.warm ? " · warm" : ""}</span>)}</div>
    </>
  );
}

export function ConstraintsTab({ ev, busy, actions }) {
  const idx = useGuestIndex(ev.guests);
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [type, setType] = useState("together");
  const [weight, setWeight] = useState(1);
  const [err, setErr] = useState("");
  const name = (id) => ev.guests.find((g) => g.id === id)?.name || "(removed guest)";
  const soft = type.startsWith("prefer");

  const add = async (e) => {
    e.preventDefault();
    setErr("");
    const [ia, ib] = [a, b].map((v) => idx.map.get(v.trim().toLowerCase()));
    if (!ia || !ib) return setErr("Pick both guests from the suggestions.");
    if (ia === ib) return setErr("Pick two different guests.");
    const ok = await actions.run("Adding rule…", () => actions.addConstraints([{ type, a: ia, b: ib, weight: soft ? Number(weight) : 1 }]));
    if (ok !== null) { setA(""); setB(""); }
  };
  const importCsv = async (text) => {
    const parsed = constraintsFromCSV(text, ev.guests);
    const key = (c) => `${c.type}|${[c.a, c.b].sort().join("|")}`;  // a rule reads the same either way round
    const seen = new Set(ev.constraints.map(key));
    const items = parsed.items.filter((c) => !seen.has(key(c)) && seen.add(key(c)));
    const skipped = parsed.items.length - items.length;
    if (items.length) {
      const r = await actions.run("Importing rules…", () => actions.addConstraints(items));
      if (r === null) return { text: "Import failed.", errors: [], failed: true };
    }
    const n = items.length;
    return { text: `Imported ${n} rule${n === 1 ? "" : "s"}.${skipped ? ` Skipped ${skipped} already in the list.` : ""}`, errors: parsed.errors };
  };

  return (
    <>
      <form className="panel row wrap" onSubmit={add}>
        <GuestPick index={idx} label="Guest one" value={a} onChange={setA} />
        <label className="field"><span>Rule</span>
          <select value={type} onChange={(e) => setType(e.target.value)}>
            <optgroup label="Always honoured">{["together", "apart"].map((k) => <option key={k} value={k}>{TYPES[k]}</option>)}</optgroup>
            <optgroup label="Nice to have">{["prefer_same", "prefer_apart"].map((k) => <option key={k} value={k}>{TYPES[k]}</option>)}</optgroup>
          </select>
        </label>
        <GuestPick index={idx} label="Guest two" value={b} onChange={setB} />
        {soft && <label className="field narrow"><span>Weight</span><input type="number" min="1" max="10" value={weight} onChange={(e) => setWeight(e.target.value)} /></label>}
        <button className="btn primary" disabled={busy}>Add rule</button>
      </form>
      {err && <div className="note warn" role="alert">{err}</div>}
      <CsvBox title="Import rules from CSV" hint="Columns: rule, guest one, guest two, weight. Rule is together, apart, prefer_same or prefer_apart. Guests are matched by exact name." onImport={importCsv} busy={busy} />
      <ul className="list">
        {ev.constraints.map((c) => (
          <li key={c.id}>
            <span className={`rule ${c.type.startsWith("prefer") ? "soft" : "hard"}`}>{TYPES[c.type]}</span>
            <span className="grow">{name(c.a)} &amp; {name(c.b)} {c.type.startsWith("prefer") && c.weight !== 1 && <span className="muted">· weight {c.weight}</span>}</span>
            <button className="btn quiet" disabled={busy} onClick={() => actions.run("Removing…", () => actions.removeConstraint(c.id))}>Remove</button>
          </li>
        ))}
        {!ev.constraints.length && <li className="muted">No rules yet.</li>}
      </ul>
    </>
  );
}
