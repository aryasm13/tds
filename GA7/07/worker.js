// worker.js: the notes API with its access-control, authentication and SSRF bugs fixed.
// USERS (token -> name) and NOTES (id -> {owner, text}) come from your own starter worker.js:
// put them in wrangler.jsonc as vars, so no exercise values live in this file.

const APPROVED_PREVIEW = "https://example.com/";

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

// Fail closed: exactly "Bearer <known token>", anything else is no user.
function userOf(request, USERS) {
  const header = request.headers.get("Authorization") || "";
  const m = header.match(/^Bearer ([A-Za-z0-9_]+)$/);
  if (!m || !Object.prototype.hasOwnProperty.call(USERS, m[1])) return null;
  return USERS[m[1]];
}

function approvedPreview(value) {
  if (typeof value !== "string" || value !== value.trim()) return false;
  try {
    const u = new URL(value);
    return u.href === APPROVED_PREVIEW && u.username === "" && u.password === "";
  } catch {
    return false;
  }
}

export default {
  async fetch(request, env) {
    const USERS = JSON.parse(env.USERS), NOTES = JSON.parse(env.NOTES);
    try {
      const url = new URL(request.url);
      const user = userOf(request, USERS);
      if (!user) return json({ error: "unauthorised" }, 401);

      const match = url.pathname.match(/^\/notes\/([^/]*)\/?$/);
      if (match) {
        const id = match[1];
        const note = /^[0-9]{1,10}$/.test(id) && Object.prototype.hasOwnProperty.call(NOTES, id) ? NOTES[id] : null;
        // Someone else's note and a missing note look exactly the same.
        if (!note || note.owner !== user) return json({ error: "not found" }, 404);
        return json({ id: Number(id), owner: note.owner, text: note.text });
      }

      if (url.pathname === "/preview") {
        const targets = url.searchParams.getAll("url");
        if (targets.length !== 1 || !approvedPreview(targets[0])) return json({ error: "url not allowed" }, 400);
        const res = await fetch(APPROVED_PREVIEW, { redirect: "manual" });  // fixed target, redirects not followed
        return json({ status: res.status });
      }

      return json({ error: "not found" }, 404);
    } catch {
      return json({ error: "bad request" }, 400);
    }
  },
};
