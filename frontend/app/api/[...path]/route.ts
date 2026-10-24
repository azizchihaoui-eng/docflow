import type { NextRequest } from "next/server";

// Server-side proxy: the browser only talks to this frontend ("/api/..."), this forwards to the backend.
// - Same origin for the browser → the session cookie is a normal first-party cookie.
// - On Google Cloud Run (BACKEND_AUTH=google) every forwarded request carries a short-lived ID token
//   of the frontend's service account. The backend accepts ONLY such signed requests (Cloud Run IAM),
//   so it is not reachable from the internet directly – no secret involved, Google issues the token.
// Locally (docker compose) the browser calls the backend directly and this route is not used.

export const dynamic = "force-dynamic";

const BACKEND = process.env.BACKEND_URL || "http://localhost:8000";
// Headers the backend needs: body type, session cookie, Origin (CSRF check), client IP (login lockout)
const FORWARD = ["content-type", "cookie", "origin", "accept", "user-agent", "x-forwarded-for"];
const DROP = ["content-encoding", "content-length", "transfer-encoding", "connection", "set-cookie"];

let cached: { token: string; expires: number } | null = null;

async function idToken(): Promise<string | null> {
  if (process.env.BACKEND_AUTH !== "google") return null;
  if (cached && cached.expires > Date.now()) return cached.token;
  const url =
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity" +
    `?audience=${encodeURIComponent(BACKEND)}`;
  const res = await fetch(url, { headers: { "Metadata-Flavor": "Google" }, cache: "no-store" });
  if (!res.ok) throw new Error(`ID token: ${res.status}`);
  cached = { token: await res.text(), expires: Date.now() + 50 * 60 * 1000 }; // tokens live 60 min
  return cached.token;
}

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const target = `${BACKEND}/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;

  const headers = new Headers();
  for (const h of FORWARD) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }
  const token = await idToken();
  if (token) headers.set("authorization", `Bearer ${token}`);

  const init: RequestInit & { duplex?: "half" } = { method: req.method, headers, redirect: "manual", cache: "no-store" };
  if (req.method !== "GET" && req.method !== "HEAD") {
    init.body = req.body; // streamed through (uploads)
    init.duplex = "half";
  }

  const res = await fetch(target, init);
  const out = new Headers();
  res.headers.forEach((value, key) => {
    if (!DROP.includes(key)) out.set(key, value);
  });
  for (const c of res.headers.getSetCookie()) out.append("set-cookie", c); // login / logout
  return new Response(res.body, { status: res.status, headers: out });
}

export { proxy as DELETE, proxy as GET, proxy as PATCH, proxy as POST, proxy as PUT };
