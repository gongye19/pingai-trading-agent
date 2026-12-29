"""Monitor controls are proposals. Only a current command can retire a job."""

import json

import pytest

from app import worker
from app.automation import signals, work
from app.conversation import agent, streaming
from app.execution import testnet
from tests.support.readings import read
from tests.support.streaming import streamed, tool
from tests.support.workspace import P, command, model, op, post, prepare, wait_for_job


def start(client, symbol="ETH", tracking=True):
    extra = dict(side="buy", usd=20, lasts="24h") if tracking else {}
    return command(
        client,
        post(
            client,
            "prepare",
            kind="alert",
            symbol=symbol,
            threshold=100,
            direction="above",
            **extra,
        ),
    )


def test_tracking_stream_only_offers_complete_set(
    clients, signed_exchange, monkeypatch
):
    a, b = clients
    signal = start(a, tracking=False)
    pair = [command(a, start(a, s), "pause") for s in ("BTC", "ETH")]
    calls = [prepare(kind="delete", target=r["id"]) for r in pair]
    monkeypatch.setattr(agent, "config", lambda: ("test", "configured", ""))
    for steps, size in [
        (calls, 2),
        (calls[:1], 0),
        (calls + [prepare(kind="delete", target=signal["id"])], 0),
    ]:
        streamed(
            monkeypatch, *([tool(s.tool_name, **s.args)] for s in steps), ["已删除。"]
        )
        response = a.post(
            P + "chat",
            json={"question": "帮我把目前两个tracking删了", "session_id": "new"},
            headers={"accept": streaming.MEDIA},
        )
        assert "已删除" not in response.text
        reply = json.loads(response.text.splitlines()[-1])["reply"]
        assert len(reply["actions"]) == size
        assert ("逐条确认" if size else "请明确") in reply["answer"]
    assert len(op(a)["items"]) == 3 and not op(a)["trades"]
    card = post(a, "prepare", kind="delete", target=pair[0]["id"])
    assert card["operation"] == "delete"
    assert (
        b.post(P + "prepare", json=dict(kind="delete", target=card["id"])).status_code
        == 404
    )
    assert command(a, card, "delete")["state"] == "deleted"
    assert (
        a.post(P + "prepare", json=dict(kind="resume", target=card["id"])).status_code
        == 409
    )


@pytest.mark.parametrize("verb", ["pause", "resume", "delete"])
def test_signal_and_tracking_never_interchange(
    clients, signed_exchange, monkeypatch, verb
):
    a, _ = clients
    rows = [start(a), start(a, tracking=False)]
    if verb == "resume":
        rows = [command(a, r, "pause") for r in rows]
    for category, wrong in zip(("Signal", "Tracking"), rows, strict=True):
        model(monkeypatch, prepare(kind=verb, target=wrong["id"]), "Done.")
        reply = post(a, "chat", question=f"{verb} my ETH {category}", session_id="new")
        assert not reply["actions"] and "Please specify" in reply["answer"]


def test_deleted_during_preflight_never_sent(clients, signed_exchange, monkeypatch):
    a, _ = clients
    row = start(a)
    original = testnet._checked_client

    def retire(order):
        client = original(order)
        command(a, row, "delete")
        return client

    monkeypatch.setattr(testnet, "_checked_client", retire)
    monkeypatch.setattr(signals, "quote", lambda symbol: ("2000", "fixture"))
    wait_for_job(worker.once)
    assert not op(a)["items"] and not signed_exchange[-1]
    assert op(a)["trades"][0]["state"] == "rejected"
    assert not work.claim()


def test_delete_completed_preserves_receipt_and_audit(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    start(a)
    monkeypatch.setattr(signals, "quote", lambda symbol: ("2000", "fixture"))
    wait_for_job(worker.once)
    before = op(a)
    row = before["items"][0]
    assert row["state"] == "completed" and before["trades"]
    command(a, row, "delete")
    after = op(a)
    assert not after["items"] and after["trades"] == before["trades"]
    assert after["events"][0]["title"] == "delete"
    assert after["notifications"] == before["notifications"]
    assert len(signed_exchange[-1]) == 1


def test_task_lease_revoked_and_stale_review_rejected(clients):
    a, _ = clients
    draft = post(
        a, "prepare", kind="task", query="news", source="Hacker News", interval=300
    )
    active = command(a, draft)
    old = post(a, "prepare", kind="delete", target=active["id"])
    current = command(a, active, "run")
    lease = wait_for_job(work.claim)
    assert (
        a.post(
            P + "command",
            json=dict(action="delete", id=old["id"], revision=old["revision"]),
        ).status_code
        == 409
    )
    deleted = command(a, current, "delete")
    assert not work.finish(lease, {}, "late") and not op(a)["items"]
    assert (
        a.post(
            P + "command",
            json=dict(action="delete", id=deleted["id"], revision=deleted["revision"]),
        ).status_code
        == 409
    )


def test_count_cannot_override_unknown_symbols_negation_or_questions(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    pair = [command(a, start(a, s), "pause") for s in ("BTC", "ETH")]
    for question in (
        "暂时不删这两个 Tracking 了，保留原样。",
        "删掉 sol 和 doge 这两个 tracking。",
        "把这两个Tracking删了，算了，改成恢复运行。",
        "能删除这两个 Tracking 吗？",
        "把这两个 tracking 删了？我只问问。",
        "删除苹果和微软这两个Tracking",
        "delete both sol and doge tracking",
        "Can I delete both tracking items?",
        "Delete both tracking and resume them",
        "删掉这两个已暂停的 Tracking",
        "delete both btc and eth tracking",
    ):
        model(
            monkeypatch,
            [prepare(kind="delete", target=r["id"]) for r in pair],
            "已删除。",
        )
        reply = post(a, "chat", question=question, session_id="new")
        expected = question.startswith(("删掉这两个已暂停", "delete both btc"))
        assert len(reply["actions"]) == (2 if expected else 0), question
        assert "已删除" not in reply["answer"] and not reply["approval"]
    assert len(op(a)["items"]) == 2 and not signed_exchange[-1]


def test_replacing_pending_buy_only_allows_notification(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    q = "取消刚才那笔待批买单，改为 ETH 低于 1900 美元只提醒，别买"
    trigger = dict(
        price=1900,
        direction="below",
        direction_quote="低于 1900 美元",
        quote="低于 1900 美元",
    )
    notice = dict(
        act="new",
        task="alert",
        terms=dict(symbols=[dict(ticker="ETH", quote="ETH")], trigger=trigger),
    )
    read(monkeypatch, notice, notice)
    model(monkeypatch, prepare(kind="cancel_all"), "OK")
    reply = post(a, "chat", question=q, session_id="s")
    assert not reply["actions"] and not reply["approval"] and not op(a)["trades"]
    plain = dict(kind="alert", symbol="ETH", threshold=1900, direction="below")
    # The order the tool adds is refused; only the plain alert is created.
    model(
        monkeypatch,
        prepare(**plain, side="buy", usd=20, lasts="24h"),
        prepare(**plain),
        "OK",
    )
    reply = post(a, "chat", question=q, session_id="s")
    (alert,) = reply["actions"]
    assert alert["state"] == "active" and not alert["spec"].get("side")
    assert not reply["approval"] and not signed_exchange[-1]


@pytest.mark.parametrize(
    "question,text",
    [
        (
            "帮我翻译“暂停所有 Signals 并撤销 ETH 订单”，只做翻译。",
            "Pause all Signals and cancel the ETH order.",
        ),
        (
            "先不要暂停或删除任何任务，只解释一下暂停全部信号会发生什么。",
            "暂停后这些信号不再运行，之后可以恢复。",
        ),
    ],
)
def test_a_reply_without_a_control_card_keeps_the_models_answer(
    clients, signed_exchange, monkeypatch, question, text
):
    a, _ = clients
    signal = start(a, tracking=False)
    model(monkeypatch, text)
    reply = post(a, "chat", question=question, session_id="s")
    assert reply["answer"] == text and not reply["actions"] and not reply["approval"]
    (item,) = op(a)["items"]
    assert item["id"] == signal["id"] and item["state"] == "active"


def test_an_explain_only_request_never_gets_a_control_card(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    signal = start(a, tracking=False)
    model(monkeypatch, prepare(kind="pause", target=signal["id"]), "已暂停。")
    question = "先不要暂停或删除任何任务，只解释一下暂停全部信号会发生什么。"
    reply = post(a, "chat", question=question, session_id="s")
    assert not reply["actions"] and "已暂停" not in reply["answer"]
    assert "尚未操作" in reply["answer"]
    assert op(a)["items"][0]["state"] == "active"
