import type { Asset } from "../lib/demo";

export function Mark({ size = 34 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      fill="currentColor"
      aria-hidden="true"
      className="mark"
    >
      {Array.from({ length: 10 }, (_, i) => (
        <path
          transform={"rotate(" + i * 36 + " 20 20)"}
          key={i}
          d="M18.6 2.7A2.2 2.2 0 0 1 21 .5l4.2.9L22 14.8l-3.4 1Z"
        />
      ))}
    </svg>
  );
}

export function Coin({ asset, size = 34 }: { asset: Asset; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 36 36" aria-hidden="true">
      <circle
        cx="18"
        cy="18"
        r="18"
        fill={
          { ETH: "#667ded", BTC: "#ff9616", SOL: "#161719", HYPE: "#143c39", AVAX: "#e54848" }[asset]
        }
      />
      {asset === "ETH" ? (
        <g fill="white">
          <path d="M18 4 9.6 18.2l8.4 5.1 8.4-5.1Z" />
          <path d="m9.6 20 8.4 12 8.4-12-8.4 5Z" />
          <path fill="#abbcff" d="m18 4 8.4 14.2-8.4 5.1Zm0 21 8.4-5L18 32Z" />
          <path fill="#3953c6" opacity=".42" d="m9.6 18.2 8.4-3.9 8.4 3.9-8.4 5.1Z" />
        </g>
      ) : asset === "BTC" ? (
        <text
          x="18"
          y="26.3"
          fill="white"
          fontSize="24"
          fontFamily="Arial,sans-serif"
          fontWeight="bold"
          textAnchor="middle"
          transform="rotate(14 18 18)"
        >
          ₿
        </text>
      ) : asset === "SOL" ? (
        <g>
          <path fill="#4deabb" d="M11.8 9.5H28L24.2 14H8Z" />
          <path fill="#6dacf9" d="M8 15.8h16.2l3.8 4.4H11.8Z" />
          <path fill="#af74fc" d="M11.8 22H28l-3.8 4.5H8Z" />
        </g>
      ) : asset === "HYPE" ? (
        <path
          fill="#91f9e3"
          d="M5.8 17.6c0-3.6 1.9-7.5 5-7.5 3.6 0 4.4 6.8 7.6 6.8 3.5 0 4-7.6 7.4-7.6 3.7 0 4.4 6.4 4.4 9.7 0 4.7-1.9 8-4.6 8-3.6 0-4-7-7.2-7-3.5 0-4.4 6.2-7.7 6.2-3 0-4.9-4.6-4.9-8.6"
        />
      ) : (
        <path d="M18 6 7 25h10l6-10Zm6.3 12L20 25h8Z" fill="white" />
      )}
    </svg>
  );
}

// Layered contour drawing for the daily brief. All paths are deterministic.
export function Landscape() {
  const mountains = [
    [69, 72, 75, 71, 67, 62, 64, 61, 54, 51, 53, 45, 40, 43, 39, 35, 30, 34, 29, 27, 24],
    [88, 85, 82, 75, 71, 73, 66, 67, 64, 59, 57, 59, 56, 53, 51, 52, 44, 42, 38, 36, 32],
    [58, 54, 58, 62, 65, 66, 72, 76, 74, 78, 80, 78, 73, 75, 71, 65, 63, 60, 54, 52, 48],
    [72, 70, 75, 77, 82, 84, 86, 91, 89, 90, 84, 79, 82, 78, 80, 77, 72, 67, 59, 58, 54],
    [89, 86, 92, 94, 92, 96, 98, 101, 102, 95, 96, 91, 89, 87, 88, 85, 81, 78, 72, 71, 69],
  ];
  return (
    <svg className="landscape" viewBox="0 0 360 119" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient id="sky" x2=".7" y2="1">
          <stop stopColor="#fffcf6" />
          <stop offset="1" stopColor="#ffdfbb" />
        </linearGradient>
        <linearGradient id="veil" x2="0" y2="1">
          <stop stopColor="#fff" stopOpacity="0" offset=".5" />
          <stop stopColor="#fff" offset=".97" />
        </linearGradient>
        <filter id="grain">
          <feTurbulence type="fractalNoise" baseFrequency=".68" numOctaves="3" stitchTiles="stitch" />
        </filter>
      </defs>
      <path fill="url(#sky)" d="M0 0H360V119H0Z" />
      <circle cx="268" cy="43" r="21" fill="#ff7844" />
      {mountains.map((heights, k) => {
        const path = Array.from({ length: 361 }, (_, i) => {
          const t = i / 18,
            j = Math.min(19, Math.floor(t));
          const height = heights[j] + (heights[j + 1] - heights[j]) * (t - j);
          const grain =
            Math.sin(i * 77 + k * 717) * 0.55 +
            Math.cos(i * 0.65 + k) * 0.6 +
            Math.sin(i * 0.29 + k) * 1.3 +
            Math.sin(i * 2.5) * 0.42;
          return (i ? "L" : "M") + i + " " + (height + grain).toFixed(1);
        }).join("");
        return (
          <path
            key={k}
            d={path + "L360 120H0Z"}
            fill={["#ffcca6", "#f9b687", "#fba779", "#ed8757", "#d66136"][k]}
          />
        );
      })}
      <path
        d="M0 0H360V119H0Z"
        filter="url(#grain)"
        opacity=".21"
        style={{ mixBlendMode: "multiply" }}
      />
      <g stroke="#865337" strokeWidth=".95" fill="none" strokeLinecap="round">
        <path d="M194 33q3-1 5 2 1-3 5-4M211 24q2-.4 3.6 1.6 1.5-2.5 4-2.5M220 36q2-1 3.5 1 1-2 3-2" />
      </g>
      <path fill="url(#veil)" d="M-1 0H361V121H-1Z" />
    </svg>
  );
}
