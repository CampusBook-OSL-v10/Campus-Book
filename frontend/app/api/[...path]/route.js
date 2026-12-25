// Same-origin proxy: the browser calls /api/..., this forwards to FastAPI.
// BACKEND_URL is read at run time, so one image works in Docker and on a laptop.
export const dynamic = "force-dynamic";

async function forward(request, { params }) {
  const { path } = await params;
  if (path.some((p) => p === "." || p === "..")) {
    return Response.json({ detail: "bad path" }, { status: 400 });
  }
  const base = process.env.BACKEND_URL || "http://127.0.0.1:8000";
  const target = `${base}/${path.map(encodeURIComponent).join("/")}${new URL(request.url).search}`;

  const headers = {};
  for (const name of ["authorization", "content-type"]) {
    const value = request.headers.get(name);
    if (value) headers[name] = value;
  }
  const hasBody = !["GET", "HEAD"].includes(request.method);
  try {
    const res = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.text() : undefined,
      cache: "no-store",
    });
    return new Response(await res.text(), {
      status: res.status,
      headers: { "content-type": res.headers.get("content-type") || "application/json" },
    });
  } catch {
    return Response.json({ detail: "backend unreachable" }, { status: 502 });
  }
}

export { forward as GET, forward as POST, forward as DELETE };
