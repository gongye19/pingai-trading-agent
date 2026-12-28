import { checkApi } from "../../../lib/api/status";

// Only probe the upstream on workspace entry. This probe never creates a visitor.
export async function GET(request: Request) {
  const headers = new Headers(request.headers);
  headers.delete("cookie");
  headers.delete("x-workspace-id");
  const state = await checkApi(headers);
  return Response.json(state, {
    status: state.failure ?? 200,
    headers: { "Cache-Control": "no-store" },
  });
}
