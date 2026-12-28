"""Research beyond prices: news, web search through treg, macro and crypto gauges.

treg is paid per call. Each call caps its price, the daily free quota is tried first and
the agent caps calls per reply. The token is read at call time from TREG_TOKEN or the
treg CLI's own config, so a refreshed login works without a restart and nothing secret
lives in this repository.
"""

import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app import public_access
from app.automation import signals
from app.errors import Unavailable

MAX_COST = "0.02"
TEXT = ("title", "name", "url", "link", "snippet", "description", "text", "date")
# Who said it and when matters for posts and news.
TEXT += ("author", "publisher", "created", "likes", "reposts")
METRICS = (
    "marketCapitalization",
    "peTTM",
    "psTTM",
    "pbQuarterly",
    "epsTTM",
    "revenueGrowthTTMYoy",
    "revenueGrowthQuarterlyYoy",
    "epsGrowthTTMYoy",
    "grossMarginTTM",
    "operatingMarginTTM",
    "netProfitMarginTTM",
    "roeTTM",
    "currentEv/freeCashFlowTTM",
    "totalDebt/totalEquityQuarterly",
    "currentDividendYieldTTM",
    "beta",
    "52WeekHigh",
    "52WeekHighDate",
    "52WeekLow",
    "52WeekLowDate",
    "52WeekPriceReturnDaily",
)


def treg_credentials():
    hosted = public_access.enabled()
    if hosted and not public_access.hosted_source("TREG"):
        return None
    if token := os.getenv("TREG_TOKEN"):
        return "https://treg.to", token, os.getenv("TREG_ORG")
    if hosted:
        return None
    path = Path(os.getenv("TREG_CONFIG") or "~/.treg/config.json").expanduser()
    try:
        config = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return (
        config.get("base_url") or "https://treg.to",
        config.get("token"),
        config.get("active_org"),
    )


def trim(data, limit=8):
    """The first list of records in a provider answer, cut to readable fields."""
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        rows = next(
            (v for v in data.values() if isinstance(v, list) and v),
            None,
        )
        if rows is None:
            nested = [v for v in data.values() if isinstance(v, dict)]
            return trim(nested[0], limit) if nested else data
    else:
        return data
    out = []
    for row in rows[:limit]:
        if isinstance(row, dict):
            keep = {k: row[k] for k in row if k.lower() in TEXT or "date" in k.lower()}
            out.append({k: str(v)[:400] for k, v in (keep or row).items()})
        else:
            out.append(row)
    return out


def recent_weeks(data, weeks=12):
    """Google Trends: yearly averages and the latest weeks, not just the oldest ones."""
    series = data.get("series") if isinstance(data, dict) else None
    if not series:
        return trim(data)
    out = []
    for row in series:
        points = row.get("data") or []
        out.append(
            {
                "keywords": row.get("keywords"),
                "scale": "relative interest, 100 = peak in the span",
                "span": points
                and f"{points[0].get('date_from')} to {points[-1].get('date_to')}",
                "averages": row.get("averages"),
                "weeks": [
                    {"from": p.get("date_from"), "values": p.get("values")}
                    for p in points[-weeks:]
                ],
            }
        )
    return out


def key_metrics(data):
    """Finnhub sends about 130 metrics and long series; keep the common ones."""
    metric = data.get("metric") if isinstance(data, dict) else None
    if not isinstance(metric, dict):
        return trim(data)
    kept = {k: metric[k] for k in METRICS if k in metric}
    return kept | {
        "symbol": data.get("symbol"),
        "units": "marketCapitalization in USD millions; margins and growth in %",
    }


def cost_of(response, free):
    micro = response.headers.get("x-treg-cost-micro")
    if micro and micro.isdigit():
        return f"${int(micro) / 1e6:.4f}" if int(micro) else "free"
    return "free quota" if free else f"≤ ${MAX_COST}"


def treg(endpoint, params, label, shape=trim, method="POST"):
    credentials = treg_credentials()
    if not credentials or not credentials[1]:
        raise Unavailable("treg is not configured. Set TREG_TOKEN or run treg login.")
    base, token, org = credentials
    headers = {"X-Treg-Token": token, "X-Treg-Route-Max-Cost": MAX_COST}
    if org:
        headers["X-Treg-Org"] = org
    body = {"json": params} if method == "POST" else {"params": params}
    for target in (endpoint + ":free", endpoint):
        response = httpx.request(
            method, f"{base}/call/{target}", headers=headers, timeout=35, **body
        )
        code = response.status_code
        free = target.endswith(":free")
        if code == 401:
            raise Unavailable("treg token invalid or expired. Run treg login.")
        no_quota = code not in (400, 422) or (
            response.headers.get("x-treg-error-code") == "sponsored_not_offered"
        )
        if code >= 400 and free and no_quota:
            continue  # No free quota left or none offered; pay within MAX_COST.
        if code >= 400:
            raise Unavailable(f"treg {label} failed with HTTP {code}")
        data = response.json()
        if isinstance(data, dict) and "output" in data:
            data = data["output"]
        return {
            "source": f"treg · {label} · {cost_of(response, free)}",
            "results": shape(data),
        }
    raise Unavailable(f"treg {label} unavailable")


def web_search(query):
    return treg("treg.web.search", {"q": query}, "web search")


def news_search(query):
    return treg("treg.web.search.news", {"q": query}, "news search")


def x_posts(query):
    return treg("treg.x.search.posts", {"q": query}, "X posts")


def search_trends(keywords):
    return treg(
        "treg.google.keywords.trends",
        {"keywords": keywords[:5]},
        "Google Trends",
        recent_weeks,
    )


def fundamentals(ticker):
    return treg(
        "finnhub.metrics.basic",
        {"symbol": ticker, "metric": "all"},
        "fundamentals",
        key_metrics,
        "GET",
    )


def headlines(query, source):
    items = signals.headlines(query, source)
    return {"source": source, "results": items[:10]}


def get(url, **params):
    response = httpx.get(url, params=params, timeout=15, follow_redirects=False)
    response.raise_for_status()
    return response


def crypto_sentiment(days=30):
    data = get("https://api.alternative.me/fng/", limit=max(1, min(days, 90))).json()
    return {
        "source": "alternative.me · Crypto Fear & Greed Index",
        "values": [
            {
                "date": datetime.fromtimestamp(int(x["timestamp"]), UTC)
                .date()
                .isoformat(),
                "value": int(x["value"]),
                "label": x["value_classification"],
            }
            for x in data["data"]
        ],
    }


def defi_overview():
    chains = get("https://api.llama.fi/v2/chains").json()
    stable = get("https://stablecoins.llama.fi/stablecoincharts/all").json()

    def supply(row):
        return round(row["totalCirculatingUSD"].get("peggedUSD", 0) / 1e9, 2)

    return {
        "source": "DefiLlama · chain TVL and USD stablecoin supply",
        "topChainsTvlUSD": [
            {"chain": c["name"], "tvl": round(c["tvl"])}
            for c in sorted(chains, key=lambda c: c.get("tvl") or 0, reverse=True)[:10]
        ],
        "usdStablecoinsBn": {
            "latest": supply(stable[-1]),
            "30dAgo": supply(stable[-31]) if len(stable) > 31 else None,
        },
    }


def treasury_yields():
    """The latest US Treasury par yield curve, in percent."""
    month = datetime.now(UTC).strftime("%Y%m")
    text = get(
        "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
        "pages/xml",
        data="daily_treasury_yield_curve",
        field_tdr_date_value_month=month,
    ).text
    ns = {
        "m": "http://schemas.microsoft.com/ado/2007/08/dataservices/metadata",
        "d": "http://schemas.microsoft.com/ado/2007/08/dataservices",
    }
    rows = ET.fromstring(text).findall(".//m:properties", ns)
    if not rows:
        raise Unavailable("No Treasury yields published this month yet")

    def curve(node):
        out = {}
        for child in node:
            tag = child.tag.split("}")[1]
            if m := re.fullmatch(r"BC_(\d+(?:_5)?)(MONTH|YEAR)", tag):
                out[m[1].replace("_", ".") + ("m" if m[2] == "MONTH" else "y")] = (
                    float(child.text) if child.text else None
                )
        return out

    date = rows[-1].find("d:NEW_DATE", ns).text[:10]
    return {
        "source": "US Treasury · daily par yield curve",
        "date": date,
        "yields": curve(rows[-1]),
        "previous": curve(rows[-2]) if len(rows) > 1 else None,
    }
