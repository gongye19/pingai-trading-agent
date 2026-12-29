"""Replay GLM's string-valued plan inside otherwise normal tool arguments."""

import json

import pytest
from pydantic import ValidationError
from pydantic_ai.models.test import TestModel

from app.contracts import Plan
from app.conversation import agent
from app.market import market_data
from tests.support.http import stream
from tests.support.models import bars, call, feed, returns
from tests.support.readings import from_plan, read
from tests.support.streaming import streamed, tool
from tests.support.workspace import P, model, op, post

QUESTION = "回测 BTC 日收盘跌4%做多，持有3天，每次15美元，本金150美元，最近180天。"
# The arguments captured from the failing runs.
PLAN = dict(
    name="BTC 跌4%做多持有3天",
    symbol="BTC",
    source="hyperliquid",
    mode="dsl",
    condition="日收盘比前一天收盘下跌4%时买入做多",
    direction="drops",
    basis="Previous close",
    pct=4,
    side="long",
    days=180,
    hold=3,
    capital=150,
    amount=15,
    crossing=False,
    missing="skip",
)
ENCODED = json.dumps(PLAN, ensure_ascii=False)


@pytest.fixture
def client(clients, monkeypatch):
    monkeypatch.setattr(agent, "config", lambda: ("fixture", "configured", ""))
    monkeypatch.setattr(market_data, "series", feed(bars))
    return clients[0]


def propose(client, monkeypatch, plan, ndjson):
    """The reply, the tool results and the progress events of one proposal."""
    args = dict(plan=plan)
    body = dict(session_id="btc", question=QUESTION)
    read(monkeypatch, from_plan(QUESTION, PLAN))
    if ndjson:
        seen = streamed(
            monkeypatch, [tool("propose_strategy", **args)], ["回测已开始。"]
        )
        events = stream(client, "chat", **body)
        assert events[-1]["type"] == "done", events
        return events[-1]["reply"], returns(seen), events
    seen = model(monkeypatch, call("propose_strategy", **args), "回测已开始。")
    return post(client, "chat", **body), returns(seen), []


@pytest.mark.parametrize("ndjson", [False, True], ids=["json", "stream"])
@pytest.mark.parametrize("plan", [PLAN, ENCODED], ids=["object", "json-string"])
def test_plan_starts_one_backtest(client, monkeypatch, plan, ndjson):
    reply, results, events = propose(client, monkeypatch, plan, ndjson)
    key = results[-1]["id"]
    assert reply["id"] == key and reply["plan"] == Plan(**PLAN).model_dump()
    assert client.get(P + "runs/" + key).json()["status"] == "Running"
    started = [e for e in op(client)["events"] if e["title"] == "start"]
    assert [e["ref"] for e in started] == [key]
    assert not reply["approval"] and not op(client)["trades"]
    if ndjson:
        steps = [e for e in events if e.get("step") == 1]
        assert steps[0]["symbol"] == "BTC"
        assert [e["status"] for e in steps] == ["start", "done"]


@pytest.mark.parametrize("ndjson", [False, True], ids=["json", "stream"])
def test_string_plan_still_requires_the_selected_window(client, monkeypatch, ndjson):
    stale = json.dumps(PLAN | {"days": 90})
    _, results, _ = propose(client, monkeypatch, stale, ndjson)
    assert results[-1]["error"] == "clarification_required"
    assert not op(client)["events"]


INVALID = dict(
    double_encoded=json.dumps(ENCODED),
    truncated=ENCODED[:-1],
    array=json.dumps([PLAN]),
    null="null",
    oversized=" " * 16_384 + ENCODED,
    deep="[" * 16_000,
    extra=json.dumps(PLAN | {"unexpected": True}),
    zero_days=json.dumps(PLAN | {"days": 0}),
    not_a_number=json.dumps(PLAN | {"pct": float("nan")}),
    over_capital=json.dumps(PLAN | {"amount": 151}),
    implicit_rule=json.dumps({k: v for k, v in PLAN.items() if k != "pct"}),
)


@pytest.mark.parametrize("ndjson", [False, True], ids=["json", "stream"])
@pytest.mark.parametrize("plan", INVALID.values(), ids=INVALID)
def test_invalid_string_plan_never_starts(client, monkeypatch, plan, ndjson):
    # One bad attempt is retried, then the model answers without a backtest.
    args = dict(plan=plan)
    read(monkeypatch, from_plan(QUESTION, PLAN))
    if ndjson:
        streamed(monkeypatch, [tool("propose_strategy", **args)], ["请确认参数。"])
        events = stream(client, "chat", session_id="btc", question=QUESTION)
        assert events[-1]["type"] == "done", events
        assert all("symbol" not in e for e in events) or isinstance(
            json.loads(plan), dict
        )
    else:
        model(monkeypatch, call("propose_strategy", **args), "请确认参数。")
        post(client, "chat", session_id="btc", question=QUESTION)
    assert not op(client)["events"]


def test_http_model_and_tool_schema_stay_strict():
    with pytest.raises(ValidationError):
        Plan.model_validate(ENCODED)
    seen = TestModel(call_tools=[], custom_output_text="ok")
    agent.build(seen).run_sync("x", deps=agent.Deps("owner", "x"))
    tools = {t.name: t for t in seen.last_model_request_parameters.function_tools}
    schema = tools["propose_strategy"].parameters_json_schema
    plan = schema["properties"]["plan"]
    target = schema["$defs"][plan["$ref"].split("/")[-1]] if "$ref" in plan else plan
    assert target["type"] == "object" and target["additionalProperties"] is False
    # A mean basis is accepted only by the proposal tool. The HTTP plan
    # still requires one of the existing persisted bases.
    basis = target["properties"]["basis"]["anyOf"]
    mean = next(item for item in basis if "$ref" in item)
    fields = schema["$defs"][mean["$ref"].split("/")[-1]]
    assert fields["additionalProperties"] is False
    assert set(fields["required"]) == {"sessions", "include_today"}
    with pytest.raises(ValidationError):
        Plan.model_validate(PLAN | {"basis": {"sessions": 10, "include_today": True}})
