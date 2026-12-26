import { useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import {
  Bitcoin,
  ChartCandlestick,
  Check,
  Globe2,
  Layers3,
  UserRound,
  Settings2,
  Wallet,
  BrainCircuit,
  ChevronDown,
  Cable,
  RotateCw,
  Server,
} from "lucide-react";
import {
  type Preferences,
  providers,
  connectionSettings,
  publicAddress,
  modelName,
  emptyConnections,
} from "../lib/preferences";
import { Sheet } from "./panels";
import { useText } from "./language";

export function Account({
  initialTab,
  api,
  reset,
  value,
  save,
  close,
}: {
  initialTab: "profile" | "settings";
  api: "ready" | "offline" | "unexpected";
  reset: () => void;
  value: Preferences;
  save: (next: Preferences) => void;
  close: () => void;
}) {
  const router = useRouter();
  const [checking, refresh] = useTransition();
  const [draft, set] = useState(value);
  const tr = useText();
  const [tab, switchTo] = useState(initialTab);
  const [links, configure] = useState(value.connections ?? emptyConnections);
  const [expanded, expand] = useState("");
  const [error, warn] = useState("");
  const options = [
    ["stocks", ChartCandlestick, tr("US Stocks", "美股"), "NVDA · AAPL · GOOGL"],
    ["crypto", Bitcoin, tr("Digital Assets", "虚拟资产"), "BTC · ETH · SOL"],
    [
      "both",
      Layers3,
      tr("Both markets", "两者都关注"),
      tr("US stocks and digital assets", "美股和虚拟资产"),
    ],
  ] as const;
  return (
    <Sheet title={tr("Account", "账户")} close={close} center>
      <form
        className="account-form"
        onSubmit={(e) => {
          e.preventDefault();
          const invalid =
            links.provider && !modelName(links.model.trim())
              ? "model"
              : links.address && !publicAddress(links.address.trim())
                ? "wallet"
                : "";
          if (invalid) {
            switchTo("settings");
            expand(invalid);
            warn(invalid);
            return;
          }
          save({
            ...draft,
            connections: connectionSettings({
              ...links,
              address: links.address.trim(),
              model: links.model.trim(),
            }),
          });
        }}
      >
        <div className="account-tabs">
          <button type="button" aria-pressed={tab === "profile"} onClick={() => switchTo("profile")}>
            <UserRound size={16} />
            {tr("Profile", "个人资料")}
          </button>
          <button type="button" aria-pressed={tab === "settings"} onClick={() => switchTo("settings")}>
            <Settings2 size={16} />
            {tr("Settings")}
          </button>
        </div>
        {tab === "profile" ? (
          <div className="sheet-body preferences">
            <div className="entity">
              <span className="avatar">D</span>
              <span>
                <b>{tr("Demo user", "演示用户")}</b>
                <small>{tr("Personal workspace", "个人工作区")}</small>
              </span>
            </div>
            <fieldset>
              <legend>{tr("Markets to follow", "关注市场")}</legend>
              <p>
                {tr(
                  "Personalize your watchlist and market updates. Your saved work stays available across markets.",
                  "选择首页展示的行情和市场资讯。其他页面仍可查看所有市场的记录。",
                )}
              </p>
              {options.map(([key, Icon, title, description]) => (
                <label key={key} className="preference-row">
                  <input
                    type="radio"
                    name="interest"
                    value={key}
                    checked={draft.interest === key}
                    onChange={() => set({ ...draft, interest: key })}
                  />
                  <Icon size={19} />
                  <span>
                    {title}
                    <small>{description}</small>
                  </span>
                  <span className="radio-check">{draft.interest === key && <Check size={13} />}</span>
                </label>
              ))}
            </fieldset>
            <label className="language-field">
              <span>
                <Globe2 size={17} />
                {tr("Language", "界面语言")}
              </span>
              <select
                value={draft.language}
                onChange={(e) => set({ ...draft, language: e.target.value as Preferences["language"] })}
              >
                <option value="en" lang="en">
                  English
                </option>
                <option value="zh-CN" lang="zh-CN">
                  简体中文
                </option>
              </select>
            </label>
          </div>
        ) : (
          <div className="sheet-body connections">
            <h3>{tr("Connections", "连接管理")}</h3>
            <p>
              {tr(
                "Local setup only. Saving doesn’t connect services or authorize trades. Never enter keys or recovery phrases.",
                "仅在本地保存配置，不会连接服务或授权交易。请勿输入任何密钥或助记词。",
              )}
            </p>
            {(
              [
                [
                  "model",
                  BrainCircuit,
                  tr("AI model", "大模型"),
                  links.provider
                    ? [links.provider, modelName(links.model) ? links.model : ""]
                        .filter(Boolean)
                        .join(" · ")
                    : tr("Choose a provider and model", "选择服务商和模型"),
                ],
                [
                  "wallet",
                  Wallet,
                  tr("Wallet", "账户钱包"),
                  publicAddress(links.address)
                    ? links.address.slice(0, 6) + "…" + links.address.slice(-4)
                    : tr("Public address only", "仅填写公开地址"),
                ],
                ["testnet", Cable, "Hyperliquid", tr("Testnet · Read only", "测试网 · 只读")],
              ] as const
            ).map(([key, Icon, title, detail]) => {
              const active = expanded === key;
              const setUp =
                key === "model"
                  ? !!links.provider && modelName(links.model)
                  : key === "wallet"
                    ? publicAddress(links.address)
                    : links.testnet;
              return (
                <div className="connection" key={key}>
                  <button
                    type="button"
                    className="line"
                    aria-expanded={active}
                    onClick={() => expand(active ? "" : key)}
                  >
                    <span className="entity">
                      <span className="service-icon">
                        <Icon size={19} />
                      </span>
                      <span>
                        <b>{title}</b>
                        <small>{detail}</small>
                      </span>
                    </span>
                    <small>{setUp ? tr("Draft", "草稿") : tr("Not connected", "未连接")}</small>
                    <ChevronDown size={15} />
                  </button>
                  {active && (
                    <div className="connection-fields">
                      {key === "model" ? (
                        <>
                          <label>
                            {tr("Provider", "模型服务商")}
                            <select
                              value={links.provider}
                              onChange={(e) => {
                                configure({
                                  ...links,
                                  provider: e.target.value as typeof links.provider,
                                  model: "",
                                });
                                warn("");
                              }}
                            >
                              <option value="">{tr("Select provider", "选择服务商")}</option>
                              {providers.map((v) => (
                                <option key={v} value={v}>
                                  {v}
                                </option>
                              ))}
                            </select>
                          </label>
                          {links.provider && (
                            <label>
                              {tr("Model ID", "模型名称")}
                              <input
                                value={links.model}
                                maxLength={80}
                                autoComplete="off"
                                onChange={(e) => {
                                  configure({ ...links, model: e.target.value });
                                  warn("");
                                }}
                                placeholder={tr(
                                  "Model name only, no API key",
                                  "只填模型名称，勿填 API 密钥",
                                )}
                              />
                            </label>
                          )}
                          {error === "model" && (
                            <p role="alert">
                              {tr(
                                "Enter a valid model ID without credentials.",
                                "请填写有效的模型名称，不要包含凭据。",
                              )}
                            </p>
                          )}
                        </>
                      ) : key === "wallet" ? (
                        <>
                          <label>
                            {tr("Public wallet address", "钱包公开地址")}
                            <input
                              autoComplete="off"
                              spellCheck={false}
                              placeholder="0x…"
                              value={links.address}
                              onChange={(e) => {
                                configure({ ...links, address: e.target.value, testnet: false });
                                warn("");
                              }}
                            />
                          </label>
                          <p>
                            {tr(
                              "Only a public 0x address is stored in this browser. No signature is requested.",
                              "浏览器仅保存 0x 开头的公开地址，不请求签名。",
                            )}
                          </p>
                          {error === "wallet" && (
                            <p role="alert">
                              {tr(
                                "Use 0x followed by 40 hexadecimal characters.",
                                "请输入 0x 和 40 位十六进制字符。",
                              )}
                            </p>
                          )}
                        </>
                      ) : (
                        <>
                          <p>
                            {tr(
                              "Testnet only. No order routing or signing access.",
                              "仅限测试网，禁止发送订单和签名。",
                            )}
                          </p>
                          {publicAddress(links.address) ? (
                            <label className="venue-choice">
                              <input
                                type="checkbox"
                                checked={links.testnet}
                                onChange={(e) => configure({ ...links, testnet: e.target.checked })}
                              />
                              {tr(
                                "Use wallet for read-only testnet preview",
                                "将钱包用于只读测试网预览",
                              )}
                            </label>
                          ) : (
                            <button type="button" className="secondary" onClick={() => expand("wallet")}>
                              {tr("Set up wallet first", "先设置账户钱包")}
                            </button>
                          )}
                        </>
                      )}
                      {setUp && (
                        <button
                          className="subtle"
                          type="button"
                          onClick={() => {
                            warn("");
                            configure(
                              key === "model"
                                ? { ...links, provider: "", model: "" }
                                : key === "wallet"
                                  ? { ...links, address: "", testnet: false }
                                  : { ...links, testnet: false },
                            );
                          }}
                        >
                          {tr("Clear configuration", "清除配置")}
                        </button>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
            <h3>{tr("Workspace", "工作区")}</h3>
            <div className="line service-status">
              <span className="entity">
                <Server size={16} />
                {tr("API status")}
              </span>
              <small>
                {api === "ready"
                  ? tr("Connected · Testnet", "已连接 · 测试网")
                  : api === "offline"
                    ? tr("Offline")
                    : tr("Unexpected response")}
              </small>
              <button
                className="icon-btn"
                type="button"
                aria-label={tr("Check connection")}
                disabled={checking}
                aria-busy={checking}
                onClick={() => refresh(() => router.refresh())}
              >
                <RotateCw />
              </button>
            </div>
            <div className="line">
              <small>
                {tr("Order routing")} · {tr("Disabled")}
              </small>
              <button className="subtle" type="button" onClick={reset}>
                {tr("Reset demo data")}
              </button>
            </div>
          </div>
        )}
        <div className="actions account-footer">
          <button className="secondary" type="button" onClick={close}>
            {tr("Cancel")}
          </button>
          <button className="primary">{tr("Save changes")}</button>
        </div>
      </form>
    </Sheet>
  );
}
