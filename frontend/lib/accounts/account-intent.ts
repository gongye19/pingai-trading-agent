// Hyperliquid user-signed Testnet actions, independently constructed from the visible
// form. Never relay typed data, a destination, or an L1 connection hash from an API.
export type Mode = "disabled" | "portfolioMargin" | "unifiedAccount";
export type Intent =
  | { kind: "toPerp" | "toSpot" | "withdraw"; amount: string }
  | { kind: "stake" | "unstake"; amount: string }
  | { kind: "delegate" | "undelegate"; amount: string; validator: string }
  | { kind: "mode"; mode: Mode };
export type Review = {
  id: string;
  address: string;
  nonce: number;
  expiresAt: string;
  intent: Intent;
};

const zero = "0x" + "0".repeat(40);
const validAddress = (s: unknown): s is string =>
  typeof s === "string" && s !== zero && /^0x[0-9a-fA-F]{40}$/.test(s);
const field = (name: string, type: string) => ({ name, type });

function exact(input: object, names: string[]) {
  return Object.keys(input).length === names.length && names.every((k) => Object.hasOwn(input, k));
}

// Work in the asset's smallest supported unit and round down. Withdrawals
// keep the existing 1 USDC reserve before applying the selected fraction.
export function balancePortion(
  available: string | undefined,
  kind: Intent["kind"],
  percent: 25 | 50 | 75,
) {
  if (!available || kind === "mode" || !/^\d{1,12}(?:\.\d+)?$/.test(available)) return;
  const places = ["withdraw", "toSpot", "toPerp"].includes(kind) ? 6 : 8;
  const [whole, fraction = ""] = available.split(".");
  const reserve = kind === "withdraw" ? 1000000n : 0n;
  const balance = BigInt(whole + fraction.padEnd(places, "0").slice(0, places));
  const units = ((balance - reserve) * BigInt(percent)) / 100n;
  if (units <= reserve) return;
  const digits = units.toString().padStart(places + 1, "0");
  if (digits.length > places + 7) return;
  return (digits.slice(0, -places) + "." + digits.slice(-places)).replace(/\.?0+$/, "");
}

export function validIntent(value: Intent) {
  if (!value) return false;
  switch (value.kind) {
    case "mode":
      return (
        exact(value, ["kind", "mode"]) &&
        ["disabled", "portfolioMargin", "unifiedAccount"].includes(value.mode)
      );
    case "withdraw":
    case "toPerp":
    case "toSpot":
      return (
        exact(value, ["kind", "amount"]) &&
        typeof value.amount === "string" &&
        /^(0|[1-9]\d{0,6})(\.\d{1,6})?$/.test(value.amount) &&
        Number(value.amount) > (value.kind === "withdraw" ? 1 : 0)
      );
    case "stake":
    case "unstake":
      return (
        exact(value, ["kind", "amount"]) &&
        typeof value.amount === "string" &&
        /^(0|[1-9]\d{0,6})(\.\d{1,8})?$/.test(value.amount) &&
        Number(value.amount) > 0
      );
    case "delegate":
    case "undelegate":
      return (
        exact(value, ["kind", "amount", "validator"]) &&
        validAddress(value.validator) &&
        typeof value.amount === "string" &&
        /^(0|[1-9]\d{0,6})(\.\d{1,8})?$/.test(value.amount) &&
        Number(value.amount) > 0
      );
    default:
      return false;
  }
}

export function reviewed(draft: Review, owner: string, intent: Intent, now = Date.now()) {
  if (
    !draft ||
    !exact(draft, ["id", "address", "nonce", "expiresAt", "intent"]) ||
    !validAddress(owner) ||
    !validAddress(draft.address) ||
    draft.address !== owner.toLowerCase() ||
    !validIntent(intent) ||
    !validIntent(draft.intent) ||
    !Object.entries(intent).every(([k, v]) => (draft.intent as Record<string, string>)[k] === v) ||
    !/^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(draft.id) ||
    !Number.isSafeInteger(draft.nonce) ||
    draft.nonce > now + 30000 ||
    draft.nonce < now - 120000 ||
    !Number.isFinite(Date.parse(draft.expiresAt)) ||
    Date.parse(draft.expiresAt) <= now ||
    Math.abs(Date.parse(draft.expiresAt) - draft.nonce - 120000) > 1000
  )
    throw new Error("Invalid Testnet review");
  const payload = (action: string, fields: ReturnType<typeof field>[], details: object) => {
    const timestamp = action === "Withdraw" ? "time" : "nonce";
    const primaryType = "HyperliquidTransaction:" + action;
    return {
      domain: {
        name: "HyperliquidSignTransaction",
        version: "1",
        chainId: 421614,
        verifyingContract: zero,
      },
      types: {
        EIP712Domain: [
          field("name", "string"),
          field("version", "string"),
          field("chainId", "uint256"),
          field("verifyingContract", "address"),
        ],
        [primaryType]: [field("hyperliquidChain", "string"), ...fields, field(timestamp, "uint64")],
      },
      primaryType,
      message: { hyperliquidChain: "Testnet", ...details, [timestamp]: draft.nonce },
    };
  };
  if (intent.kind === "mode")
    return payload(
      "UserSetAbstraction",
      [field("user", "address"), field("abstraction", "string")],
      {
        user: owner.toLowerCase(),
        abstraction: intent.mode,
      },
    );
  if (intent.kind === "withdraw")
    return payload("Withdraw", [field("destination", "string"), field("amount", "string")], {
      destination: owner.toLowerCase(),
      amount: intent.amount,
    });
  if ("validator" in intent || intent.kind === "stake" || intent.kind === "unstake") {
    const [whole, fraction = ""] = intent.amount.split(".");
    const wei = Number(whole + fraction.padEnd(8, "0"));
    if (!("validator" in intent))
      return payload(intent.kind === "stake" ? "CDeposit" : "CWithdraw", [field("wei", "uint64")], {
        wei,
      });
    return payload(
      "TokenDelegate",
      [field("validator", "address"), field("wei", "uint64"), field("isUndelegate", "bool")],
      {
        validator: intent.validator.toLowerCase(),
        wei,
        isUndelegate: intent.kind === "undelegate",
      },
    );
  }
  return payload("UsdClassTransfer", [field("amount", "string"), field("toPerp", "bool")], {
    amount: intent.amount,
    toPerp: intent.kind === "toPerp",
  });
}
