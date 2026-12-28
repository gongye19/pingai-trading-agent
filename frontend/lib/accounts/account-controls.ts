import { research } from "../api/research";
import {
  checkSigner,
  connectBrowser,
  prepareNetwork,
  provider,
  sameAddress,
  watchWallet,
  WalletError,
} from "./browser-wallet";
import { reviewed, type Intent, type Review } from "./account-intent";

export type Section = "withdraw" | "funding" | "transfer" | "mode" | "staking" | "vaults";
export type State = "accepted" | "rejected" | "unknown" | "submitting";
export type Latest = { id: string; state: State; intent: Intent; nonce: number };
export type VaultInfo = {
  address: string;
  name: string;
  lockedUntil?: number;
  closed?: boolean;
  allowDeposits?: boolean;
};
export type Details = {
  spot?: string;
  perp?: string;
  available?: string;
  mode?: string;
  validators?: Array<{ validator: string; name: string }>;
  positions?: Array<{ validator: string; amount: string; lockedUntil: number }>;
  vaults?: Array<{ address: string; equity: string }>;
};

export async function getLatest(owner: string) {
  const result = await research<{ address: string; latest: Latest | null }>("account/controls");
  if (!sameAddress(owner, result.address)) throw new WalletError("account");
  return result.latest;
}
export async function inspect<T extends Details | VaultInfo>(
  address: string,
  section: Section | "vault",
  vault?: string,
) {
  const response = await research<{ owner: string; data: T }>("account/inspect", "POST", {
    address,
    section,
    vault,
  });
  if (!sameAddress(address, response.owner)) throw new WalletError("account");
  return response.data;
}
export async function prepare(address: string, intent: Intent, current: () => boolean) {
  const wallet = provider();
  if (!wallet) throw new WalletError("missing");
  const session = { wallet, current: () => current() && provider() === wallet };
  await prepareNetwork(session, address);
  await checkSigner(session, address);
  const draft = await research<Review>("account/prepare", "POST", { address, intent });
  await checkSigner(session, address);
  reviewed(draft, address, intent);
  return draft;
}

export async function signReview(
  owner: string,
  draft: Review,
  intent: Intent,
  current: () => boolean,
) {
  const wallet = provider();
  if (!wallet) throw new WalletError("missing");
  let changed = false;
  const session = { wallet, current: () => current() && !changed && provider() === wallet };
  if (!sameAddress(owner, await connectBrowser(session))) throw new WalletError("account");
  const unsubscribe = watchWallet(wallet, () => {
    changed = true;
  });
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    await checkSigner(session, owner);
    const data = reviewed(draft, owner, intent);
    const signature = await Promise.race([
      wallet.request({ method: "eth_signTypedData_v4", params: [owner, JSON.stringify(data)] }),
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new WalletError("timeout")), 60000);
      }),
    ]);
    await checkSigner(session, owner);
    reviewed(draft, owner, intent);
    if (typeof signature !== "string" || !/^0x[\da-fA-F]{130}$/.test(signature))
      throw new WalletError("signature");
    return { id: draft.id, signature };
  } finally {
    clearTimeout(timer);
    unsubscribe();
  }
}

export async function confirm(
  owner: string,
  body: { id: string; signature: string },
): Promise<State> {
  const response = await research<{ address: string; state: State; id: string }>(
    "account/confirm",
    "POST",
    body,
  );
  if (!sameAddress(owner, response.address) || body.id !== response.id) return "unknown";
  return response.state === "accepted" || response.state === "rejected"
    ? response.state
    : "unknown";
}
