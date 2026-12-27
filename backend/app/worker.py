"""Run independently from the API. PostgreSQL leases survive restarts."""

import logging
import time

from . import market_data, orders, signals, strategies, work
from .contracts import Plan
from .replay import replay
from .sandbox import InvalidSignal


def once():
    job = work.claim()
    if not job:
        return False
    experiment = job["kind"] == "experiment"
    try:
        if experiment:
            plan = Plan.model_validate(job["spec"])
            data = market_data.series(plan.symbol, plan.source, plan.missing)
            bars = data.bars
            result = replay(plan, bars)
            result["data"] = dict(source=data.source, dropped=data.skipped)
            result["bars"] = [
                [
                    b.day.isoformat(),
                    str(b.opening),
                    str(b.high),
                    str(b.low),
                    str(b.close),
                ]
                for b in bars
            ]
            work.finish(job, result, plan.name + " · completed", terminal="completed")
        else:
            fn = strategies.evaluate if job["kind"] == "strategy" else signals.evaluate
            result, title, detail = fn(job)
            if job["kind"] == "alert" and title and job["spec"].get("side"):
                title, detail = orders.triggered(job, result, title, detail)
            work.finish(job, result, title, detail)
    except Exception as exc:
        missing = isinstance(exc, market_data.MissingData)
        invalid = isinstance(exc, InvalidSignal)
        reason = (
            (
                f"Historical data: {exc}"[:240]
                if str(exc)
                else "Historical data unavailable"
            )
            if missing
            else "Signal rejected"
            if invalid
            else "Source or calculation unavailable"
        )
        terminal = None
        if experiment and (invalid or job["failures"] >= 2):
            terminal = "missing" if missing else "failed"
        work.finish(
            job,
            job["result"],
            reason if terminal or not job["failures"] else None,
            error=reason,
            terminal=terminal,
        )
    return True


def run():
    next_check = 0
    while True:
        try:
            if time.monotonic() >= next_check:
                next_check = time.monotonic() + 5
                orders.due_reconciliation()
            if not once():
                time.sleep(1)
        except Exception as exc:
            logging.warning("Worker unavailable: %s", type(exc).__name__)
            time.sleep(5)


if __name__ == "__main__":
    run()
