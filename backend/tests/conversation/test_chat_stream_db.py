"""NDJSON chat over the real routes, approvals and orders, on fake transport."""

from app.conversation import agent
from tests.support.http import NDJSON, stream
from tests.support.readings import read
from tests.support.streaming import step, streamed, tool
from tests.support.workspace import P, model, post

REVIEW = {"type": "progress", "stage": "review"}
REPLY = {
    "answer",
    "actions",
    "approval",
    "sources",
    "suggestion",
    "memorySaved",
    "plan",
    "id",
    "model",
    "evidence",
    "recall",
    "earlier",
}


def test_chat_streams_a_trade_approval_and_runs_it_once(
    clients, signed_exchange, monkeypatch
):
    a, b = clients
    _, _, info, submitted = signed_exchange
    receipt = dict(oid=801, avgPx="1999", totalSz="0.0099")
    info["replies"] = {
        "order": {
            "status": "ok",
            "response": {"data": {"statuses": [{"filled": receipt}]}},
        }
    }
    order = dict(kind="order", symbol="ETH", side="buy", usd=20)
    # The JSON route is unchanged for clients that do not ask for a stream.
    model(monkeypatch, "ETH is quiet.")
    plain = post(a, "chat", question="ETH?", session_id="s")
    assert set(plain) == REPLY and plain["answer"] == "ETH is quiet."
    assert plain["memorySaved"] is None

    streamed(
        monkeypatch,
        ["I'll buy ", "$20 of ETH.", tool("prepare_action", action=order)],
        ["Filled ", "on Testnet."],
    )
    *events, done = stream(a, "chat", question="Buy $20 of ETH", session_id="s")
    # The request and the rounded review have separate, typed fields.
    # The model's words beside the card never stream; the server's text does.
    assert events == [
        REVIEW | {"status": "start"},
        # The proposal's terms show once the server accepted them.
        step(1, "prepare_trade", "start") | {"symbol": "ETH"},
        REVIEW | {"status": "done"},
        step(1, "prepare_trade", "done")
        | {
            "detail": {
                "side": "buy",
                "usd": "20",
                "state": "review",
                "quantity": "0.0099",
                "price": "2010.0",
            }
        },
        {"type": "delta", "text": agent.WAITING},
    ]
    reply = done["reply"]
    assert done["type"] == "done" and set(reply) == REPLY
    (card,) = reply["actions"]
    approval = reply["approval"]
    assert approval["id"] == card["id"] and card["state"] == "review"
    assert reply["answer"] == agent.WAITING and not submitted

    decision = dict(run=approval["run"], approve=True)
    (denied,) = stream(b, "chat/approve", **decision)
    assert denied["type"] == "error" and denied["status"] == 404 and not submitted
    *events, done = stream(a, "chat/approve", **decision)
    assert events == [
        REVIEW | {"status": "start"},
        # Only the approved call is shown as sending the order.
        step(1, "send_trade", "start")
        | {"symbol": "ETH", "detail": {"side": "buy", "usd": "20"}},
        REVIEW | {"status": "done"},
        step(1, "send_trade", "done")
        | {"detail": {"state": "filled", "quantity": "0.0099", "price": "1999"}},
        # Held until the server checked the answer, then sent once.
        {"type": "delta", "text": "Filled on Testnet."},
    ]
    reply = done["reply"]
    assert reply["answer"] == "Filled on Testnet." and not reply["approval"]
    assert len(submitted) == 1 and not reply["actions"]
    (ref,) = reply["evidence"]
    assert ref["id"] == card["id"] and ref["state"] == "filled"
    # The same decision again, streamed or not, is refused and sends nothing more.
    (again,) = stream(a, "chat/approve", **decision)
    assert again["type"] == "error" and again["status"] == 409
    assert a.post(P + "chat/approve", json=decision).status_code == 409
    assert len(submitted) == 1


def test_stream_needs_a_configured_model_before_it_starts(clients, monkeypatch):
    a, _ = clients
    monkeypatch.setattr(agent, "config", lambda: ("test", "", ""))
    res = a.post(P + "chat", json={"question": "ETH?"}, headers=NDJSON)
    assert res.status_code == 503 and res.json() == {"detail": "GLM is not configured"}


def test_notification_progress_and_persisted_action_agree(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    monkeypatch.setattr(agent, "config", lambda: ("test", "fixture", ""))
    action = dict(
        kind="alert",
        symbol="ETH",
        direction="below",
        threshold=5,
        basis="utc_open",
        side="buy",
        usd=100,
    )
    symbols = [dict(ticker="ETH", quote="ETH")]
    trigger = dict(
        price=5,
        basis="utc_open",
        direction="below",
        direction_quote="跌 5%",
        quote="跌 5%",
    )
    notice = dict(symbols=symbols, trigger=trigger)
    order = notice | dict(
        trade=dict(side="buy", quote="买"),
        amount=dict(value=100, unit="usd", quote="100 美元"),
    )
    for q, expected, reading in [
        ("ETH 跌 5% 提醒我，先不买", None, dict(task="alert", terms=notice)),
        (
            "ETH 跌 5% 买 100 美元并提醒我",
            "prepare_order_alert",
            dict(task="tracking", terms=order),
        ),
    ]:
        read(monkeypatch, dict(act="new") | reading)
        streamed(monkeypatch, [tool("prepare_action", action=action)], ["OK."])
        lines = stream(a, "chat", question=q, session_id="eth")
        steps = [line["action"] for line in lines if "step" in line]
        if expected is None:
            # A notice was asked: the model's order is refused before it begins,
            # so no step shows and nothing is kept (INT-02 S2).
            reply = lines[-1]["reply"]
            assert steps == [] and not reply["actions"] and not reply["approval"]
            assert not signed_exchange[-1]
            continue
        assert steps == [expected, expected]
        start, done = [x for x in lines if "step" in x]
        # The terms show once the server accepted the proposal.
        assert start["symbol"] == "ETH" and "detail" not in start
        assert done["detail"]["direction"] == "below"
        assert done["detail"]["threshold"] == "5"
        assert done["detail"]["basis"] == "utc_open"
        assert bool(lines[-1]["reply"]["approval"]) == (
            expected == "prepare_order_alert"
        )
        assert not signed_exchange[-1]


def test_account_news_and_market_use_tool_shapes(clients, signed_exchange, monkeypatch):
    from app.automation import signals
    from app.conversation import tools
    from app.market import markets

    a, _ = clients
    monkeypatch.setattr(agent, "config", lambda: ("test", "fixture", ""))
    private = "unpublished"
    monkeypatch.setattr(
        tools,
        "account",
        lambda owner: dict(
            address=private,
            network="testnet",
            equity="0",
            margin="0",
            available="0",
            positions=[private] * 21,
            orders=[],
            fills=[private],
        ),
    )
    monkeypatch.setattr(signals, "headlines", lambda q, s: [private] * 3)
    monkeypatch.setattr(markets, "contexts", lambda dex: {"ETH": {"markPx": "123"}})
    monkeypatch.setattr(
        markets, "call", lambda *a, **kw: {"levels": [[{"px": "122"}], [{"px": "124"}]]}
    )
    streamed(
        monkeypatch,
        [tool("testnet_account")],
        [tool("news", query=private)],
        [tool("market_snapshot", coin="ETH")],
        ["OK."],
    )
    lines = stream(a, "chat", question="Check ETH", session_id="s")
    results = {
        x["action"]: x.get("detail")
        for x in lines
        if "step" in x and x["status"] == "done"
    }
    assert results == {
        "read_testnet_account": {"positions": 21, "orders": 0},
        "read_news": {"count": 3},
        "read_market": {"price": "123", "bid": "122", "ask": "124"},
    }
    assert private not in str(lines[:-1])
