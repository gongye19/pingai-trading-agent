import asyncio
import json
from datetime import date, timedelta
from decimal import Decimal

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from app import agent, database, signals, strategies, worker
from app.contracts import ACTIONS, Action, Plan
from app.errors import VenueUnsupported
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
    monkeypatch.setattr(worker.work, "claim", lambda: job)
    monkeypatch.setattr(
        worker.work, "finish", lambda *args, **kw: finished.append((args, kw))
    )
    monkeypatch.setattr(worker.market_data, "series", feed(history))
    assert worker.once()
    ((args, kw),) = finished
    assert args[1] == {} and kw == dict(error=message, terminal=state)


def scripted(*replies):
    """A stand-in model: tool calls first, then the text answer. No provider calls."""
    seen = []

    def respond(messages, info):
        seen.append(messages)
        step = replies[min(len(seen), len(replies)) - 1]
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


def test_backtest_card_is_checked_and_created_once(monkeypatch):
    added = []
    monkeypatch.setattr(
        agent.work, "add", lambda *a: added.append(a) or {"id": "exp-1"}
    )
    broken = python_plan("return closes.pop()").model_dump()
    seen = use(
        monkeypatch,
        call("propose_backtest", plan=broken),
        call("propose_backtest", plan=python_plan().model_dump()),
        call("propose_backtest", plan=plan().model_dump()),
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


def test_flawed_rows_reach_the_model_which_chooses_to_skip(monkeypatch):
    def series(symbol, source="yahoo", missing="fail"):
        if missing == "fail":
            raise MissingData("Yahoo Finance ETH has empty rows on 2026-12-26.")
        return feed(bars)(symbol)

    monkeypatch.setattr(agent.market_data, "series", series)
    monkeypatch.setattr(agent.work, "add", lambda *a: {"id": "exp-2"})
    eth = plan(symbol="ETH", name="ETH dip")
    seen = use(
        monkeypatch,
        call("propose_backtest", plan=eth.model_dump()),
        call("propose_backtest", plan=eth.model_dump() | {"missing": "skip"}),
        "Yahoo had an empty row on 2026-12-26, so I skipped it. Card ready.",
    )
    done = ask("Backtest buying ETH after a 3% drop", owner="u")
    first, second = returns(seen)
    assert first["error"] == "data_issue" and "2026-12-26" in first["detail"]
    assert "No card" in first["note"] and second["id"] == "exp-2"
    assert done.plan.missing == "skip" and done.plan_id == "exp-2"


def test_model_reads_public_prices_through_tools(monkeypatch):
    monkeypatch.setattr(signals, "quote", lambda symbol: ("3500", "fixture mid"))
    monkeypatch.setattr(strategies.market_data, "series", feed(bars))
    seen = use(
        monkeypatch,
        ToolCallPart("quote", {"symbol": "ETH"}),
        ToolCallPart("daily_closes", {"symbol": "ETH", "sessions": 99}),
        "ETH 3500, flat versus yesterday.",
    )
    done = ask("ETH 多少钱，比昨天涨了吗")
    assert done.answer.startswith("ETH 3500")
    assert [r["source"] for r in done.reads] == [
        "fixture mid",
        "Yahoo Finance · completed daily bars",
    ]
    # The model saw the tool results, capped at 30 sessions.
    price, closes = returns(seen)
    assert price["price"] == "3500" and len(closes["bars"]) == 30
    assert closes["bars"][-1] == {"day": "2025-06-09", "open": "95", "close": "95"}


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
        "daily_closes",
        "find_market",
        "market_snapshot",
        "candles",
        "funding_history",
        "order_book",
        "search_symbols",
        "testnet_account",
        "workspace_records",
        "analyze",
        "experiment_ledger",
        "prepare_action",
        "propose_backtest",
        "suggest_memory",
    }


def test_unavailable_price_is_reported_to_the_model(monkeypatch):
    def offline(symbol):
        raise MissingData()

    def unlisted(query):
        raise VenueUnsupported("Hyperliquid Testnet lists no live market for Anthropic")

    monkeypatch.setattr(signals, "quote", offline)
    monkeypatch.setattr(agent.markets, "find", unlisted)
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


def test_write_tools_only_create_cards_and_limit_trades(monkeypatch):
    described = json.dumps(Action.model_json_schema())
    assert all(k in described for k in ACTIONS) and "account" not in ACTIONS
    cards = []

    def dispatch(owner, action, session):
        if action.kind == "task":
            raise agent.Problem("X access is not configured")
        card = {
            "id": len(cards),
            "kind": "trade" if action.kind == "order" else "alert",
        }
        cards.append(card)
        return card

    monkeypatch.setattr(agent.tools, "dispatch", dispatch)
    order = dict(kind="order", symbol="ETH", side="buy", usd=100)
    seen = use(
        monkeypatch,
        call("prepare_action", action=order),
        call("prepare_action", action=order),
        call("prepare_action", action=dict(kind="task", query="ETH", source="X")),
        call(
            "prepare_action",
            action=dict(kind="alert", symbol="BTC", threshold=1, direction="below"),
        ),
        "One order and one alert are ready for review.",
    )
    done = ask("buy ETH twice, X news, BTC alert", owner="u")
    assert [c["kind"] for c in done.actions] == ["trade", "alert"]
    first, second, refused, alert = returns(seen)
    assert first["status"] == "awaiting_user_confirmation"
    assert second["error"] == "policy_blocked"
    assert refused["error"] == "invalid" and "No card" in refused["note"]
    assert alert["card"]["kind"] == "alert"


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
    monkeypatch.setattr(signals, "quote", lambda symbol: ("1", "fixture"))
    monkeypatch.setattr(agent, "TOOL_BUDGET", 1)
    seen = use(
        monkeypatch,
        call("quote", symbol="ETH"),
        call("quote", symbol="BTC"),
        "ETH is 1; I did not check BTC.",
    )
    done = ask("ETH and BTC?")
    assert returns(seen)[-1] == agent.BUDGET and done.answer.startswith("ETH is 1")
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
    monkeypatch.setattr(agent, "SOFT_SECONDS", -1)
    seen = use(monkeypatch, call("quote", symbol="ETH"), "No time for more data.")
    assert ask("ETH?").answer.startswith("No time") and returns(seen) == [agent.BUDGET]
