// The injected provider is consulted only following an explicit user action.
// Network requests happen only while preparing a review, never during a signature.
export type Provider = {
  request(args: { method: string; params?: unknown[] }): Promise<unknown>;
  on(event: string, handler: () => void): void;
  removeListener(event: string, handler: () => void): void;
};

export function provider(): Provider | undefined {
  const p = (window as Window & { ethereum?: Provider }).ethereum;
  if (
    p &&
    typeof p.request === "function" &&
    typeof p.on === "function" &&
    typeof p.removeListener === "function"
  )
    return p;
}

export function watchWallet(p: Provider, changed: () => void) {
  const events = ["accountsChanged", "chainChanged", "disconnect"];
  for (const event of events) p.on(event, changed);
  return () => {
    for (const event of events) p.removeListener(event, changed);
  };
}

export type WalletIssue =
  | "missing"
  | "changed"
  | "account"
  | "chain"
  | "unknownChain"
  | "cancelled"
  | "timeout"
  | "invalid"
  | "expired"
  | "signature"
  | "unavailable";
export class WalletError extends Error {
  issue: WalletIssue;
  constructor(issue: WalletIssue) {
    super(issue);
    this.issue = issue;
  }
}
const zero = "0x" + "0".repeat(40);
export function address(value: unknown): value is string {
  return typeof value === "string" && /^0x[0-9a-fA-F]{40}$/.test(value) && value !== zero;
}

export function sameAddress(a: unknown, b: unknown) {
  return address(a) && address(b) && a.toLowerCase() === b.toLowerCase();
}
export type WalletSession = { wallet: Provider; current: () => boolean };
function ensure(session: WalletSession) {
  if (!session.current()) throw new WalletError("changed");
}
async function rpc(session: WalletSession, method: string, params?: unknown[]) {
  ensure(session);
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    const result = await Promise.race([
      session.wallet.request(params ? { method, params } : { method }),
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new WalletError("timeout")), 60000);
      }),
    ]);
    ensure(session);
    return result;
  } catch (error) {
    if (error instanceof WalletError) throw error;
    const code = (error as { code?: number })?.code;
    if (method === "wallet_switchEthereumChain" && code === 4902)
      throw new WalletError("unknownChain");
    if (code === 4001) throw new WalletError("cancelled");
    throw new WalletError(method.startsWith("wallet_") ? "chain" : "unavailable");
  } finally {
    clearTimeout(timer);
  }
}

async function account(session: WalletSession, method: string) {
  const list = await rpc(session, method);
  if (!Array.isArray(list) || !address(list[0])) throw new WalletError("account");
  return list[0];
}

// Initial connection can itself emit accountsChanged. Never bind a different address.
export async function connectBrowser(session: WalletSession) {
  const selected = await account(session, "eth_requestAccounts");
  if (!sameAddress(selected, await account(session, "eth_accounts")))
    throw new WalletError("account");
  return selected;
}
const sepolia = { chainId: "0x66eee" };
async function onSepolia(session: WalletSession) {
  const chain = await rpc(session, "eth_chainId");
  return typeof chain === "string" && chain.toLowerCase() === sepolia.chainId;
}

// A successful add need not select the chain. Read the provider again in
// either case, before subscribing to changes that invalidate a prepared draft.
export async function prepareNetwork(session: WalletSession, owner: string) {
  if (!sameAddress(await connectBrowser(session), owner)) throw new WalletError("account");
  if (await onSepolia(session)) return;
  try {
    await rpc(session, "wallet_switchEthereumChain", [{ ...sepolia }]);
  } catch (error) {
    if (!(error instanceof WalletError) || error.issue !== "unknownChain") throw error;
    await rpc(session, "wallet_addEthereumChain", [{
      ...sepolia,
      chainName: "Arbitrum Sepolia",
      nativeCurrency: { name: "Ether", symbol: "ETH", decimals: 18 },
      rpcUrls: ["https://sepolia-rollup.arbitrum.io/rpc"],
      blockExplorerUrls: ["https://sepolia.arbiscan.io"],
    }]);
    if (!(await onSepolia(session))) {
      if (!sameAddress(await account(session, "eth_accounts"), owner))
        throw new WalletError("account");
      await rpc(session, "wallet_switchEthereumChain", [{ ...sepolia }]);
    }
  }
  await checkSigner(session, owner);
}
export async function checkSigner(session: WalletSession, owner: string) {
  if (!sameAddress(await account(session, "eth_accounts"), owner)) throw new WalletError("account");
  if (!(await onSepolia(session))) throw new WalletError("chain");
  ensure(session);
}

const primaryType = "HyperliquidTransaction:ApproveAgent";
const domain = {
  name: "HyperliquidSignTransaction",
  version: "1",
  chainId: 421614,
  verifyingContract: zero,
};
const types = {
  EIP712Domain: [
    { name: "name", type: "string" },
    { name: "version", type: "string" },
    { name: "chainId", type: "uint256" },
    { name: "verifyingContract", type: "address" },
  ],
  [primaryType]: [
    { name: "hyperliquidChain", type: "string" },
    { name: "agentAddress", type: "address" },
    { name: "agentName", type: "string" },
    { name: "nonce", type: "uint64" },
  ],
};

function matches(value: unknown, expected: unknown): boolean {
  if (value === expected) return true;
  if (
    !expected ||
    typeof expected !== "object" ||
    !value ||
    typeof value !== "object" ||
    Array.isArray(expected) !== Array.isArray(value) ||
    Object.keys(value).length !== Object.keys(expected).length
  )
    return false;
  return Object.entries(expected).every(
    ([key, v]) => Object.hasOwn(value, key) && matches((value as Record<string, unknown>)[key], v),
  );
}
export function validTime(value: unknown): value is string {
  return (
    typeof value === "string" &&
    /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|\+00:00)$/.test(value) &&
    Number.isFinite(Date.parse(value))
  );
}
export function agentId(value: unknown): value is string {
  return typeof value === "string" && /^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i.test(value);
}
export function agentName(value: unknown): value is string {
  return typeof value === "string" && /^PingAI-[a-f0-9]{8}$/.test(value);
}
export function reviewAgent(raw: unknown, owner: string, now = Date.now()) {
  const data = raw as {
    id?: unknown;
    expiresAt?: unknown;
    agentAddress?: unknown;
    typedData?: { message?: { nonce?: unknown; agentName?: unknown } };
  } | null;
  const { id, expiresAt, agentAddress, typedData } = data ?? {};
  const { nonce, agentName: name } = typedData?.message ?? {};
  if (
    !address(owner) ||
    !address(agentAddress) ||
    sameAddress(owner, agentAddress) ||
    !agentId(id) ||
    !validTime(expiresAt) ||
    !agentName(name) ||
    name !== "PingAI-" + id.slice(0, 8).toLowerCase() ||
    typeof nonce !== "number" ||
    !Number.isSafeInteger(nonce)
  )
    throw new WalletError("invalid");
  if (Date.parse(expiresAt) <= now) throw new WalletError("expired");
  if (nonce > now + 30000 || nonce < now - 330000 || Date.parse(expiresAt) > now + 330000)
    throw new WalletError("invalid");
  const message = { hyperliquidChain: "Testnet", agentAddress, agentName: name, nonce };
  // Compare the entire object including ordered type definitions; never sign opaque server data.
  const approved = { domain, types, primaryType, message };
  if (!matches(typedData, approved)) throw new WalletError("invalid");
  return { id, agentAddress, expiresAt, typedData: approved };
}
export type Challenge = ReturnType<typeof reviewAgent>;

export async function signAgent(session: WalletSession, owner: string, draft: Challenge) {
  await checkSigner(session, owner);
  const { typedData } = reviewAgent(draft, owner);
  const signature = await rpc(session, "eth_signTypedData_v4", [owner, JSON.stringify(typedData)]);
  await checkSigner(session, owner);
  reviewAgent(draft, owner);
  if (typeof signature !== "string" || !/^0x[a-fA-F0-9]{130}$/.test(signature))
    throw new WalletError("signature");
  ensure(session);
  return { id: draft.id, signature };
}
