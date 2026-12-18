const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, OPTIONS", "Access-Control-Allow-Headers": "*" };
export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
    const raw = new URL(request.url).searchParams.get("nums") || "";
    const nums = raw.split(",").map((s) => s.trim()).filter(Boolean).map(Number).filter(Number.isFinite);
    const mean = nums.length ? Math.floor(nums.reduce((a, b) => a + b, 0) / nums.length) : 0;
    return new Response(JSON.stringify({ code: env.CODE, mean }), { headers: { "Content-Type": "application/json", ...CORS } });
  },
};
