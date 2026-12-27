"""NDJSON chat over the real routes, approvals and orders, on fake transport."""

import json

from test_chat_stream import step, streamed, tool
from test_operations_db import P, model, post

from app import agent

NDJSON = {"accept": "application/x-ndjson"}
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


def stream(client, path, **body):
    res = client.post(P + path, json=body, headers=NDJSON)
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in res.text.splitlines()]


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
    # Preparing the dialog shows as review; its arguments never stream.
    assert events == [
        {"type": "delta", "text": "I'll buy "},
        {"type": "delta", "text": "$20 of ETH."},
        REVIEW | {"status": "start"},
        step(1, "prepare_trade", "start") | {"symbol": "ETH"},
        REVIEW | {"status": "done"},
        step(1, "prepare_trade", "done"),
    ]
    reply = done["reply"]
    assert done["type"] == "done" and set(reply) == REPLY
    (card,) = reply["actions"]
    approval = reply["approval"]
    assert approval["id"] == card["id"] and card["state"] == "review"
    assert reply["answer"] == "I'll buy $20 of ETH." and not submitted

    decision = dict(run=approval["run"], approve=True)
    (denied,) = stream(b, "chat/approve", **decision)
    assert denied["type"] == "error" and denied["status"] == 404 and not submitted
    *events, done = stream(a, "chat/approve", **decision)
    assert events == [
        REVIEW | {"status": "start"},
        # Only the approved call is shown as sending the order.
        step(1, "send_trade", "start") | {"symbol": "ETH"},
        REVIEW | {"status": "done"},
        step(1, "send_trade", "done"),
        {"type": "delta", "text": "Filled "},
        {"type": "delta", "text": "on Testnet."},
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
    for q, expected in [
        ("ETH 跌 5% 提醒我，先不买", "start_alert"),
        ("ETH 跌 5% 买 100 美元并提醒我", "prepare_order_alert"),
    ]:
        streamed(monkeypatch, [tool("prepare_action", action=action)], ["OK."])
        lines = stream(a, "chat", question=q, session_id="eth")
        assert [line["action"] for line in lines if "step" in line] == [
            expected,
            expected,
        ]
        assert bool(lines[-1]["reply"]["approval"]) == (
            expected == "prepare_order_alert"
        )
        assert not signed_exchange[-1]
