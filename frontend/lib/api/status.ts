const origin = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

export async function checkApi(): Promise<"ready" | "offline" | "unexpected"> {
  try {
    const response = await fetch(new URL("/api/v1/status", origin), {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    if (!response.ok) return "offline";
    const data = await response.json();
    return data?.status === "ok" && data.network === "testnet" && data.trading_enabled === false
      ? "ready"
      : "unexpected";
  } catch {
    return "offline";
  }
}
