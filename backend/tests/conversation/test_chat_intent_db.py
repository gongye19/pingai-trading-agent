"""Scripted tool choices verify the resulting actions, not live model intent."""

import pytest

from tests.support.readings import read
from tests.support.workspace import P, model, op, post, prepare

ETH = [dict(ticker="ETH", quote="ETH")]
# 今天跌到1900买入20美元ETH, every term in the user's words.
ORDER_READ = dict(
    act="new",
    task="tracking",
    terms=dict(
        symbols=ETH,
        trigger=dict(
            price=1900, direction="below", direction_quote="跌到1900", quote="跌到1900"
        ),
        trade=dict(side="buy", quote="买入"),
        amount=dict(value=20, unit="usd", quote="20美元"),
        lasts=dict(period="today", quote="今天"),
    ),
)


@pytest.mark.parametrize(
    "change",
    [
        "改主意了，ETH 今天相对 UTC 开盘跌 3% 只提醒，不买",
        # The coin was named only in the earlier, undrafted order message.
        "改主意了，今天相对 UTC 开盘跌 3% 只提醒，不买",
    ],
    ids=["names-coin", "coin-earlier"],
)
def test_ambiguous_buy_then_alert_only(clients, signed_exchange, monkeypatch, change):
    a, _ = clients
    _, _, _, submitted = signed_exchange
    # Missing USD must prompt for clarification before creating even a draft.
    incomplete = prepare(kind="order", symbol="ETH", side="buy")
    seen = model(monkeypatch, incomplete, "请确认买入多少美元？")
    question = "ETH 有点跌，帮我买一点"
    reply = post(a, "chat", session_id="intent", question=question)
    assert len(seen) == 2 and not reply["actions"] and not reply["approval"]
    assert not op(a)["trades"] and not submitted
    turn = dict(question=question, model=reply["model"], answer=reply["answer"])
    chat = dict(id="intent", title="ETH", scope=dict(entry="workspace"), turns=[turn])
    post(a, "sessions", version=0, sessions=[chat], trials=[])

    alert = prepare(
        kind="alert",
        symbol="ETH",
        basis="utc_open",
        direction="below",
        threshold=3,
        lasts="today",
    )
    model(monkeypatch, alert, "请核对提醒")
    trigger = dict(
        price=3,
        basis="utc_open",
        direction="below",
        direction_quote="跌 3%",
        quote="跌 3%",
    )
    terms = dict(trigger=trigger, lasts=dict(period="today", quote="今天"))
    named = "ETH" in change
    if named:
        terms["symbols"] = ETH
    read(monkeypatch, dict(act="new", task="alert", terms=terms))
    reply = post(a, "chat", session_id="intent", question=change)
    assert not reply["approval"]
    if not named:
        # Only this message's words are evidence: the server asks for the coin
        # instead of taking it from the model (INT-02 S2).
        assert reply["answer"].startswith("尚未创建。") and "标的" in reply["answer"]
        assert not reply["actions"] and not op(a)["items"]
        assert not op(a)["trades"] and not submitted
        return
    (card,) = reply["actions"]
    assert card["kind"] == "alert" and card["state"] == "active"
    spec = card["spec"]
    assert spec["basis"] == "utc_open" and spec["threshold"] == 3
    assert not spec.get("side") and not spec.get("usd")
    assert not op(a)["trades"] and not submitted


@pytest.mark.parametrize(
    "decline_in_dialog", [True, False], ids=["decline-first", "chat-only"]
)
def test_replace_pending_buy_with_alert(
    clients, signed_exchange, monkeypatch, decline_in_dialog
):
    a, _ = clients
    _, _, _, submitted = signed_exchange
    order = prepare(kind="order", symbol="ETH", side="buy", usd=20)
    model(monkeypatch, order, "请检查回执")
    question = "现在买入 20 美元 ETH"
    reply = post(a, "chat", session_id="intent", question=question)
    assert "这条消息中的卡片" in reply["answer"]
    assert "弹窗" not in reply["answer"]
    approval = reply["approval"]
    turn = dict(
        question=question,
        model=reply["model"],
        answer=reply["answer"],
        approval=approval,
        tools=[dict(kind="trade", id=approval["id"])],
    )
    chat = dict(id="intent", title="ETH", scope=dict(entry="workspace"), turns=[turn])
    version = post(a, "sessions", version=0, sessions=[chat], trials=[])["version"]
    if decline_in_dialog:
        post(a, "chat/approve", run=approval["run"], approve=False)
        approval["decided"] = "declined"
        assert op(a)["trades"][0]["state"] == "rejected"
    alert = prepare(kind="alert", symbol="ETH", direction="below", threshold=1900)
    model(monkeypatch, alert, "请核对提醒")
    trigger = dict(
        price=1900,
        direction="below",
        direction_quote="低于 1900 美元",
        quote="低于 1900 美元",
    )
    read(
        monkeypatch,
        dict(act="new", task="alert", terms=dict(symbols=ETH, trigger=trigger)),
    )
    correction = "取消刚才那笔待批买单，改为 ETH 低于 1900 美元只提醒，别买"
    change = post(a, "chat", session_id="intent", question=correction)
    (card,) = change["actions"]
    assert card["kind"] == "alert" and not change["approval"]
    chat["turns"].append(
        dict(
            question=correction,
            answer=change["answer"],
            model=change["model"],
            tools=[dict(kind="alert", id=card["id"])],
        )
    )
    post(a, "sessions", version=version, sessions=[chat], trials=[])
    assert not submitted
    model(monkeypatch, "请检查回执")
    # A delayed click from the old page must not send the superseded order.
    old = a.post(P + "chat/approve", json=dict(run=approval["run"], approve=True))

    assert (old.status_code, len(submitted)) == (409, 0)

    trade = post(a, "trade", id=approval["id"], operation="confirm")
    assert trade["state"] == "rejected" and not submitted


def test_other_chats_preserve_review(clients, signed_exchange, monkeypatch):
    a, b = clients
    order = prepare(kind="order", symbol="ETH", side="buy", usd=20)
    model(monkeypatch, order, "ok", "ok", "declined")
    approval = post(a, "chat", session_id="one", question="买入20美元ETH")["approval"]
    post(a, "chat", session_id="two", question="取消")
    post(b, "chat", session_id="one", question="取消")
    assert op(a)["trades"][0]["state"] == "review"
    post(a, "chat/approve", run=approval["run"], approve=False)
    assert not signed_exchange[-1]


def test_replaced_conditional_cannot_be_armed(clients, signed_exchange, monkeypatch):
    a, _ = clients
    action = prepare(
        kind="alert",
        symbol="ETH",
        direction="below",
        threshold=1900,
        side="buy",
        usd=20,
        lasts="today",
    )
    model(monkeypatch, action, "新问题")
    read(monkeypatch, ORDER_READ, dict(act="cancel", task="tracking"))
    first = post(a, "chat", session_id="s", question="今天跌到1900买入20美元ETH")
    card = first["actions"][0]
    post(a, "chat", session_id="s", question="不要买了，先看看")
    old = dict(run=first["approval"]["run"], approve=True)
    assert a.post(P + "chat/approve", json=old).status_code == 409
    start = dict(id=card["id"], revision=card["revision"], action="start")
    assert a.post(P + "command", json=start).status_code == 409
    assert op(a)["items"][0]["state"] == "cancelled"
    assert not signed_exchange[-1]


def test_chat_continuation_preserves_active_tracking(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    action = prepare(
        kind="alert",
        symbol="ETH",
        direction="below",
        threshold=1900,
        side="buy",
        usd=20,
        lasts="today",
    )
    model(monkeypatch, action, "已启动", "说明")
    read(monkeypatch, ORDER_READ, dict(act="discuss", task="tracking"))
    first = post(a, "chat", session_id="s", question="今天跌到1900买入20美元ETH")
    post(a, "chat/approve", run=first["approval"]["run"], approve=True)
    before = op(a)["items"]
    post(a, "chat", session_id="s", question="为什么还没买？")
    assert before[0]["state"] == "active" and op(a)["items"] == before
    assert not signed_exchange[-1]
