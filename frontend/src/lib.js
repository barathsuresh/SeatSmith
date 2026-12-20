export const TYPES = {
  together: "Must sit together",
  apart: "Must not sit together",
  prefer_same: "Prefer same table",
  prefer_apart: "Prefer different tables",
};

const ALIAS = {
  must_sit_together: "together",
  must_not_sit_together: "apart",
  same: "prefer_same",
  different: "prefer_apart",
  prefer_different: "prefer_apart",
};

export const parseTags = (text) => text.split(/[;,|]/).map((t) => t.trim()).filter(Boolean);

// One distinct hue per family, spread by the golden angle.
export function groupColors(guests) {
  const names = [...new Set(guests.map((g) => g.group).filter(Boolean))].sort();
  return new Map(names.map((n, i) => [n, `hsl(${Math.round((i * 137.5) % 360)} 48% 42%)`]));
}

export function parseCSV(text) {
  const rows = [];
  let row = [], field = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (c === '"') quoted = false;
      else field += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") { row.push(field); field = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(field); field = "";
      if (row.some((f) => f.trim())) rows.push(row.map((f) => f.trim()));
      row = [];
    } else field += c;
  }
  row.push(field);
  if (row.some((f) => f.trim())) rows.push(row.map((f) => f.trim()));
  return rows;
}

export function guestsFromCSV(text) {
  const rows = parseCSV(text);
  if (rows[0]?.[0]?.toLowerCase() === "name") rows.shift();
  const items = [], errors = [];
  rows.forEach((r, i) => {
    if (!r[0]) return errors.push(`Row ${i + 1}: name is missing`);
    items.push({ name: r[0], group: r[1] || "", tags: parseTags(r[2] || "") });
  });
  return { items, errors };
}

export function constraintsFromCSV(text, guests) {
  const rows = parseCSV(text);
  if (["type", "rule"].includes(rows[0]?.[0]?.toLowerCase())) rows.shift();
  const byName = new Map();
  guests.forEach((g) => {
    const k = g.name.toLowerCase();
    byName.set(k, byName.has(k) ? null : g.id); // null = ambiguous
  });
  const items = [], errors = [];
  rows.forEach((r, i) => {
    const type0 = (r[0] || "").toLowerCase().replace(/[\s-]+/g, "_");
    const type = ALIAS[type0] || type0;
    const [a, b] = [r[1], r[2]].map((n) => byName.get((n || "").toLowerCase()));
    if (!TYPES[type]) errors.push(`Row ${i + 1}: unknown rule "${r[0]}"`);
    else if (a === undefined || b === undefined) errors.push(`Row ${i + 1}: guest not found (${a === undefined ? r[1] : r[2]})`);
    else if (a === null || b === null) errors.push(`Row ${i + 1}: more than one guest has that name`);
    else if (a === b) errors.push(`Row ${i + 1}: needs two different guests`);
    else items.push({ type, a, b, weight: Number(r[3]) > 0 ? Number(r[3]) : 1 });
  });
  return { items, errors };
}

export const fmtMs = (ms) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`);
