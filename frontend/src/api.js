const BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

// 503/429 = the service is momentarily full (account concurrency or rate limit): wait a beat and retry.
async function req(method, path, body) {
  for (let attempt = 0; ; attempt++) {
    const res = await fetch(BASE + path, {
      method,
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if ((res.status === 503 || res.status === 429) && attempt < 3) {
      await new Promise((r) => setTimeout(r, 400 * 2 ** attempt + Math.random() * 300));
      continue;
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const busy = res.status === 503 || res.status === 429;
      throw Object.assign(new Error(busy ? "The planner is busy right now. Try again in a moment." : data.error || `Request failed (${res.status})`), { status: res.status });
    }
    return data;
  }
}

export const api = {
  createEvent: (name) => req("POST", "/events", { name }),
  demo: (guests = 300) => req("POST", "/demo", { guests }),
  getEvent: (id) => req("GET", `/events/${id}`),
  status: (id) => req("GET", `/events/${id}/status`),
  putTables: (id, tables) => req("PUT", `/events/${id}/tables`, { tables }),
  addGuests: (id, guests) => req("POST", `/events/${id}/guests`, { guests }),
  delGuest: (id, gid) => req("DELETE", `/events/${id}/guests/${gid}`),
  addCons: (id, constraints) => req("POST", `/events/${id}/constraints`, { constraints }),
  delCon: (id, cid) => req("DELETE", `/events/${id}/constraints/${cid}`),
  solve: (id) => req("POST", `/events/${id}/solve`),
  resolve: (id) => req("POST", `/events/${id}/resolve`),
};
