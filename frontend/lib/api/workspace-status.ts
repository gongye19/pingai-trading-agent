import type { checkApi } from "./status";

export async function workspaceStatus(): Promise<Awaited<ReturnType<typeof checkApi>>> {
  try {
    const response = await fetch("/api/status", {
      headers: { "X-PingAI": "workspace" },
      credentials: "omit",
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(5000),
    });
    const status = await response.json();
    if (
      typeof status?.publicSite === "boolean" &&
      (status.api === "offline" || (response.ok && ["ready", "unexpected"].includes(status.api)))
    ) return status;
  } catch {
    // Without a verified site mode, never fall back to a local workspace.
  }
  return { publicSite: true, api: "offline", failure: 503 };
}
