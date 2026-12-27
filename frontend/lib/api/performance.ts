import { research } from "./research";
type Side = "buy" | "sell";
export type Execution = {
  time: number;
  side: Side;
  price: string;
  size: string;
  oid: string;
  cash: string;
  quantity: string;
};
export type Ledger = {
  id: string;
  address: string;
  symbol: string;
  asOf: string;
  complete: boolean;
  orders: {
    created: string;
    side: Side;
    state: string;
    oid: string | null;
    quantity: string | null;
    average: string | null;
  }[];
  fills: Execution[];
};

export async function performance(id: string, address: string, symbol: string) {
  const data = await research<Ledger>("strategy/performance", "POST", { id });
  if (
    data.id !== id ||
    data.address.toLowerCase() !== address.toLowerCase() ||
    data.symbol.toLowerCase() !== symbol.toLowerCase() ||
    !Array.isArray(data.orders) ||
    !Array.isArray(data.fills) ||
    typeof data.complete !== "boolean" ||
    !Number.isFinite(Date.parse(data.asOf))
  )
    throw new Error("Mismatched strategy receipts");
  return data;
}
