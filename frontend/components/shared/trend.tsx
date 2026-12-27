import { money } from "../../lib/local/demo";

export function Trend({ points = [], net }: { points?: number[]; net: number }) {
  if (points.length < 2) return null;
  const floor = Math.min(...points);
  const span = Math.max(...points) - floor;
  return (
    <svg
      viewBox="0 0 116 40"
      aria-hidden="true"
      className={net < 0 ? "sparkline neg" : "sparkline pos"}
    >
      <polyline
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
        points={points
          .map(
            (y, i) =>
              ((i * 114) / (points.length - 1) + 1).toFixed(2) +
              "," +
              (span ? 37 - (34 * (y - floor)) / span : 20).toFixed(2),
          )
          .join(" ")}
      />
    </svg>
  );
}

export function TicketValue({
  label,
  net,
  points,
}: {
  label: string;
  net?: number;
  points?: number[];
}) {
  return (
    <span className="ticket-value">
      <span>
        {label}
        {net == null || !Number.isFinite(net) ? (
          <strong>—</strong>
        ) : (
          <strong className={net < 0 ? "neg" : "pos"}>{money(net, true)}</strong>
        )}
      </span>
      {net != null && <Trend points={points} net={net} />}
    </span>
  );
}
