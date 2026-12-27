"""Resolve a monitor request from the user's words before trusting any model IDs."""

import re
from dataclasses import dataclass

from app.automation import work

TRACKING = re.compile(r"trackings?|条件单|带单|跟踪单", re.I)
SIGNALS = re.compile(r"signals?|信号|纯提醒|研究任务", re.I)
MONITOR = re.compile(r"提醒|监控|任务|alerts?|tasks?|monitors?", re.I)
VERBS = {
    "delete": re.compile(r"删|移除|清除|delete|remove|erase", re.I),
    "resume": re.compile(r"恢复|继续运行|resume|restart", re.I),
    "pause": re.compile(r"暂停(?!的)|pause(?!d)", re.I),
    "run": re.compile(r"立即运行|执行一次|run (?:it |them )?now", re.I),
}
IDS = re.compile(r"[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}", re.I)
COUNT = re.compile(
    r"(\d+|[一二两三四五六七八九十])\s*(?:个|条|项|trackings?|signals?)|\b(one|two|both|three|four|five|six|seven|eight|nine|ten)\b",
    re.I,
)
NUMBERS = dict(zip("一二三四五六七八九十", range(1, 11), strict=True)) | {
    "两": 2,
    "both": 2,
}
NUMBERS.update(
    {
        s: i
        for i, s in enumerate(
            "one two three four five six seven eight nine ten".split(), 1
        )
    }
)
BLOCK = re.compile(
    r"不要|不用|别|不想|禁止|能否|怎么|如何|如果|是否|为什么|\b(?:not|never|how|if|why|don't)\b",
    re.I,
)
ENDED = re.compile(
    r"结束|完成|取消的|过期|失效|失败|expired|finished|ended|completed|cancelled|failed",
    re.I,
)


@dataclass
class Request:
    operation: str
    label: str
    jobs: list
    valid: bool

    def accept(self, action):
        if (
            not self.valid
            or action.kind != self.operation
            or not any(j["target"] == str(action.target) for j in self.jobs)
        ):
            self.valid = False
            return False
        return True

    def finish(self, deps):
        # Parallel tools can produce a subset, stale revisions or a mixture of groups.
        zh = bool(re.search(r"[一-鿿]", deps.question))
        count = len(self.jobs)
        expected = {(j["target"], j["revision"]) for j in self.jobs}
        actual = {(str(c["id"]), c["revision"]) for c in deps.actions}
        if not self.valid or expected != actual:
            deps.actions.clear()
            deps.answer = (
                f"匹配到 {count} 条 {self.label}。请明确标的或任务编号，尚未操作。"
                if zh
                else f"Found {count} matching {self.label} items. "
                "Please specify symbols or task IDs. Nothing changed."
            )
        else:
            deps.answer = (
                f"请逐条确认以下 {count} 条 {self.label} 请求，确认前不会执行。"
                if zh
                else f"Please confirm each of the {count} {self.label} requests."
            )


def requested(question):
    if not (
        TRACKING.search(question)
        or SIGNALS.search(question)
        or MONITOR.search(question)
        or IDS.search(question)
    ):
        return False
    return any(p.search(question) for p in VERBS.values()) or bool(
        re.search(r"取消|停止|cancel|stop", question, re.I)
    )


def resolve(owner, text, limit):
    tracking, signals = TRACKING.search(text), SIGNALS.search(text)
    label = "Tracking" if tracking else "Signals" if signals else "Tracking / Signals"
    op = next((k for k, p in VERBS.items() if p.search(text)), "")
    ids = set(IDS.findall(text.lower()))
    ended = bool(ENDED.search(text))
    rows = work.monitor_jobs(owner, ended or bool(ids))
    jobs = [
        r
        for r in rows
        if (not tracking or r["category"] == "tracking")
        and (not signals or r["category"] == "signal")
    ]
    valid = bool(op and len(rows) <= 200 and not BLOCK.search(text))
    if ended:
        jobs = [r for r in jobs if r["state"] not in ("active", "paused")]
    elif re.search(r"已暂停|暂停的|paused", text, re.I):
        jobs = [r for r in jobs if r["state"] == "paused"]
    elif re.search(r"运行中|活跃|active|running", text, re.I):
        jobs = [r for r in jobs if r["state"] == "active"]
    if ids:
        jobs = [r for r in jobs if r["target"] in ids]
        valid &= len(jobs) == len(ids)
    words = set(re.findall(r"[a-z][a-z0-9]*(?::[a-z0-9]+)?", IDS.sub("", text), re.I))
    symbols = {s.lower() for r in rows if (s := r["symbol"])}
    symbols |= {s.split(":")[-1] for s in symbols}
    named = {
        w.lower()
        for w in words
        if w.lower() in symbols
        or (w.isupper() and w not in {"TRACKING", "SIGNAL", "SIGNALS", "ID", "ALL"})
    }
    if named:

        def matches(row):
            s = (row["symbol"] or "").lower()
            return {s, s.split(":")[-1]} & named

        jobs = [r for r in jobs if matches(r)]
        valid &= set().union(*(matches(r) for r in jobs)) == named
    counts = {
        int(n) if n.isdigit() else NUMBERS[n.lower()]
        for m in COUNT.finditer(IDS.sub("", text))
        if (n := m[1] or m[2])
    }
    all_items = re.search(r"全部|所有|都|\ball\b", text, re.I)
    if counts:
        valid &= counts == {len(jobs)}
    elif not all_items:
        valid &= len(jobs) == (len(ids) or len(named) or 1)
    if op in ("pause", "run", "resume"):
        state = "paused" if op == "resume" else "active"
        valid &= all(r["state"] == state for r in jobs)
    return Request(op, label, jobs, valid and 0 < len(jobs) <= limit)
