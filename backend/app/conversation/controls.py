"""Find the monitor jobs a control request names, from the checked reading of the
user's words (INT-02 S3b). The model never picks the targets: the server matches
the workspace's jobs and proposes one card per job, each run only by its own
command with the current revision."""

from dataclasses import dataclass

from app.automation import work

LABELS = {"tracking": "Tracking", "signal": "Signals"}
LIMIT = 4  # Cards in one reply, as for every other proposal.
# The state a job must be in for each operation.
NEEDS = {"pause": "active", "run": "active", "resume": "paused"}


@dataclass
class Request:
    operation: str
    label: str
    jobs: list
    valid: bool

    def answer(self, zh, made):
        """The server's reply: the cards to confirm, or what to make clear."""
        count = len(self.jobs)
        if made:
            return (
                f"请逐条确认以下 {count} 条 {self.label} 请求，确认前不会执行。"
                if zh
                else f"Please confirm each of the {count} {self.label} requests."
            )
        return (
            f"匹配到 {count} 条 {self.label}。请明确标的或任务编号，尚未操作。"
            if zh
            else f"Found {count} matching {self.label} items. "
            "Please specify symbols or task IDs. Nothing changed."
        )


def same(ticker, symbol):
    """A ticker with its dex names that market only; a bare one any listing."""
    ticker, symbol = ticker.casefold(), (symbol or "").casefold()
    if ":" in ticker:
        return ticker == symbol
    return ticker.removesuffix("-usd") == symbol.rsplit(":", 1)[-1].removesuffix("-usd")


def resolve(owner, control, limit):
    """The jobs that are exactly what the user named. `control` is the checked
    request: op, category, state, every, count, targets and tickers."""
    category = control.get("category")
    label = LABELS.get(category, "Tracking / Signals")
    targets, tickers = set(control["targets"]), control["tickers"]
    state = control.get("state")
    rows = work.monitor_jobs(owner, state == "ended" or bool(targets))
    jobs = [r for r in rows if not category or r["category"] == category]
    if state == "ended":
        jobs = [r for r in jobs if r["state"] not in ("active", "paused")]
    elif state:
        jobs = [r for r in jobs if r["state"] == state]
    if targets:
        jobs = [r for r in jobs if r["target"] in targets]
    if tickers:
        jobs = [r for r in jobs if any(same(t, r["symbol"]) for t in tickers)]
    # After every filter: each id and each asset the user named is still matched,
    # so none is dropped and none falls back to the count.
    valid = len(rows) <= 200 and targets <= {r["target"] for r in jobs}
    valid &= all(any(same(t, r["symbol"]) for r in jobs) for t in tickers)
    if control.get("count"):
        valid &= control["count"] == len(jobs)
    elif not control.get("every"):
        valid &= len(jobs) == (len(targets) or len(tickers) or 1)
    if need := NEEDS.get(control["op"]):
        valid &= all(r["state"] == need for r in jobs)
    return Request(control["op"], label, jobs, valid and 0 < len(jobs) <= limit)
