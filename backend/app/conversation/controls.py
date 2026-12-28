"""Resolve a monitor request from the user's words before trusting any model IDs."""

import re
from dataclasses import dataclass

from app.automation import work
from app.contracts import notification_only

TRACKING = re.compile(r"trackings?|条件单|带单|跟踪单", re.I)
SIGNALS = re.compile(r"signals?|信号|纯提醒|研究任务", re.I)
MONITOR = re.compile(r"提醒|监控|任务|alerts?|tasks?|monitors?", re.I)
VERBS = {
    "delete": re.compile(r"删|移除|清除|delete|remove|erase", re.I),
    "resume": re.compile(r"恢复|继续运行|resume|restart", re.I),
    "pause": re.compile(r"(?<!已)暂停(?!的)|pause(?!d)", re.I),
    "run": re.compile(r"立即运行|执行一次|手动触发|立即执行|run(?!ning)", re.I),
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
    r"[?？]|不|别|勿|保留|算了|禁止|能否|能删|怎么|如何|如果|是否|为什么|"
    r"吗|么|问问|能不能|可否|假如|改成|改为|还是|或者|也许|"
    r"\b(?:not|no|never|how|if|why|can|could|would|should|or|instead|keep|don['’]t)\b",
    re.I,
)
# After removing the operation, state, category and count, every leftover
# target token must match a row. Unknown names cannot fall back to the count.
WORDS = (
    set(
        "please help me i want to the a an my our all of these those this that and "
        "only both current currently now for id ids with delete remove erase pause "
        "resume restart run active running paused finished ended expired completed "
        "cancelled failed tracking trackings signal signals alert alerts task tasks "
        "monitor monitors items orders".split()
    )
    | NUMBERS.keys()
)
FILLER = re.compile(
    r"请|帮我|麻烦|给我|一下|现在|目前|当前|我|把|将|这|那|只|要|"
    r"全部|所有|都|和|与|以及|个|条|项|的|了|吧|掉|删除|删|移除|清除|"
    r"暂停|已|恢复|继续运行|运行中|运行|活跃|执行一次|手动触发|立即执行|立即|"
    r"跟踪单|带单|条件单|纯提醒|提醒|信号|研究任务|任务|监控|"
    r"结束|完成|取消|过期|失效|失败|编号|标的"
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
    tried: bool = False

    def accept(self, action):
        self.tried = True
        if (
            not self.valid
            or action.kind != self.operation
            or not any(j["target"] == str(action.target) for j in self.jobs)
        ):
            self.valid = False
            return False
        return True

    def finish(self, deps):
        # No control card was tried for an unclear, negated or explain-only request:
        # nothing changed, and the model's own answer stays.
        if not self.tried and not self.valid:
            return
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


def replace_order_with_notice(question):
    """Cancelling a pending buy and asking for a new alert is not a monitor command."""
    parts = re.split(r"改为|改成|换成|instead", question, maxsplit=1, flags=re.I)
    return (
        len(parts) == 2
        and not any(v.search(question) for v in VERBS.values())
        and not TRACKING.search(question)
        and bool(
            re.search(
                r"取消[^，。；]{0,20}(?:买单|卖单|订单)|cancel.*order", parts[0], re.I
            )
        )
        and notification_only(parts[1])
    )


def requested(question):
    if replace_order_with_notice(question):
        return False
    if not (
        TRACKING.search(question)
        or SIGNALS.search(question)
        or MONITOR.search(question)
        or IDS.search(question)
    ):
        return False
    return any(p.search(question) for p in VERBS.values()) or bool(
        re.search(
            r"取消(?!买单|卖单|订单)|停止|cancel(?! (?:the )?order)|stop",
            question,
            re.I,
        )
    )


def resolve(owner, text, limit):
    tracking, signals = TRACKING.search(text), SIGNALS.search(text)
    label = "Tracking" if tracking else "Signals" if signals else "Tracking / Signals"
    operations = [k for k, pattern in VERBS.items() if pattern.search(text)]
    op = operations[0] if len(operations) == 1 else ""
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
    rest = COUNT.sub(" ", IDS.sub(" ", text))
    tokens = re.findall(
        r"[a-z0-9]+(?::[a-z0-9]+)?|[一-鿿]+", FILLER.sub(" ", rest.lower())
    )
    named = set(tokens) - WORDS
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
