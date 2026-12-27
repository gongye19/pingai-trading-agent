import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pydantic_ai.messages import (
    ModelResponse,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import FunctionModel

from app import (
    agent,
    database,
    ideas,
    reads,
    signals,
    sources,
    strategies,
    tools,
    worker,
)
from app.contracts import ACTIONS, Action, Plan
from app.errors import Invalid, Unavailable, VenueUnsupported
from app.main import app
from app.market_data import Bar, MissingData, Series
from app.replay import decision, replay
from app.sandbox import InvalidSignal


def plan(**kw):
    fields = dict(
        name="GOOGL test",
        symbol="GOOGL",
        mode="dsl",
        condition="Down 3%",
        basis="Previous close",
        pct=3,
        direction="drops",
        days=45,
        hold=2,
        amount=100,
        capital=1000,
    )
    return Plan(**(fields | kw))


def python_plan(code="return len(closes)>1 and closes[-1]*100<=closes[-2]*97"):
    return plan(
        mode="python",
        code="def signal(closes):\n    " + code,
        checks=[
            dict(closes=[100, 97], expected=True),
            dict(closes=[100, 98], expected=False),
        ],
    )


def feed(data, daily=True):
    """A market_data.series stand-in returning fixed bars."""
    return lambda symbol, source="yahoo", missing="fail": Series(
        symbol, "fixture", "UTC", daily, data() if callable(data) else data, []
    )


def bars():
    def bar(i):
        price = Decimal({120: 97, 121: 95, 123: 105, 159: 95}.get(i, 100))
        return Bar(date(2025, 1, 1) + timedelta(days=i), price, price, price, price)

    return [bar(i) for i in range(160)]


def test_parity_and_execution_clock():
    data = bars()
    r = replay(plan(), data)
    assert r == replay(python_plan(), data)
    run = r["result"]
    assert run["fills"][0] == {"day": 7, "price": 95, "amount": 100}
    assert run["sales"][0]["day"] == 9
    assert run["sales"][0]["price"] == 105
    assert run["pending"]
    assert len(r["recent"]["candles"]) == 30
    assert not decision(
        plan(), data, 119, lambda closes: len(closes) != 100 or closes[-1] != 100
    )
    assert decision(plan(), data, 120, lambda closes: closes[-1] == 97)


def test_no_synthetic_results_on_missing_data():
    with pytest.raises(MissingData):
        replay(plan(), bars()[:42])


@pytest.mark.parametrize(
    "body",
    [
        "import os",
        "return open('file')",
        "return closes.pop()",
        "return 1",
        "return False",
        "while True: pass",
    ],
)
def test_reject_unsafe_or_wrong_code(body):
    with pytest.raises(InvalidSignal):
        agent.verify(python_plan(body))


def test_dont_turn_days_into_percent():
    with pytest.raises(InvalidSignal):
        agent.verify(plan(condition="高于过去3日均价"))
    with pytest.raises(ValidationError):
        plan(amount=1001)
    with pytest.raises(ValidationError):
        plan(mode="python", code="def signal(closes): return True")


prefix = "/api/v1"
headers = {"x-pingai": "workspace"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(database, "url", lambda: None)
    monkeypatch.setattr(agent, "config", lambda: ("glm-test", "dummy", ""))
    with TestClient(app, headers=headers) as c:
        yield c


def test_local_access_and_no_model_without_accounts(client, monkeypatch):
    assert client.get(prefix + "/model").json() == {"model": None}
    assert (
        client.get(
            prefix + "/model", headers={"origin": "https://example.org"}
        ).status_code
        == 403
    )
    assert client.get(prefix + "/model", headers={"x-pingai": ""}).status_code == 403
    chat = prefix + "/chat"
    assert client.post(chat, json={"question": " "}).status_code == 422
    # Plans and tools need an account, so the browser keeps its local demo.
    assert client.post(chat, json={"question": "ask"}).status_code == 503
    monkeypatch.setattr(database, "url", lambda: "configured")
    assert client.get(prefix + "/model").json() == {"model": "glm-test"}
    monkeypatch.setattr(agent, "config", lambda: ("glm-test", "", ""))
    assert client.get(prefix + "/model").json() == {"model": None}
    assert client.post(chat, json={"question": "ask"}).status_code == 503


@pytest.mark.parametrize(
    "history, state, message",
    [
        (lambda: [], "missing", "Historical data unavailable"),
        (bars, "failed", "Signal rejected"),
    ],
)
def test_worker_never_stores_synthetic_results(monkeypatch, history, state, message):
    job = dict(
        id="job",
        kind="experiment",
        spec=python_plan("return True").model_dump(),
        result={},
        failures=2,
    )
    finished = []
    monkeypatch.setattr(worker.work, "claim", lambda ideas_only: job)
    monkeypatch.setattr(
        worker.work, "finish", lambda *args, **kw: finished.append((args, kw))
    )
    monkeypatch.setattr(worker.market_data, "series", feed(history))
    assert worker.once()
    ((args, kw),) = finished
    assert args[1] == {} and kw == dict(error=message, terminal=state)


class Seen(list):
    """Messages per model request, plus the tool names offered at each request."""

    def __init__(self):
        super().__init__()
        self.offered = []


def scripted(*replies):
    """A stand-in model: tool calls first, then the text answer. No provider calls.

    A list step sends several tool calls in one response, as parallel calls do."""
    seen = Seen()

    def respond(messages, info):
        seen.append(messages)
        seen.offered.append({t.name for t in info.function_tools})
        step = replies[min(len(seen), len(replies)) - 1]
        if isinstance(step, list):
            return ModelResponse(parts=step)
        if isinstance(step, ToolCallPart):
            return ModelResponse(parts=[step])
        return ModelResponse(parts=[TextPart(step)])

    return FunctionModel(respond), seen


def call(tool, **args):
    return ToolCallPart(tool, json.loads(json.dumps(args, default=str)))


def returns(seen):
    """What the tools gave back to the model in the last request."""
    return [
        p.content
        for m in seen[-1]
        for p in getattr(m, "parts", [])
        if isinstance(p, ToolReturnPart)
    ]


def use(monkeypatch, *replies):
    model, seen = scripted(*replies)
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(model))
    return seen


def ask(question, history=(), **kw):
    return asyncio.run(agent.ask(question, list(history), **kw))


def test_strategy_backtest_is_checked_created_once_and_started(monkeypatch):
    added, started = [], []
    monkeypatch.setattr(
        agent.work, "add", lambda *a: added.append(a) or {"id": "exp-1"}
    )
    monkeypatch.setattr(agent.work, "change", lambda *a: started.append(a))
    broken = python_plan("return closes.pop()").model_dump()
    seen = use(
        monkeypatch,
        call("propose_strategy", plan=broken),
        call("propose_strategy", plan=python_plan().model_dump()),
        call("propose_strategy", plan=plan().model_dump()),
        "Backtest card ready. I compared with the previous close by default.",
    )
    done = ask("Google每次下跌3%就买，回测一下", owner="u", session="s")
    # Invalid code goes back to the model to fix; only one card per reply.
    assert done.plan == python_plan() and done.plan_id == "exp-1"
    assert len(added) == 1 and added[0][1:] == (
        "experiment",
        done.plan.model_dump(),
        "s",
    )
    assert returns(seen)[-1]["error"] == "policy_blocked"
    assert done.answer.startswith("Backtest card ready")
    # A clarified strategy runs straight away; there is no second confirmation.
    assert started == [("u", "exp-1", "start")]


def test_flawed_rows_reach_the_model_which_chooses_to_skip(monkeypatch):
    def series(symbol, source="yahoo", missing="fail"):
        if missing == "fail":
            raise MissingData("Yahoo Finance ETH has empty rows on 2026-12-26.")
        return feed(bars)(symbol)

    monkeypatch.setattr(agent.market_data, "series", series)
    monkeypatch.setattr(agent.work, "add", lambda *a: {"id": "exp-2"})
    monkeypatch.setattr(agent.work, "change", lambda *a: None)
    eth = plan(symbol="ETH", name="ETH dip")
    seen = use(
        monkeypatch,
        call("propose_strategy", plan=eth.model_dump()),
        call("propose_strategy", plan=eth.model_dump() | {"missing": "skip"}),
        "Yahoo had an empty row on 2026-12-26, so I skipped it. Card ready.",
    )
    done = ask("Backtest buying ETH after a 3% drop", owner="u")
    first, second = returns(seen)
    assert first["error"] == "data_issue" and "2026-12-26" in first["detail"]
    assert "No card" in first["note"] and second["id"] == "exp-2"
    assert done.plan.missing == "skip" and done.plan_id == "exp-2"


def recent(n=200):
    """Daily bars ending yesterday, for tools that read a look-back window."""
    end = datetime.now(UTC).date() - timedelta(days=1)
    return [
        Bar(end - timedelta(days=n - 1 - i), *(Decimal(100 + i),) * 4) for i in range(n)
    ]


def test_model_reads_public_prices_through_tools(monkeypatch):
    monkeypatch.setattr(signals, "quote", lambda symbol: ("3500", "fixture mid"))
    monkeypatch.setattr(tools.market_data, "series", feed(recent))
    seen = use(
        monkeypatch,
        ToolCallPart("quote", {"symbol": "ETH"}),
        ToolCallPart("price_history", {"symbol": "ETH", "days": 7}),
        call("analyze", code="round(ETH[-1] / ETH[0] - 1, 4)", series=["ETH"]),
        call("analyze", code="1", series=["BTC"]),
        "ETH 3500, up 2% this week.",
    )
    done = ask("ETH 多少钱，这周涨了多少")
    assert done.answer.startswith("ETH 3500")
    assert [r["source"] for r in done.reads] == [
        "fixture mid",
        "fixture · completed daily bars",
        "Monty sandbox",
    ]
    price, closes, change, unknown = returns(seen)
    # Seven calendar days of bars; analyze reads them by name, not retyped numbers.
    assert price["price"] == "3500" and len(closes["closes"]) == 7
    assert (
        closes["dates"][-1]
        == (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
    )
    assert change["result"] == round(299 / 293 - 1, 4)
    assert unknown["error"] == "invalid" and "BTC" in unknown["detail"]


def test_glm_request_keeps_price_tools_callable(monkeypatch):
    # With response_format=json_object GLM answered "..." instead of calling tools.
    sent = []

    def glm_api(request):
        sent.append(json.loads(request.content))
        message = {"role": "assistant", "content": "ok"}
        return httpx2.Response(
            200,
            json={
                "id": "fixture",
                "object": "chat.completion",
                "created": 0,
                "model": "glm-test",
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            },
        )

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(glm_api))
    model = agent.glm("glm-test", "key", "https://glm.invalid/v4", client)
    built = agent.build(model, agent.settings("glm-test"))
    monkeypatch.setattr(agent, "assistant", lambda: built)
    assert ask("ETH?").answer == "ok"
    (body,) = sent
    assert "response_format" not in body and body["tool_choice"] == "auto"
    assert {t["function"]["name"] for t in body["tools"]} == {
        "quote",
        "price_history",
        "search_symbols",
        "find_market",
        "market_snapshot",
        "candles",
        "funding_history",
        "order_book",
        "testnet_account",
        "testnet_history",
        "order_status",
        "workspace_records",
        "experiment_ledger",
        "analyze",
        "news",
        "crypto_sentiment",
        "defi_overview",
        "treasury_yields",
        "web_search",
        "news_search",
        "x_posts",
        "search_trends",
        "fundamentals",
        "prepare_action",
        "propose_strategy",
        "validate_idea",
        "suggest_memory",
    }
    # GLM-5.4 thinks while it still reads; once reads are spent the answer skips it.
    built = agent.build(model, agent.settings("glm-5.4"))
    monkeypatch.setattr(agent, "assistant", lambda: built)
    ask("ETH?")
    assert sent[-1]["thinking"] == {"type": "enabled"} and "quote" in str(sent[-1])
    monkeypatch.setattr(reads, "SOFT_SECONDS", -1)
    ask("ETH?")
    assert sent[-1]["thinking"] == {"type": "disabled"}
    assert not {t["function"]["name"] for t in sent[-1]["tools"]} & set(
        reads.TOOLS.tools
    )


def test_unavailable_price_is_reported_to_the_model(monkeypatch):
    def offline(symbol):
        raise MissingData()

    def unlisted(query):
        raise VenueUnsupported("Hyperliquid Testnet lists no live market for Anthropic")

    monkeypatch.setattr(signals, "quote", offline)
    monkeypatch.setattr(reads.markets, "find", unlisted)
    seen = use(
        monkeypatch,
        ToolCallPart("quote", {"symbol": "BTC"}),
        ToolCallPart("find_market", {"query": "Anthropic"}),
        "Price unavailable.",
    )
    done = ask("BTC price?")
    assert done.answer == "Price unavailable." and done.reads == []
    # The model learns why each read failed: flawed data versus a venue limit.
    assert [r["error"] for r in returns(seen)] == ["data_issue", "venue_unsupported"]


class Runs:
    """In-memory paused runs with the same once-only claim as the database."""

    def __init__(self):
        self.rows = {}

    def save(self, owner, session, question, messages, pending, carry):
        key = f"run-{len(self.rows)}"
        self.rows[key] = dict(
            owner=owner,
            session_id=session,
            question=question,
            messages=json.loads(messages),
            pending=pending,
            carry=carry,
            state="waiting",
        )
        return key

    def claim(self, owner, key):
        row = self.rows[key]
        if row["owner"] != owner or row["state"] != "waiting":
            raise agent.approvals.Conflict("Already decided")
        row["state"] = "resumed"
        return row


def trading(monkeypatch):
    runs, sent, declined = Runs(), [], []
    monkeypatch.setattr(agent.approvals, "save", runs.save)
    monkeypatch.setattr(agent.approvals, "claim", runs.claim)

    def dispatch(owner, action, session, background=False):
        if action.kind == "task":
            raise Invalid("X access is not configured")
        kind = "alert" if action.kind == "alert" else "trade"
        return {"id": f"{kind}-1", "kind": kind, "state": "review"}

    monkeypatch.setattr(agent.tools, "dispatch", dispatch)
    monkeypatch.setattr(
        agent.orders,
        "process",
        lambda owner, key, confirm: (
            sent.append(key)
            or {"state": "filled", "result": {"avgPx": "2000"}, "spec": {}}
        ),
    )
    monkeypatch.setattr(agent.orders, "decline", lambda o, k: declined.append(k))
    return runs, sent, declined


def test_trades_pause_for_approval_and_resume_once(monkeypatch):
    runs, sent, declined = trading(monkeypatch)
    order = dict(kind="order", symbol="ETH", side="buy", usd=100)
    seen = use(
        monkeypatch,
        call("prepare_action", action=order),
        "Filled at 2000.",
    )
    done = ask("buy $100 of ETH on Testnet", owner="u", session="s")
    # Nothing is sent until the person decides in the dialog.
    assert done.answer == agent.WAITING and not sent
    assert done.approval == {
        "call": done.approval["call"],
        "id": "trade-1",
        "kind": "trade",
        "run": "run-0",
    }
    resumed = asyncio.run(agent.resume("u", "run-0", True))
    assert sent == ["trade-1"] and resumed.answer == "Filled at 2000."
    assert returns(seen)[-1]["status"] == "filled" and not resumed.approval
    # The paused turn already shows the card, so the resumed reply does not repeat it.
    assert done.actions and resumed.actions == []
    # A second decision on the same run is refused, and another account cannot decide.
    with pytest.raises(agent.approvals.Conflict):
        asyncio.run(agent.resume("u", "run-0", True))
    seen = use(monkeypatch, call("prepare_action", action=order), "Not sent.")
    run = ask("buy again", owner="u").approval["run"]
    with pytest.raises(agent.approvals.Conflict):
        asyncio.run(agent.resume("other", run, True))
    declined_reply = asyncio.run(agent.resume("u", run, False))
    assert declined == ["trade-1"] and sent == ["trade-1"]
    assert returns(seen)[-1] == agent.DECLINED and declined_reply.answer == "Not sent."


def test_plain_cards_need_no_dialog_and_one_approval_per_reply(monkeypatch):
    runs, sent, _ = trading(monkeypatch)
    described = json.dumps(Action.model_json_schema())
    assert all(k in described for k in ACTIONS) and "account" not in ACTIONS
    alert = dict(kind="alert", symbol="BTC", threshold=1, direction="below")
    seen = use(
        monkeypatch,
        call("prepare_action", action=alert),
        call("prepare_action", action=dict(kind="task", query="ETH", source="X")),
        call("prepare_action", action=dict(kind="close", symbol="ETH")),
        "Closed.",
    )
    done = ask("BTC alert, X news, close ETH", owner="u")
    first, refused = returns(seen)
    assert first["status"] == "card_ready_for_user"
    assert refused["error"] == "invalid" and "Nothing was created" in refused["note"]
    assert done.approval["kind"] == "trade" and len(runs.rows) == 1
    armed = dict(alert, side="buy", usd=20, lasts="today")
    assert agent.dangerous(Action(**armed)) and not agent.dangerous(Action(**alert))


def test_one_reply_per_account_and_bounded_queue(monkeypatch):
    monkeypatch.setattr(agent, "QUEUE_SECONDS", 0.05)
    agent.capacity.cache_clear()
    monkeypatch.setattr(agent, "concurrency", lambda: 1)

    async def scenario():
        async with agent.turn("a"):
            with pytest.raises(agent.Busy, match="previous question"):
                async with agent.turn("a"):
                    pass
            with pytest.raises(agent.Busy, match="GLM is busy"):
                async with agent.turn("b"):
                    pass
        async with agent.turn("b"):
            pass

    try:
        asyncio.run(scenario())
    finally:
        agent.capacity.cache_clear()
    assert not agent.waiting


def test_dsl_skips_monty_and_python_never_falls_back(monkeypatch):
    def unavailable(**kwargs):
        raise RuntimeError("Monty unavailable")

    monkeypatch.setattr("app.sandbox.Monty", unavailable)
    assert replay(plan(), bars())["result"]["fills"]
    with pytest.raises(RuntimeError, match="Monty unavailable"):
        replay(python_plan(), bars())


def test_signal_signature_rejects_annotations():
    python = python_plan()
    python.code = python.code.replace("signal(closes):", "signal(closes) -> bool:")
    with pytest.raises(InvalidSignal, match="annotations"):
        agent.verify(python)


def test_failed_forward_run_keeps_the_stored_ledger(monkeypatch):
    spec = plan(symbol="ETH").model_dump()
    stored = dict(
        activeSince="2025-04-29T12:00:00+00:00",
        last="2025-04-28",
        lots=[dict(quantity="1", day="2025-04-28", age=0)],
        changes=[],
    )
    job = dict(spec=spec, result=stored)
    snapshot = repr(stored)
    monkeypatch.setattr(strategies.market_data, "series", feed(bars))

    def offline(symbol):
        raise MissingData()

    monkeypatch.setattr(signals, "quote", offline)
    with pytest.raises(MissingData):
        strategies.evaluate(job)
    # The worker saves job["result"] after a failure. It must not be half-updated.
    assert repr(job["result"]) == snapshot
    monkeypatch.setattr(signals, "quote", lambda symbol: ("100", "fixture"))
    result = strategies.evaluate(job)[0]
    assert result["changes"][0]["side"] == "sell"
    for _ in range(3):
        result = strategies.evaluate(job | dict(result=result))[0]
    # Marks within 15 minutes replace the live point instead of growing the curve.
    assert len(result["points"]) == 2


def test_analysis_runs_in_monty_and_errors_go_back_to_the_model(monkeypatch):
    seen = use(
        monkeypatch,
        call("analyze", code="round(a[-1] / a[0] - 1, 4)", data={"a": [100, 110]}),
        call("analyze", code="import os"),
        call("analyze", code="open('/etc/passwd').read()"),
        "Up 10%.",
    )
    done = ask("How much did it rise?")
    ok, imported, opened = returns(seen)
    assert ok == {"source": "Monty sandbox", "result": 0.1}
    assert imported["error"] == "invalid" and "imports" in imported["detail"]
    assert opened["error"] == "invalid" and done.answer == "Up 10%."


def test_tool_budget_asks_for_an_answer_and_limits_keep_cards(monkeypatch):
    quotes = []
    monkeypatch.setattr(
        signals, "quote", lambda symbol: quotes.append(symbol) or ("1", "fixture")
    )
    monkeypatch.setattr(reads, "TOOL_BUDGET", 2)
    seen = use(
        monkeypatch,
        call("quote", symbol="ETH"),
        # A repeat is served from this reply's reads and does not use the budget.
        [
            call("quote", symbol="ETH"),
            call("quote", symbol="BTC"),
            call("quote", symbol="SOL"),
        ],
        "ETH and BTC are 1; I did not check SOL.",
    )
    done = ask("ETH, BTC and SOL?")
    assert quotes == ["ETH", "BTC"] and returns(seen)[-1] == agent.BUDGET
    # Once the budget is spent, reads are no longer offered, so the model answers.
    assert "quote" in seen.offered[1] and "quote" not in seen.offered[2]
    assert "prepare_action" in seen.offered[2] and done.answer.startswith("ETH and")
    # A runaway model hits the hard limit; created cards survive with a fallback.
    monkeypatch.setattr(agent, "LIMITS", agent.UsageLimits(tool_calls_limit=1))
    monkeypatch.setattr(agent.tools, "dispatch", lambda *a: {"id": 1, "kind": "alert"})
    alert = dict(kind="alert", symbol="ETH", threshold=1, direction="below")
    use(
        monkeypatch,
        call("prepare_action", action=alert),
        call("quote", symbol="ETH"),
        "never reached",
    )
    done = ask("alert and more", owner="u")
    assert done.answer == agent.INCOMPLETE and done.actions == [
        {"id": 1, "kind": "alert"}
    ]


def test_answer_cannot_claim_a_card_that_was_not_created(monkeypatch):
    use(
        monkeypatch,
        "Two cards are ready for you to review.",
        "I can prepare a backtest card if you want one.",
    )
    done = ask("Biotech will be massive")
    assert done.answer.startswith("I can prepare") and not done.plan
    assert agent.CLAIM.search("回测卡片已就绪") and not agent.CLAIM.search(
        "要我建卡片吗"
    )


def test_reads_stop_after_the_time_budget(monkeypatch):
    monkeypatch.setattr(signals, "quote", lambda symbol: ("1", "fixture"))
    monkeypatch.setattr(reads, "SOFT_SECONDS", -1)
    seen = use(monkeypatch, "No time for more data.")
    assert ask("ETH?").answer.startswith("No time")
    assert "quote" not in seen.offered[0] and "web_search" not in seen.offered[0]


def test_idea_runs_in_the_background_and_reports_computed_figures(monkeypatch):
    added = []
    monkeypatch.setattr(
        agent.work, "add", lambda *a: added.append(a) or {"id": "idea-1"}
    )
    monkeypatch.setattr(
        agent.work, "change", lambda owner, key, action: {"id": key, "kind": "idea"}
    )
    monkeypatch.setattr(agent.work, "public", lambda row: row)
    idea = dict(
        title="Biotech vs Nasdaq",
        hypothesis="生物科技过去三个月跑赢纳斯达克",
        symbols=["XBI", "^NDX"],
        days=90,
        method="Compare total return of XBI and ^NDX over the window",
    )
    seen = use(
        monkeypatch,
        call("validate_idea", idea=idea),
        "已开始在后台验证，结果会发到这个对话。",
    )
    done = ask("生物科技会大涨吗？验证一下过去三个月", owner="u", session="s")
    assert returns(seen)[0] == {"status": "running_in_background", "id": "idea-1"}
    assert added[0][1:] == ("idea", idea, "s") and done.actions[0]["kind"] == "idea"
    # The checker fetches, computes in the sandbox and returns a structured finding.
    monkeypatch.setattr(tools.market_data, "series", feed(recent))
    finding = {
        "verdict": "supported",
        "summary": "XBI 涨幅高于 ^NDX。",
        "figures": [{"label": "XBI", "value": "+80%"}],
        "period": "最近 90 天",
        "caveats": [],
    }
    model, checked = scripted(
        call("price_history", symbol="XBI", days=90),
        call("analyze", code="round(XBI[-1] / XBI[0] - 1, 3)", series=["XBI"]),
        call("final_result", **finding),
    )
    monkeypatch.setattr(ideas, "checker", lambda: ideas.build(model))
    job = dict(spec=idea, owner="u", session_id="s")
    result, title, detail = ideas.run(job)
    assert title == "Idea · Biotech vs Nasdaq · supported" and result["reads"] == 2
    assert result["sources"] == ["fixture · completed daily bars", "Monty sandbox"]
    # The main check's last request; the 30-day pass that follows has its own.
    assert returns(checked[:3])[-1]["result"] == round(299 / 210 - 1, 3)


def test_short_strategies_profit_when_prices_fall():
    data = bars()
    long, short = (
        replay(plan(side=side), data)["result"] for side in ("long", "short")
    )
    # Same entries and exits; a short gains exactly what the long loses.
    assert [f["day"] for f in long["fills"]] == [f["day"] for f in short["fills"]]
    assert long["net"] == pytest.approx(-short["net"])
    trades = [t for c in short["candles"] for t in c["trades"]]
    assert trades[0]["side"] == "sell" and trades[1]["side"] == "buy"


def test_paid_searches_are_capped_and_free_quota_comes_first(monkeypatch):
    calls = []

    class Reply:
        def __init__(self, code, body, headers=None):
            self.status_code, self.body, self.headers = code, body, headers or {}

        def json(self):
            return self.body

    replies = {}

    def request(method, url, headers, timeout, json=None, params=None):
        calls.append((method, url.removeprefix("https://t/call/"), json or params))
        assert headers["X-Treg-Route-Max-Cost"] == "0.02"
        return replies[url.removeprefix("https://t/call/")]

    monkeypatch.setattr(sources, "treg_credentials", lambda: ("https://t", "k", None))
    monkeypatch.setattr(sources.httpx, "request", request)
    posts = {"posts": [{"text": "CUDA moat", "author": "a", "created": "2026-12-27"}]}
    replies["treg.web.search:free"] = Reply(429, {})
    replies["treg.web.search"] = Reply(
        200,
        {"output": {"results": [{"title": "t", "url": "u", "extra": "x"}]}},
        {"x-treg-cost-micro": "12300"},
    )
    replies["treg.x.search.posts:free"] = Reply(
        200, {"output": posts}, {"x-treg-cost-micro": "0"}
    )
    found = sources.web_search("Anthropic valuation")
    assert [c[1] for c in calls] == ["treg.web.search:free", "treg.web.search"]
    assert found == {
        "source": "treg · web search · $0.0123",
        "results": [{"title": "t", "url": "u"}],
    }
    # Who posted and when survive trimming; the free quota is labelled free.
    assert sources.x_posts("NVDA") == {
        "source": "treg · X posts · free",
        "results": posts["posts"],
    }
    # Trends keep the latest weeks rather than the oldest 400 characters.
    weeks = [
        {"date_from": f"w{i}", "date_to": f"e{i}", "values": [i]} for i in range(52)
    ]
    replies["treg.google.keywords.trends:free"] = Reply(
        200, {"output": {"series": [{"keywords": ["btc"], "data": weeks}]}}
    )
    trend = sources.search_trends(["btc"])["results"][0]
    assert trend["span"] == "w0 to e51" and len(trend["weeks"]) == 12
    assert trend["weeks"][-1] == {"from": "w51", "values": [51]}
    # A GET endpoint without free calls falls through to the paid route.
    replies["finnhub.metrics.basic:free"] = Reply(
        400, {}, {"x-treg-error-code": "sponsored_not_offered"}
    )
    replies["finnhub.metrics.basic"] = Reply(
        200,
        {"output": {"symbol": "NVDA", "metric": {"peTTM": 15.0, "noise": 1}}},
        {"x-treg-cost-micro": "0"},
    )
    metrics = sources.fundamentals("NVDA")
    assert calls[-1] == (
        "GET",
        "finnhub.metrics.basic",
        {"symbol": "NVDA", "metric": "all"},
    )
    assert metrics["results"]["peTTM"] == 15.0 and "noise" not in metrics["results"]
    # A malformed request is not retried as a paid call.
    replies["treg.web.search.news:free"] = Reply(422, {})
    with pytest.raises(Unavailable):
        sources.news_search("")
    assert calls[-1][1] == "treg.web.search.news:free"
    monkeypatch.setattr(sources, "treg_credentials", lambda: None)
    seen = use(
        monkeypatch,
        *[call("web_search", query=str(i)) for i in range(reads.PAID_BUDGET + 1)],
        "Done.",
    )
    ask("search a lot")
    results = returns(seen)
    assert results[0]["error"] == "unavailable" and results[-1] == reads.PAID


def test_review_hint_only_for_cards_still_waiting_on_the_person(monkeypatch):
    from app import research

    monkeypatch.setattr(agent, "config", lambda: ("glm", True))
    done = reads.Deps("q", "u", "s")
    done.answer = "Started."
    done.actions = [{"id": "1", "kind": "idea", "state": "active", "spec": {}}]
    assert research.reply(done)["answer"] == "Started."
    done.actions.append({"id": "2", "kind": "alert", "state": "draft", "spec": {}})
    assert research.reply(done)["answer"].endswith(research.REVIEW)
    done.approval = {"run": "r", "id": "2", "kind": "alert"}
    assert research.reply(done)["answer"] == "Started."


def test_final_answer_request_drops_earlier_reasoning(monkeypatch):
    # GLM kept reasoning for 30 s on the answer when earlier reasoning was in history.
    monkeypatch.setattr(signals, "quote", lambda symbol: ("1", "fixture"))
    monkeypatch.setattr(reads, "TOOL_BUDGET", 1)
    got = []

    def respond(messages, info):
        thoughts = [p for m in messages for p in m.parts if isinstance(p, ThinkingPart)]
        got.append((info.model_settings["extra_body"]["thinking"]["type"], thoughts))
        if len(got) == 1:
            return ModelResponse(
                parts=[ThinkingPart("long plan"), call("quote", symbol="ETH")]
            )
        return ModelResponse(parts=[TextPart("ETH is 1.")])

    model = agent.Writer(FunctionModel(respond))
    on = {"extra_body": {"thinking": {"type": "enabled"}}}
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(model, on))
    assert ask("ETH?").answer == "ETH is 1."
    assert got == [("enabled", []), ("disabled", [])]


@pytest.mark.parametrize("days", [7, 14, 30, 90])
def test_replay_preserves_independent_thirty_day_window(days):
    data = bars()[:140]
    result = replay(plan(days=days, crossing=True), data)
    assert len(result["result"]["candles"]) == days
    baseline = replay(plan(days=30, crossing=True), data)["result"]
    assert baseline["fills"]
    assert (result["recent"] if days != 30 else result["result"]) == baseline


def test_short_replay_needs_warmup_for_both_windows():
    with pytest.raises(MissingData, match="Insufficient warmup"):
        replay(plan(days=7), bars()[:40])
