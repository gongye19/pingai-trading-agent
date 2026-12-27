import { gateway } from "./gateway";

export async function checkApi(input: Headers) {
  const access = gateway(input, "page");
  const { publicSite } = access;
  if ("status" in access) return { publicSite, api: "offline", failure: access.status } as const;
  try {
    const response = await fetch(new URL("/api/v1/status", access.base), {
      headers: access.headers,
      redirect: "error",
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    if (!response.ok) return { publicSite, api: "offline", failure: response.status } as const;
    const data = await response.json();
    const safe =
      data?.status === "ok" && data.network === "testnet" && data.trading_enabled === false;
    return { publicSite, api: safe ? "ready" : "unexpected" } as const;
  } catch {
    return { publicSite, api: "offline", failure: 503 } as const;
  }
}
