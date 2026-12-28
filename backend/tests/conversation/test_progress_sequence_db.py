"""Real NDJSON tool steps from a scripted model and fixed, private results."""

import json
from collections import Counter

import pytest
from pydantic_ai.models.function import DeltaToolCall

from app.automation import signals
from app.conversation import agent, tools
from app.market import markets
from tests.support.http import stream
from tests.support.streaming import streamed


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setattr(agent, "config", lambda: ("fixture", "configured", ""))


def batch(*calls):
    return {
        index: DeltaToolCall(name, json.dumps(args), tool_call_id=f"private-{index}")
        for index, (name, args) in enumerate(calls, 1)
    }


def progress(client):
    *lines, done = stream(
        client, "chat", question="Compare ETH and BTC", session_id="one"
    )
    assert done["type"] == "done" and done["reply"]["answer"] == "Finished."
    events = [e for e in lines if e["type"] == "progress"]
    assert "private" not in json.dumps(events).lower()
    calls = [e for e in events if "step" in e]
    starts = [e for e in calls if e["status"] == "start"]
    assert [e["step"] for e in starts] == list(range(1, len(starts) + 1))
    assert len(calls) == 2 * len(starts)
    pairs = []
    for start in starts:
        first, end = [e for e in calls if e["step"] == start["step"]]
        assert first == start and end["action"] == first["action"]
        assert end["status"] in ("done", "failed")
        pairs.append((first, end))
    return pairs


def test_parallel_duplicates_share_data_but_not_progress(clients, monkeypatch):
    a, _ = clients
    seen = Counter()

    def price(symbol):
        seen[symbol] += 1
        if symbol == "BTC":
            raise TimeoutError("private upstream detail")
        return "2012.75", "fixture"

    monkeypatch.setattr(signals, "quote", price)
    eth = ("quote", {"symbol": "ETH"})
    btc = ("quote", {"symbol": "BTC"})
    # A provider can reuse a call ID in a subsequent response.
    streamed(monkeypatch, [batch(eth, btc, eth)], [batch(eth)], ["Finished."])
    pairs = progress(a)
    assert seen == {"ETH": 1, "BTC": 1}
    assert [(s["symbol"], e["status"]) for s, e in pairs] == [
        ("ETH", "done"),
        ("BTC", "failed"),
        ("ETH", "done"),
        ("ETH", "done"),
    ]
    for start, end in pairs:
        assert start["action"] == "check_price"
        if end["status"] == "failed":
            assert "detail" not in end
        else:
            assert end["detail"]["price"] == "2012.75"


def test_progress_is_not_a_copy_of_the_request_or_account(clients, monkeypatch):
    a, _ = clients
    address = "0x" + "4" * 40
    monkeypatch.setattr(
        tools,
        "account_view",
        lambda _: dict(
            address=address, equity="98765.432", orders=["private"], source="fixture"
        ),
    )
    monkeypatch.setattr(
        markets,
        "find",
        lambda q: dict(
            query=q, source="fixture", matches=[dict(coin="xyz:NVDA", extra="private")]
        ),
    )
    monkeypatch.setattr(
        markets,
        "candles",
        lambda *args: dict(
            source="fixture", candles=[dict(close="201.5", t="private")]
        ),
    )
    streamed(
        monkeypatch,
        [
            batch(
                ("testnet_account", {}),
                ("find_market", {"query": "private"}),
                ("candles", dict(coin="xyz:NVDA", interval="1h", bars=24)),
            )
        ],
        ["Finished."],
    )
    account, search, candles = progress(a)
    assert address not in json.dumps(account) and "98765.432" not in json.dumps(account)
    assert all(end["status"] == "done" for _, end in [account, search, candles])
    assert search[1]["detail"] == {"matches": ["xyz:NVDA"], "count": 1}
    assert candles[0]["detail"] == {"interval": "1h", "bars": 24}
    assert candles[1]["detail"] == {"count": 1, "price": "201.5"}


def test_parallel_proposals_have_one_review(clients, signed_exchange, monkeypatch):
    from tests.support.workspace import op

    a, _ = clients
    order = (
        "prepare_action",
        {"action": dict(kind="order", symbol="ETH", side="buy", usd=20)},
    )
    streamed(monkeypatch, [batch(order, order)], ["Finished."])
    *_, done = stream(a, "chat", question="Buy $20 of ETH", session_id="parallel")
    assert done["type"] == "done"
    (review,) = op(a)["trades"]
    assert review["state"] == "review"
    assert done["reply"]["approval"]["id"] == review["id"]
    assert not signed_exchange[-1]


def test_unsigned_review_cannot_claim_a_fill(clients, exchange, monkeypatch):
    from tests.support.streaming import tool
    from tests.support.workspace import post

    a, _ = clients
    address, _, _, sent = exchange
    post(a, "wallet", address=address)
    streamed(
        monkeypatch,
        [
            tool(
                "prepare_action",
                action=dict(kind="order", symbol="ETH", side="buy", usd=20),
            )
        ],
        ["Already filled."],
    )
    result = stream(a, "chat", question="Buy $20 of ETH", session_id="unsigned")
    run = result[-1]["reply"]["approval"]["run"]
    events = stream(a, "chat/approve", run=run, approve=True)
    assert events[-1]["type"] == "done" and not sent
    assert "not confirmed" in events[-1]["reply"]["answer"]
    assert "Already filled" not in str(events)
