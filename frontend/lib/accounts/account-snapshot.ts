import type { Balance, Trade } from "../api/operations";

export type AccountSnapshot = {
  data?: Balance;
  failed?: boolean;
  unverified?: boolean;
};

export function lostBinding(error: unknown) {
  return (
    error instanceof Error && "status" in error && [401, 403, 409].includes(Number(error.status))
  );
}

function complete(value: Balance) {
  return (
    Number.isFinite(value.asOf) &&
    Number.isFinite(new Date(value.asOf).valueOf()) &&
    [value.equity, value.margin, value.available].every(
      (n) => typeof n === "string" && n.trim() && Number.isFinite(Number(n)),
    ) &&
    [value.positions, value.orders, value.history, value.fills].every(Array.isArray)
  );
}

// Each verified binding owns one reader. Navigation keeps it alive; a new binding
// gets a new closure, so a late request cannot overwrite the next account.
export function accountSnapshot(owner: string | undefined, address: string | null | undefined) {
  if (!owner || !address) return;
  const bound = address.toLowerCase();
  const listeners = new Set<() => void>();
  let state: AccountSnapshot = {};
  let pending: Promise<AccountSnapshot> | undefined;

  async function update(read: () => Promise<Balance>) {
    try {
      const data = await Promise.resolve().then(read);
      if (data?.address?.toLowerCase() !== bound || (data.network && data.network !== "testnet"))
        state = { unverified: true };
      else if (!complete(data) || (state.data && data.asOf < state.data.asOf))
        state = { ...state, failed: true };
      else state = { data };
    } catch (error) {
      state = lostBinding(error) ? { unverified: true } : { ...state, failed: true };
    } finally {
      pending = undefined;
      listeners.forEach((notify) => notify());
    }
    return state;
  }
  return {
    key: JSON.stringify([owner, bound]),
    address,
    current: () => state,
    subscribe(notify: () => void) {
      listeners.add(notify);
      return () => {
        listeners.delete(notify);
      };
    },
    refresh: (read: () => Promise<Balance>) => (pending ??= update(read)),
  };
}

// Receipts come from operations, not the balance response. Never show a
// different binding's requests, even when the first balance read fails.
export function accountRequests(trades: Trade[], address: string, unverified?: boolean) {
  return unverified ? [] : trades.filter((t) => t.address === address).slice(0, 10);
}

export type AccountReader = NonNullable<ReturnType<typeof accountSnapshot>>;

const format = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
export function displayAmount(value?: string) {
  if (value == null || !String(value).trim() || !Number.isFinite(Number(value))) return "—";
  // Pass decimal strings straight to Intl to avoid losing digits in large balances.
  const rounded = format.format(value as `${number}`);
  if (Number(value) !== 0 && (rounded === "0.00" || rounded === "-0.00"))
    return Number(value) < 0 ? ">−0.01" : "<0.01";
  return rounded;
}
