import type { ReactNode } from "react";
import { ArrowLeftRight, Crosshair, FlaskConical, Layers, Lightbulb, Radio } from "lucide-react";
import { useText } from "../shared/language";

const icons = {
  signal: Radio,
  tracking: Crosshair,
  idea: Lightbulb,
  strategy: Layers,
  backtest: FlaskConical,
  trade: ArrowLeftRight,
};

export function RecordCard({
  kind,
  title,
  state,
  status,
  children,
  open,
}: {
  kind: keyof typeof icons;
  title: string;
  state: string;
  status: string;
  children?: ReactNode;
  open: () => void;
}) {
  const tr = useText(),
    Icon = icons[kind];
  const label = {
    signal: tr("Signal", "信号"),
    tracking: tr("Tracking", "带单跟踪"),
    idea: tr("Idea", "想法"),
    strategy: tr("Strategy", "策略"),
    backtest: tr("Backtest", "回测"),
    trade: tr("Testnet order", "Testnet 订单"),
  }[kind];
  return (
    <button
      className="chat-record"
      data-kind={kind}
      data-state={state}
      type="button"
      onClick={open}
    >
      <span className="record-type">
        <Icon size={15} aria-hidden="true" />
        {label}
      </span>
      <span className="record-status">{status}</span>
      <strong>{title}</strong>
      {children && <span className="record-detail">{children}</span>}
    </button>
  );
}
