export type AlertForm = {
  symbol: string;
  side: "buy" | "sell" | null;
  threshold: number | null;
  direction: "above" | "below" | null;
  basis: "price";
  price: string | null;
  missing?: string[];
  interval: number;
  lasts: "today" | "24h" | "7d" | "30d";
  quantity?: string;
  usd?: number;
  leverage?: number;
  cross?: boolean;
  reduce?: boolean;
};

type Translate = (en: string, zh: string) => string;
export type OrderInputs = {
  unit: "quantity" | "usd" | "contracts";
  size: string;
  perContract: string;
  margin: "isolated" | "cross" | "";
  leverage: string;
  interval: string;
  lasts: AlertForm["lasts"];
};

const duration = {
  today: ["today (UTC)", "今天（UTC）"],
  "24h": ["24 hours", "24 小时"],
  "7d": ["7 days", "7 天"],
  "30d": ["30 days", "30 天"],
} as const;
export function durationLabel(value: AlertForm["lasts"], tr: Translate) {
  const [en, zh] = duration[value];
  return tr(en, zh);
}

// The quote and direction must come from the same server response, never a local ticker.
export function usableQuote(f: AlertForm) {
  return (
    typeof f?.symbol === "string" &&
    /^(?:[a-zA-Z0-9]{1,10}:)?[a-zA-Z0-9]{1,12}$/.test(f.symbol) &&
    (f.side === "buy" || f.side === "sell") &&
    f.basis === "price" &&
    typeof f.price === "string" &&
    /^\d+(?:\.\d+)?$/.test(f.price) &&
    Number.isFinite(Number(f.price)) &&
    Number(f.price) > 0 &&
    typeof f.threshold === "number" &&
    f.threshold > 0 &&
    f.threshold <= 1e10 &&
    !String(f.threshold).includes("e") &&
    (f.direction === "above"
      ? Number(f.price) < f.threshold
      : f.direction === "below" && Number(f.price) > f.threshold) &&
    (f.reduce == null || typeof f.reduce === "boolean") &&
    (f.cross == null || typeof f.cross === "boolean") &&
    !(f.quantity != null && f.usd != null) &&
    Object.hasOwn(duration, f.lasts)
  );
}

export function initialInputs(f: AlertForm): OrderInputs {
  return {
    unit: f.usd != null ? "usd" : "quantity",
    size: String(f.quantity ?? f.usd ?? ""),
    perContract: "",
    margin: f.cross == null ? "" : f.cross ? "cross" : "isolated",
    leverage: String(f.leverage ?? ""),
    interval: String(f.interval),
    lasts: f.lasts,
  };
}

const quantityPattern = /^(?:0|[1-9]\d{0,11})(?:\.\d{1,8})?$/;
export function baseQuantity({ unit, size, perContract }: OrderInputs) {
  if (unit === "quantity") return quantityPattern.test(size) && Number(size) > 0 ? size : undefined;
  if (
    unit !== "contracts" ||
    !/^[1-9]\d{0,11}$/.test(size) ||
    !quantityPattern.test(perContract) ||
    !Number(perContract)
  )
    return;
  // The user supplies the multiplier. Never infer contract size from a quote or leverage.
  const [whole, fraction = ""] = perContract.split(".");
  const product = BigInt(size) * BigInt(whole + fraction.padEnd(8, "0"));
  const digits = product.toString().padStart(9, "0");
  const exact = (digits.slice(0, -8) + "." + digits.slice(-8)).replace(/\.?0+$/, "");
  return quantityPattern.test(exact) ? exact : undefined;
}

export function changesMargin(f: AlertForm, values: OrderInputs) {
  return f.leverage != null || f.cross != null || !!values.leverage || !!values.margin;
}

export function alertQuestion(f: AlertForm, input: OrderInputs, tr: Translate) {
  const { unit, size, interval, lasts, margin, leverage } = input;
  if (
    !usableQuote(f) ||
    f.missing?.includes("reduce") ||
    !Object.hasOwn(duration, lasts) ||
    !/^\d{2,6}$/.test(interval) ||
    Number(interval) < 60 ||
    Number(interval) > 604800
  )
    return;
  const reduce = f.reduce ?? f.side === "sell";
  if (
    changesMargin(f, input) &&
    ((margin !== "cross" && margin !== "isolated") || !/^(?:[1-9]|[1-4]\d|50)$/.test(leverage))
  )
    return;
  if (reduce && (leverage || margin)) return;
  const qty = baseQuantity(input);
  const usd =
    unit === "usd" && /^[1-9]\d{0,7}(?:\.\d{1,2})?$/.test(size) && Number(size) <= 10000000;
  if (!qty && !usd) return;
  const base = f.symbol.split(":").at(-1);
  const count =
    unit === "contracts"
      ? tr(size + (size === "1" ? " contract, " : " contracts, "), size + " 张合约，")
      : "";
  const amount = qty
    ? count + tr("quantity ", "实际数量 ") + qty + " " + base
    : tr(size + " USD notional", "名义金额 " + size + " 美元");
  const mode = margin === "cross" ? tr("cross", "全仓") : tr("isolated", "逐仓");
  // Side defaults affect validation, but only explicit intent belongs in the message.
  const intent =
    f.reduce === true
      ? tr("reduce only", "仅减仓")
      : f.reduce === false
        ? f.side === "buy"
          ? tr("open a long", "开多")
          : tr("open a short", "开空")
        : "";
  const risk = leverage && tr(leverage + "x " + mode, mode + " " + leverage + " 倍");
  const terms = [amount, intent, risk].filter(Boolean).join(tr(", ", "，"));
  // Without a quantity or leverage, "contract" distinguishes this request
  // from the older USD-only path even when the previous turn is unavailable.
  const market = usd && !leverage ? "perpetual contract" : "perpetual";
  const way =
    f.direction === "above" ? tr("at or above", "涨到或高于") : tr("at or below", "跌到或低于");
  const action = f.side === "buy" ? tr("buy", "买入") : tr("sell", "卖出");
  const expiry = durationLabel(lasts, tr);
  return tr(
    `Track Hyperliquid Testnet ${f.symbol} ${market}. If the mid price is ${way} ${f.threshold} USD, ${action} ${terms}, valid for ${expiry}, check every ${interval} seconds.`,
    `跟踪 Hyperliquid Testnet ${f.symbol} 永续合约，中间价${way} ${f.threshold} 美元时${action}，${terms}，有效 ${expiry}，每 ${interval} 秒检查一次。`,
  );
}

// Shorten only the standard, fully duplicated prompt. Extra notes (for example
// a contract count or a conflict) belong to the user and must remain visible.
export function alertPrompt(form: AlertForm, answer: string, tr: Translate) {
  if (
    !usableQuote(form) ||
    form.quantity != null ||
    form.usd != null ||
    form.leverage != null ||
    form.cross != null ||
    form.reduce != null ||
    !Array.isArray(form.missing) ||
    form.missing.length !== 3 ||
    !["size", "expiry", "cadence"].every((key) => form.missing!.includes(key))
  )
    return answer;
  const lines = answer.trim().split(/\r?\n/);
  const zh = lines[0] === "请确认这笔条件单。";
  const base = form.symbol.split(":").at(-1);
  const side = form.side === "buy" ? "买入" : "卖出";
  const way = form.direction === "above" ? "涨到或高于" : "跌到或低于";
  const noted = zh
    ? `已记下：${side}，Testnet 中间价现为 ${form.price}，按${way} ${form.threshold} 美元时触发。`
    : `Noted: ${form.side}, Testnet mid now ${form.price}, so at or ${form.direction} ${form.threshold} USD.`;
  if (
    (!zh && lines[0] !== "Please confirm this conditional order.") ||
    lines[1] !== noted ||
    lines[2] !== (zh ? "还需确认：" : "Still needed:") ||
    lines[3] !==
      (zh
        ? `- ${side}多少 ${base}，或按多少美元名义金额${side}`
        : `- How much ${base} to ${form.side}, or the USD notional to ${form.side}`) ||
    !lines[4]?.startsWith(zh ? "- 有效期：" : "- Expiry: ") ||
    !lines[5]?.startsWith(zh ? "- 检查频率，" : "- Polling interval, ") ||
    lines[6] !== "" ||
    lines.length !== 8 ||
    lines[7] !==
      (zh
        ? "只触发一次。尚未创建任务、调整杠杆或下单。"
        : "It triggers once. No task, leverage change or order has been made.")
  )
    return answer;
  return tr(
    `Enter how much ${base} to ${form.side}, or switch to USD notional.`,
    `请填写${side}多少 ${base}，或切换到美元名义金额。`,
  );
}
