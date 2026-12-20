import { useId, useMemo, useState } from "react";

// Guest search box: type a name, pick from the list. `onPick(id | null)` fires as the text changes.
export function useGuestIndex(guests) {
  return useMemo(() => {
    const base = (g) => `${g.name} (${g.group || "no family"})`;
    const n = new Map();
    guests.forEach((g) => n.set(base(g), (n.get(base(g)) || 0) + 1));
    const map = new Map(), labels = [];
    guests.forEach((g) => {
      const l = n.get(base(g)) > 1 ? `${base(g)} #${g.id.slice(-3)}` : base(g);
      labels.push(l);
      map.set(l.toLowerCase(), g.id);
    });
    // A bare name works too when only one guest has it, so typing "Meera Iyer" needs no dropdown click.
    const bare = new Map();
    guests.forEach((g) => bare.set(g.name.trim().toLowerCase(), bare.has(g.name.trim().toLowerCase()) ? null : g.id));
    bare.forEach((id, k) => id && !map.has(k) && map.set(k, id));
    return { labels, map };
  }, [guests]);
}

export function GuestPick({ index, value, onChange, label, placeholder = "Start typing a name" }) {
  const listId = useId();
  return (
    <label className="field">
      <span>{label}</span>
      <input list={listId} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} autoComplete="off" />
      <datalist id={listId}>{index.labels.map((l) => <option key={l} value={l} />)}</datalist>
    </label>
  );
}

// Paste or upload CSV text; `onImport(text)` returns a result message.
export function CsvBox({ title, hint, onImport, busy }) {
  const [text, setText] = useState("");
  const [msg, setMsg] = useState(null);
  const [fileKey, setFileKey] = useState(0);
  const load = async (file) => file && setText(await file.text());
  const go = async () => {
    const r = await onImport(text);
    setMsg(r);
    if (r && !r.errors?.length && !r.failed) { setText(""); setFileKey((k) => k + 1); }  // imported cleanly: an accidental second click can't import it again
  };
  return (
    <details className="csv">
      <summary>{title}</summary>
      <p className="hint">{hint}</p>
      <textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste CSV here" spellCheck={false} />
      <div className="row">
        <input key={fileKey} type="file" accept=".csv,text/csv" onChange={(e) => load(e.target.files[0])} aria-label="Choose a CSV file" />
        <button className="btn" disabled={busy || !text.trim()} onClick={go}>Import</button>
      </div>
      {msg && (
        <div className={msg.errors?.length ? "note warn" : "note ok"} role="status">
          {msg.text}
          {msg.errors?.slice(0, 5).map((e) => <div key={e}>{e}</div>)}
          {msg.errors?.length > 5 && <div>…and {msg.errors.length - 5} more</div>}
        </div>
      )}
    </details>
  );
}
