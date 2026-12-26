import { MemoryPage, LocalAccount } from "./memory";
import { useState, useTransition, useEffect, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import {
  Bitcoin,
  ChartCandlestick,
  Check,
  Globe2,
  Layers3,
  Wallet,
  BrainCircuit,
  ChevronDown,
  Cable,
  RotateCw,
  Server,
} from "lucide-react";
import {
  type Preferences,
  type SettingsTab,
  providers,
  connectionSettings,
  publicAddress,
  modelName,
  emptyConnections,
} from "../lib/preferences";
import { Avatar } from "./navigation";
import { useText } from "./language";

type Props = {
  bell: ReactNode;
  tab: SettingsTab;
  api: "ready" | "offline" | "unexpected";
  value: Preferences;
  save: (next: Preferences) => void;
  reset: () => void;
  storageError: boolean;
};

function Card({
  title,
  children,
  hint,
  changed,
  submit,
}: {
  title: string;
  children: ReactNode;
  hint: string;
  changed?: boolean;
  submit?: () => void;
}) {
  const tr = useText();
  return (
    <form
      className="setting-card"
      onSubmit={(e) => {
        e.preventDefault();
        if (changed) submit?.();
      }}
    >
      <div className="setting-body">
        <h2>{title}</h2>
        {children}
      </div>
      <footer>
        <span>{hint}</span>
        {submit && (
          <button type="submit" className="primary" disabled={!changed}>
            {tr("Save", "保存")}
          </button>
        )}
      </footer>
    </form>
  );
}

function Profile({ value, save }: Pick<Props, "value" | "save">) {
  const tr = useText();
  const [draft, set] = useState(value);
  useEffect(() => {
    set((prev) => ({ ...prev, interest: value.interest, language: value.language }));
  }, [value.language, value.interest]);
  const [invalid, fail] = useState(false);
  const [uploading, busy] = useState(false);
  async function upload(file: File) {
    fail(false);
    busy(true);
    try {
      if (!["image/png", "image/webp", "image/jpeg"].includes(file.type) || file.size > 2 * 1024 * 1024)
        throw Error();
      const image = await createImageBitmap(file);
      const size = Math.min(image.width, image.height);
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 160;
      const ctx = canvas.getContext("2d")!;
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, 160, 160);
      ctx.drawImage(
        image,
        (image.width - size) / 2,
        (image.height - size) / 2,
        size,
        size,
        0,
        0,
        160,
        160,
      );
      image.close();
      const avatar = canvas.toDataURL("image/jpeg", 0.86);
      set((d) => ({ ...d, avatar }));
    } catch {
      fail(true);
    } finally {
      busy(false);
    }
  }
  const name = draft.displayName?.trim();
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
    <>
      <Card
        title={tr("Avatar", "头像")}
        hint={tr(
          "JPG, PNG or WebP up to 2 MB. Stored in this browser.",
          "支持 JPG、PNG 或 WebP，最大 2 MB。仅保存在此浏览器。",
        )}
        changed={!uploading && draft.avatar !== value.avatar}
        submit={() => save({ ...value, avatar: draft.avatar })}
      >
        <p>{tr("Click the avatar to choose a photo.", "点击右侧头像，从本机选择图片。")}</p>
        <label className="avatar-picker">
          <Avatar prefs={{ ...value, avatar: draft.avatar }} />
          <input
            type="file"
            accept="image/png,image/jpeg,image/webp"
            disabled={uploading}
            aria-label={tr("Upload avatar", "上传头像")}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) void upload(file);
              e.target.value = "";
            }}
          />
        </label>
        {draft.avatar && (
          <button type="button" className="subtle" onClick={() => set({ ...draft, avatar: undefined })}>
            {tr("Remove avatar", "移除头像")}
          </button>
        )}
        {invalid && (
          <p role="alert">{tr("Choose a valid image under 2 MB.", "请选择不超过 2 MB 的有效图片。")}</p>
        )}
      </Card>
      <Card
        title={tr("Display Name", "显示名称")}
        hint={tr("Use up to 32 characters.", "最多 32 个字符。")}
        changed={!!name && name !== value.displayName}
        submit={() => {
          set({ ...draft, displayName: name });
          save({ ...value, displayName: name });
        }}
      >
        <p>
          {tr(
            "This name appears in the sidebar and account menu.",
            "这个名称将显示在侧边栏和账户菜单中。",
          )}
        </p>
        <input
          aria-label={tr("Display Name", "显示名称")}
          value={draft.displayName ?? ""}
          placeholder={tr("My account", "我的账户")}
          maxLength={32}
          onChange={(e) => set({ ...draft, displayName: e.target.value })}
        />
      </Card>
      <Card
        title={tr("Preferences", "使用偏好")}
        hint={tr("Market filters apply to Overview only.", "关注市场仅影响首页。")}
        changed={draft.interest !== value.interest || draft.language !== value.language}
        submit={() => save({ ...value, interest: draft.interest, language: draft.language })}
      >
        <div className="preferences">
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
      </Card>
    </>
  );
}

function Connections({ value, save }: Pick<Props, "value" | "save">) {
  const tr = useText();
  const original = value.connections ?? emptyConnections;
  const [links, configure] = useState(original);
  const [expanded, expand] = useState("");
  const [error, warn] = useState("");
  function submit() {
    const invalid =
      links.provider && !modelName(links.model.trim())
        ? "model"
        : links.address && !publicAddress(links.address.trim())
          ? "wallet"
          : "";
    if (invalid) {
      expand(invalid);
      warn(invalid);
      return;
    }
    const connections = connectionSettings({
      ...links,
      address: links.address.trim(),
      model: links.model.trim(),
    });
    configure(connections);
    warn("");
    save({ ...value, connections });
  }
  return (
    <Card
      title={tr("Connections", "连接管理")}
      hint={tr("Configuration drafts only. Trading is disabled.", "仅保存配置草稿，交易已关闭。")}
      changed={JSON.stringify(original) !== JSON.stringify(links)}
      submit={submit}
    >
      <div className="connections">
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
                ? [links.provider, modelName(links.model) ? links.model : ""].filter(Boolean).join(" · ")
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
            ["testnet", Cable, "Hyperliquid", tr("Paper · Testnet", "模拟盘 · Testnet")],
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
                          "Paper trading uses Testnet. Live trading on Mainnet is disabled.",
                          "模拟盘使用 Testnet，Mainnet 实盘交易未启用。",
                        )}
                      </p>
                      {publicAddress(links.address) ? (
                        <label className="venue-choice">
                          <input
                            type="checkbox"
                            checked={links.testnet}
                            onChange={(e) => configure({ ...links, testnet: e.target.checked })}
                          />
                          {tr("Use wallet for read-only testnet preview", "将钱包用于只读测试网预览")}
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
      </div>
    </Card>
  );
}

export function Account({ bell, tab, api, reset, value, save, storageError }: Props) {
  const router = useRouter();
  const [checking, refresh] = useTransition();
  const tr = useText();
  return (
    <section className="settings-page">
      <header>
        <h1>{tr("Settings")}</h1>
        <div className="settings-notices">{bell}</div>
      </header>
      <div className="settings-cards">
        {storageError && (
          <div role="alert">
            {tr("Local storage unavailable. Changes will not persist after refresh.")}
          </div>
        )}
        {tab === "profile" ? (
          <>
            <LocalAccount />
            <Profile value={value} save={save} />
          </>
        ) : tab === "memory" ? (
          <MemoryPage />
        ) : tab === "connections" ? (
          <Connections value={value} save={save} />
        ) : (
          <Card
            title={tr("Workspace", "工作区")}
            hint={tr(
              "Reset clears local demo records and keeps profile settings.",
              "重置会清除本地演示记录，保留个人设置。",
            )}
          >
            <div className="line service-status">
              <span className="entity">
                <Server size={16} />
                {tr("API status")}
              </span>
              <small>
                {api === "ready"
                  ? tr("Connected", "已连接")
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
          </Card>
        )}
      </div>
    </section>
  );
}
