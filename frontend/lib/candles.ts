export type Fill = {
  side: "buy" | "sell";
  price: number;
  quantity: number;
  amount: number;
  entryDay: number;
  hour?: number;
};

export type Candle = {
  day: number;
  open: number;
  high: number;
  low: number;
  close: number;
  trades: Fill[];
};
