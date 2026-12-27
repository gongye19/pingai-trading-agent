// Liveness only. Railway probes do not have a visitor identity or an edge IP.
export function GET() {
  return Response.json({ ok: true });
}
