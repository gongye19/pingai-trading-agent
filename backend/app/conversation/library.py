"""Read-only cross-conversation experiment evidence for an explicit review."""

import re
from uuid import UUID

from app.automation.experiment_library import completed
from app.conversation.progress import bounded, ticker

REVIEW = re.compile(
    r"分析|复盘|回顾|汇总|总结|比较|对比|梳理|盘点|查看|列出|有哪些|看看|挖掘|"
    r"\b(?:analy[sz]e|review|recap|compare|summari[sz]e|revisit|list|show|"
    r"look (?:at|back)|what (?:did|have|can) we learn)\b",
    re.I,
)
HISTORY = re.compile(
    r"(?:这些|当前|目前)的?(?:策略)?(?:实验|回测)|"
    r"\b(?:these|current) (?:strategy )?(?:experiments|backtests)\b|"
    r"(?:已有|现有|以往|过往|以前|之前|过去|做过|历史|已完成|最近完成|工作区|跨会话|所有)"
    r"(?:里|中|内)?(?:做过|做|跑过|跑|保存|完成)?的?(?:所有|全部)?(?:策略)?"
    r"(?:实验|想法|回测)|(?:实验|想法|回测)(?:记录|历史|列表)|"
    r"(?:复盘|回顾|总结)(?:我的)?(?:实验|回测)(?:结果)?|"
    r"\b(?:existing|prior|previous|past|completed|historical|workspace|all)\s+"
    r"(?:(?:strategy|ideas?|and|my|our|saved|the)\s+)*(?:experiments?|ideas?|"
    r"backtests?)\b|\b(?:my|our) (?:experiments|backtests|idea checks)\b|"
    r"\b(?:experiments?|backtests?|ideas?) (?:i|we)(?:'ve| have)? "
    r"(?:run|ran|tested|completed)\b",
    re.I,
)
WRITE_ZH = r"(?:发布|上线|启动监控|监控|启动|下单|交易(?!策略|想法)|重跑|重新回测)"
WRITE_EN = (
    r"(?:publish|deploy|monitor|launch|trade|rerun|"
    r"plac(?:e|ing) (?:any |an? )?orders?)"
)
# Remove only explicit prohibitions on actions. Keep refusals of the review
# itself, and any independent request to act, out of cross-session mode.
NO_WRITE = re.compile(
    rf"(?:不要|无需|不许|禁止|别|勿|不)(?:再|自动)?{WRITE_ZH}"
    rf"(?:[、或和]{WRITE_ZH})*|"
    rf"\b(?:do not|don['’]t|never|without) {WRITE_EN}(?: or {WRITE_EN})*\b",
    re.I,
)
DECLINE = re.compile(
    r"(?:本次?|当前|这个|这次|本轮|这条)(?:的)?(?:会话|对话|聊天)|"
    r"不(?:要|用|必|许|需|想|能)?|无需|禁止|别|勿|拒绝|仅解释|只解释|"
    r"\b(?:this|current|same) (?:session|conversation|chat|thread)\b|"
    r"\b(?:do not|don['’]t|never|without|avoid|skip|ignore|no|not|only explain)\b",
    re.I,
)
OTHER_REQUEST = re.compile(rf"{WRITE_ZH}|\b{WRITE_EN}\b", re.I)


def declined(question: str) -> bool:
    """Treat explicit limits as authoritative even when a tool guesses a record ID."""
    return bool(
        re.search(
            r"实验|回测|想法|跨会话|experiment|backtest|idea|session|conversation|chat",
            question,
            re.I,
        )
        and DECLINE.search(NO_WRITE.sub(" ", question))
    )


def requested(question: str) -> bool:
    return bool(
        REVIEW.search(question)
        and HISTORY.search(question)
        and not declined(question)
        and not OTHER_REQUEST.search(NO_WRITE.sub(" ", question))
    )


# Labels come from a research model. Never pass arbitrary text through to another
# conversation, even if it looks like a short title, a conclusion or a number.
METRIC = re.compile(
    r"上涨占比|上涨概率|胜率|样本数|样本量|相关系数|最大回撤|"
    r"(?:平均|累计|超额|年化|中位)?收益率?|"
    r"win rate|sample size|correlation|max drawdown|"
    r"(?:(?:mean|total|excess|median|average|annualized) )?returns?",
    re.I | re.ASCII,
)
VALUE = re.compile(r"[+\-−]?\$?[0-9]{1,12}(?:\.[0-9]{1,8})?%?")
PERIOD = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?: to | 至 |至| – )[0-9]{4}-[0-9]{2}-[0-9]{2}"
)


def idea(row: dict) -> dict:
    names = row["symbols"]
    symbols = [s for s in names[:6] if ticker(s)] if isinstance(names, list) else []
    out = {"symbols": symbols}
    if row["verdict"] in ("supported", "refuted", "mixed", "inconclusive"):
        out["verdict"] = row["verdict"]
    if isinstance(row["period"], str) and PERIOD.fullmatch(row["period"]):
        out["period"] = row["period"]
    figures = []
    if isinstance(row["figures"], list):
        for entry in row["figures"][:6]:
            if not isinstance(entry, dict):
                continue
            label, value = entry.get("label"), entry.get("value")
            if (
                isinstance(label, str)
                and (label in symbols or METRIC.fullmatch(label))
                and isinstance(value, str)
                and VALUE.fullmatch(value)
            ):
                figures.append({"label": label, "value": value})
    return out | {"figures": figures}


def numeric(value) -> bool:
    return type(value) in (int, float) and -1e15 < value < 1e15


def backtest(row: dict) -> dict:
    out = {}
    if ticker(row["symbol"]):
        out["symbol"] = row["symbol"]
    if row["side"] in ("long", "short"):
        out["side"] = row["side"]
    if bounded(row["hold"], 365, 1):
        out["hold"] = row["hold"]
    if row["mode"] in ("dsl", "python"):
        out["mode"] = row["mode"]
    if row["mode"] == "dsl":
        if row["direction"] in ("drops", "rises"):
            out["direction"] = row["direction"]
        if row["basis"] in (
            "Previous close",
            "5 sessions ago",
            "20-session high",
            "Session open",
        ):
            out["basis"] = row["basis"]
        if numeric(row["pct"]) and 0 < row["pct"] < 100:
            out["pct"] = row["pct"]
        if isinstance(row["crossing"], bool):
            out["crossing"] = row["crossing"]
    summary = {}
    for key in ("buys", "exits"):
        if bounded(row[key], 100000) is not None:
            summary[key] = row[key]
    net, capital = row["net"], row["capital"]
    if numeric(net):
        summary["netUSD"] = f"{net:.2f}"
        if numeric(capital) and 1 <= capital <= 10000000:
            summary["returnPct"] = f"{net * 100 / capital:.2f}%"
    if numeric(row["drawdown"]):
        summary["maxDrawdownPct"] = f"{row['drawdown']:.2f}%"
    return out | {"summary": summary}


def snapshot(owner: UUID) -> dict:
    items = []
    for row in completed(owner):
        is_idea = row["kind"] == "idea"
        item = {
            "kind": "idea" if is_idea else "backtest",
            "id": str(row["id"]),
            "state": "completed",
            "days": bounded(row["days"], 1095, 1),
            "completedAt": row["updated"].isoformat(),
        }
        items.append(item | (idea(row) if is_idea else backtest(row)))
    return {"source": "workspace_experiments", "items": items}
