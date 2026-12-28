import { isStock, known, type Asset } from "../../lib/local/demo";

export function Mark({ size = 34 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      aria-hidden="true"
      className="mark"
    >
      <rect width="40" height="40" rx="11" fill="#000" />
      <path fill="#fff" fillRule="evenodd" d="M9 31V9H23Q32 9 32 17.5Q32 26 23 26H17V31ZM17 15V20H21Q24 20 24 17.5Q24 15 21 15Z" />
    </svg>
  );
}

// Custom display lettering. Keep the accessible heading independent of the artwork.
export function Wordmark({ width }: { width?: number }) {
  return (
    <svg className="wordmark" width={width} viewBox="0 0 674 126" fill="#000" fillRule="evenodd" aria-hidden="true">
      <path d="M0 3H84Q134 3 134 49Q134 95 84 95H49V123H0ZM49 36V62H69Q85 62 85 49Q85 36 69 36Z" />
      <path d="M139 3H188V123H139Z" />
      <path d="M196 3H245L286 61V3H332V123H284L242 65V123H196Z" />
      <path d="M484 56H411V81H433Q430 93 413 93Q389 93 389 63Q389 33 413 33Q430 33 433 47H483Q477 0 413 0Q338 0 338 63Q338 126 413 126Q484 126 484 62Z" />
      <path d="M474 123L515 3H581L619 123H568L564 106H528L523 123ZM535 76H557L546 35Z" />
      <path d="M625 3H674V123H625Z" />
    </svg>
  );
}

const companyMarks = {
  NVDA: (
    <g fill="#76b900">
      <path d="M16 6h16v24H16z" />
      <path d="M16 10C9 11 5 15 3 18c3 5 8 8 13 8v-3q-6-1-10-5 4-5 10-5zm0 5q-4 0-7 3 3 3 7 4z" />
      <path
        fill="white"
        d="M16 10q9-1 15 7-6 8-15 9v-3q7-1 11-6-5-5-11-4zm0 5q4-1 9 3-4 4-9 4v-5l3 3 3-2q-3-2-6-2z"
      />
    </g>
  ),
  AAPL: (
    <path
      fill="#171719"
      d="M18 10c0-3 2-5 6-6 0 3-2 6-6 6ZM26 18c0 3 2 5 4 6-2 5-4 8-7 8-2 0-3-2-5-2-2 0-3 2-5 2-3 0-7-7-7-13 0-5 3-9 7-9 2 0 4 2 5 2s3-2 6-2c2 0 5 2 6 4-2 1-4 2-4 4Z"
    />
  ),
  MSFT: (
    <g>
      <path fill="#f35325" d="M7 7h10.3v10.3H7z" />
      <path fill="#81bc06" d="M18.7 7H29v10.3H18.7z" />
      <path fill="#05a6f0" d="M7 18.7h10.3V29H7z" />
      <path fill="#ffba08" d="M18.7 18.7H29V29H18.7z" />
    </g>
  ),
  TSLA: (
    <path
      fill="#df1728"
      d="M4 8q14-5 28 0l-.6 2q-13.4-4-26.8 0zM5 11q6-2 11-1l2 3 2-3q6-1 11 1l-3 4q-3-3-7-2l-3 19-3-19q-4-1-7 2Z"
    />
  ),
  AMZN: (
    <g>
      <text x="18" y="23" fontSize="26" fontWeight="750" textAnchor="middle" fill="#202b39">
        a
      </text>
      <path
        d="M7 25q11 7 22-1m-4 0h4l-1 4"
        fill="none"
        stroke="#f89510"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
    </g>
  ),
  GOOGL: (
    <g fill="none" strokeWidth="5">
      <path d="M10 13A10 10 0 0 1 25 11" stroke="#e94235" />
      <path d="M10 13q-3 5 0 10" stroke="#fbbb04" />
      <path d="M10 23a10 10 0 0 0 15 2" stroke="#34a853" />
      <path d="M25 25q3-3 3-7H18" stroke="#4385f5" />
    </g>
  ),
  META: (
    <path
      d="M18 18c-4-7-9-12-12 0s6 11 12 0 10-9 12 0-4 12-12 0"
      fill="none"
      stroke="#1271eb"
      strokeWidth="3.3"
    />
  ),
};
export function Coin({ asset, size = 34 }: { asset: Asset; size?: number }) {
  if (!known(asset))
    return (
      <svg width={size} height={size} viewBox="0 0 36 36" aria-hidden="true">
        <circle cx="18" cy="18" r="17.5" stroke="#e7e7e5" fill="#f4f4f2" />
        <text x="18" y="23" fontSize="14" fontWeight="600" textAnchor="middle" fill="#55554f">
          {asset.replace(/^.*:/, "").replace(/^\W+/, "").slice(0, 1).toUpperCase()}
        </text>
      </svg>
    );
  if (isStock(asset))
    return (
      <svg width={size} height={size} viewBox="0 0 36 36" aria-hidden="true">
        <circle cx="18" cy="18" r="17.5" stroke="#e7e7e5" fill="white" />
        <g transform="translate(3.6 3.6) scale(.8)">{companyMarks[asset as keyof typeof companyMarks]}</g>
      </svg>
    );
  return (
    <svg width={size} height={size} viewBox="0 0 36 36" aria-hidden="true">
      <circle
        cx="18"
        cy="18"
        r="18"
        fill={
          ({ ETH: "#667ded", BTC: "#ff9616", SOL: "#161719", HYPE: "#143c39", AVAX: "#e54848" } as Record<string, string>)[
            asset
          ]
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
          <stop stopColor="#f8faff" />
          <stop offset="1" stopColor="#dbe6fa" />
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
      <circle cx="268" cy="43" r="21" fill="#7597d7" />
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
            fill={["#d7e1f3", "#bbcce5", "#9db5db", "#7695c2", "#496994"][k]}
          />
        );
      })}
      <path
        d="M0 0H360V119H0Z"
        filter="url(#grain)"
        opacity=".21"
        style={{ mixBlendMode: "multiply" }}
      />
      <g stroke="#2f4567" strokeWidth=".95" fill="none" strokeLinecap="round">
        <path d="M194 33q3-1 5 2 1-3 5-4M211 24q2-.4 3.6 1.6 1.5-2.5 4-2.5M220 36q2-1 3.5 1 1-2 3-2" />
      </g>
      <path fill="url(#veil)" d="M-1 0H361V121H-1Z" />
    </svg>
  );
}
