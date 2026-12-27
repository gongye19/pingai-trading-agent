"""Run independently from the API. PostgreSQL leases survive restarts."""

import logging
import time
from threading import Event, Thread

from app import public_access
from app.automation import signals, strategies, work
from app.contracts import Plan
from app.execution import advanced_queue, orders
from app.experiments import ideas
from app.experiments.replay import replay
from app.experiments.sandbox import InvalidSignal
from app.market import market_data


def once(ideas_only=None):
    job = work.claim(ideas_only)
    if not job:
        return False
    kind = job["kind"]
    experiment = kind == "experiment"
    try:
        public_access.begin_job(job)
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
        elif kind == "idea":
            result, title, detail = ideas.run(job)
            work.finish(job, result, title, detail, terminal="completed")
        elif kind == "alert" and work.expired(job):
            title = job["spec"]["symbol"] + " · tracking expired"
            work.finish(job, job["result"], title, terminal="expired")
        else:
            fn = strategies.evaluate if kind == "strategy" else signals.evaluate
            result, title, detail = fn(job)
            if "expiresAt" in job["result"]:
                # Checks return a fresh result; the tracking deadline must survive them.
                result["expiresAt"] = job["result"]["expiresAt"]
            terminal = None
            if kind == "alert" and title and job["spec"].get("side"):
                current = work.checked_alert(job)
                if work.expired(current):
                    result = current["result"]
                    title, detail = job["spec"]["symbol"] + " · tracking expired", {}
                    terminal = "expired"
                else:
                    title, detail = orders.triggered(job, result, title, detail)
                    terminal = "completed"
            if work.finish(job, result, title, detail, terminal=terminal):
                if kind == "strategy":
                    orders.follow(job)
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
        if kind == "idea":
            reason = f"Idea check unavailable: {type(exc).__name__}"
        terminal = None
        if isinstance(exc, public_access.Limit):
            reason = exc.detail
            if kind == "idea":
                terminal = "failed"
        elif experiment and (invalid or job["failures"] >= 2):
            terminal = "missing" if missing else "failed"
        elif kind == "idea" and job["failures"] >= 1:
            terminal = "failed"
        work.finish(
            job,
            job["result"],
            reason if terminal or not job["failures"] else None,
            error=reason,
            terminal=terminal,
        )
    return True


def poll(stop, ideas_only):
    next_check = 0
    while not stop.is_set():
        try:
            if not ideas_only and time.monotonic() >= next_check:
                next_check = time.monotonic() + 5
                orders.due_reconciliation()
            if not once(ideas_only):
                stop.wait(1)
        except Exception as exc:
            logging.warning("Worker unavailable: %s", type(exc).__name__)
            stop.wait(5)


def run(stop=None):
    public_access.ready()
    # One bounded research slot. Keep reconciliation and alerts on the main loop.
    stop = stop or Event()
    research = Thread(target=poll, args=(stop, True), name="idea-check", daemon=True)
    advanced = Thread(
        target=advanced_queue.poll, args=(stop,), name="advanced-orders", daemon=True
    )
    advanced.start()
    research.start()
    try:
        poll(stop, False)
    finally:
        stop.set()
        research.join(timeout=5)
        advanced.join(timeout=5)


if __name__ == "__main__":
    run()
