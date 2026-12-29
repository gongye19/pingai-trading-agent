"""Exercise chat effects with scripted tool calls and no manual start/save step."""

import json

import pytest

from app import worker
from app.automation import signals
from app.market import market_data
from tests.support.models import bars, call, feed, plan
from tests.support.readings import from_action, from_news, from_plan, read
from tests.support.workspace import P, model, op, post, prepare, wait_for_job


@pytest.mark.parametrize(
    ("question", "action"),
    [
        (
            "ETH 跌到 1900 美元只提醒我，不要买。",
            dict(kind="alert", symbol="ETH", direction="below", threshold=1900),
        ),
        (
            "每小时从 Hacker News 检索 NVDA 并发给我。",
            dict(kind="task", source="Hacker News", query="NVDA", interval=3600),
        ),
    ],
    ids=["price-alert", "scheduled-search"],
)
def test_plain_signal_runs_from_chat(
    clients, signed_exchange, monkeypatch, question, action
):
    a, b = clients
    news = dict(title="NVDA update", url="https://example.org/fixture")
    monkeypatch.setattr(signals, "quote", lambda symbol: ("1899", "fixture"))
    monkeypatch.setattr(signals, "headlines", lambda *args: [news])
    reading = from_action if action["kind"] == "alert" else from_news
    read(monkeypatch, reading(question, action))
    model(monkeypatch, prepare(**action), "好的。")
    reply = post(a, "chat", session_id="signals", question=question)
    assert not reply["approval"]
    (card,) = reply["actions"]
    (row,) = op(a)["items"]
    assert card["id"] == row["id"] and row["session_id"] == "signals"
    assert card["kind"] == row["kind"] == action["kind"]
    assert (card["state"], row["state"]) == ("active", "active")
    assert card["revision"] == row["revision"]
    for key, value in action.items():
        if key != "kind":
            assert row["spec"][key] == value
    assert not row["spec"].get("side") and not row["spec"].get("usd")
    pause = dict(action="pause", revision=card["revision"], id=card["id"])
    assert b.post(P + "command", json=pause).status_code == 404
    wait_for_job(worker.once)
    assert not worker.once()
    snapshot = op(a)
    (job,) = snapshot["items"]
    assert job["state"] == "active" and job["id"] == card["id"]
    if job["kind"] == "alert":
        assert job["result"]["hit"] and job["result"]["price"] == "1899"
    else:
        assert job["result"]["newCount"] == 1 and job["result"]["items"] == [news]
    assert snapshot["unread"] == 1 and not snapshot["trades"]
    assert not op(b)["items"] and not op(b)["unread"] and not signed_exchange[-1]


def test_missing_threshold_cannot_start_a_signal(clients, monkeypatch):
    a, _ = clients
    incomplete = prepare(kind="alert", symbol="ETH", direction="below")
    seen = model(monkeypatch, incomplete, "跌到什么价格时提醒？")
    reply = post(a, "chat", session_id="ask", question="ETH 跌了就提醒我。")
    assert len(seen) == 2 and not reply["actions"] and not reply["approval"]
    assert not op(a)["items"] and not op(a)["trades"]


def test_order_stays_pending_then_changes_to_alert_only(
    clients, signed_exchange, monkeypatch
):
    a, b = clients
    monkeypatch.setattr(signals, "quote", lambda symbol: ("1899", "fixture"))
    rule = dict(kind="alert", symbol="ETH", direction="below", threshold=1900)
    order = dict(rule, side="buy", usd=20, lasts="24h")
    ask = "24 小时内 ETH 跌到 1900 买 20 美元"
    change = "取消买单，改成 ETH 跌到 1900 只提醒"
    # The change turns the waiting order into an alert, restating its terms.
    notice = dict(
        act="update",
        task="alert",
        terms=dict(
            symbols=[dict(ticker="ETH", quote="ETH")],
            trigger=dict(
                price=1900,
                direction="below",
                direction_quote="跌到 1900",
                quote="跌到 1900",
            ),
        ),
    )
    read(monkeypatch, from_action(ask, order), notice)
    model(monkeypatch, prepare(**order), "收到。")
    first = post(a, "chat", session_id="edit", question=ask)
    (pending,) = first["actions"]
    assert pending["state"] == "draft" and pending["id"] == first["approval"]["id"]
    decision = dict(run=first["approval"]["run"], approve=True)
    assert b.post(P + "chat/approve", json=decision).status_code == 404
    assert not worker.once() and not signed_exchange[-1]

    # The order's 24-hour window carries into the alert it becomes.
    model(monkeypatch, prepare(**rule, lasts="24h"), "好的。")
    reply = post(a, "chat", session_id="edit", question=change)
    assert not reply["approval"]
    (alert,) = reply["actions"]
    assert a.post(P + "chat/approve", json=decision).status_code == 409
    items = {item["id"]: item for item in op(a)["items"]}
    assert items[pending["id"]]["state"] == "cancelled"
    assert items[alert["id"]]["state"] == alert["state"] == "active"
    wait_for_job(worker.once)
    assert not worker.once()
    snapshot = op(a)
    assert (
        snapshot["unread"] == 1 and not snapshot["trades"] and not signed_exchange[-1]
    )


def test_declining_order_does_not_stop_independent_search(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    task = prepare(kind="task", source="Hacker News", query="AI", interval=3600)
    order = prepare(kind="order", symbol="ETH", side="buy", usd=20)
    monkeypatch.setattr(signals, "headlines", lambda *args: [])
    question = "每小时在 Hacker News 检索 AI，另外现在买 20 美元 ETH。"
    # The scheduled search, and the immediate order as a separate request.
    search = dict(kind="task", source="Hacker News", query="AI", interval=3600)
    read(monkeypatch, from_news(question, search) | {"also": ["trade"]})
    model(monkeypatch, task, order, "收到。")
    reply = post(a, "chat", session_id="mixed", question=question)
    approval = reply["approval"]
    (trade,) = op(a)["trades"]
    assert trade["id"] == approval["id"] and trade["state"] == "review"
    assert not signed_exchange[-1]
    post(a, "chat/approve", run=approval["run"], approve=False)
    assert op(a)["trades"][0]["state"] == "rejected"
    (task_card,) = [c for c in reply["actions"] if c["kind"] == "task"]
    (job,) = op(a)["items"]
    assert job["id"] == task_card["id"]
    assert job["state"] == task_card["state"] == "active"
    wait_for_job(worker.once)
    assert not worker.once()
    assert op(a)["items"][0]["result"]["newCount"] == 0 and not signed_exchange[-1]


def test_strategy_runs_without_posting_to_runs(clients, signed_exchange, monkeypatch):
    a, b = clients
    monkeypatch.setattr(market_data, "series", feed(bars))
    model(monkeypatch, call("propose_strategy", plan=plan().model_dump()), "好的。")
    question = (
        "回测 GOOGL 近 45 天较前收跌 3% 买 100 美元，持有 2 个交易日，本金 1000 美元。"
    )
    read(monkeypatch, from_plan(question, plan()))
    reply = post(a, "chat", session_id="research", question=question)
    assert reply["id"] and not reply["approval"]
    path = P + "runs/" + reply["id"]
    assert a.get(path).json()["status"] == "Running"
    assert b.get(path).status_code == 404
    wait_for_job(worker.once)
    assert not worker.once()
    run = a.get(path).json()
    assert run["status"] == "Completed"
    assert run["result"]["fills"][0] == dict(day=7, price=95, amount=100)
    assert not op(a)["items"] and not op(a)["trades"] and not signed_exchange[-1]


def test_explicit_preference_is_saved_recalled_and_revocable(clients, monkeypatch):
    a, b = clients
    preference = dict(kind="preference", body="研究报告先讲风险，再讲收益。")
    model(monkeypatch, call("suggest_memory", suggestion=preference), "好的。")
    reply = post(
        a,
        "chat",
        session_id="save",
        question="请长期记住我的偏好：" + preference["body"],
    )
    saved = reply.get("memorySaved")
    matches = post(a, "memories/search", query="风险")
    assert (bool(saved), len(matches)) == (True, 1)
    assert not reply["approval"]
    assert saved["kind"] == preference["kind"] and saved["body"] == preference["body"]
    ref = dict(id=saved["id"], version=saved["version"])
    assert ref["version"] == 1
    (entry,) = matches
    assert entry["enabled"] and entry["source"] == "chat"
    assert all(entry[k] == v for k, v in (preference | ref).items())
    assert b.get(P + "memories/" + ref["id"]).status_code == 404
    assert post(b, "memories/delete", **ref) == {"deleted": False}

    def recall(client, session):
        seen = model(monkeypatch, "好的。")
        answer = post(client, "chat", session_id=session, question="报告先讲什么？")
        context = json.loads(seen[0][0].parts[0].content)["context"]
        return answer["recall"], context["memories"]

    assert recall(a, "new") == ([ref | {"kind": "preference"}], [preference])
    assert recall(b, "new") == ([], [])
    conflict = a.post(P + "memories/delete", json=ref | {"version": ref["version"] + 1})
    assert conflict.status_code == 409
    assert post(a, "memories/delete", **ref) == {"deleted": True}
    assert post(a, "memories/delete", **ref) == {"deleted": False}
    assert recall(a, "after-delete") == ([], [])


@pytest.mark.parametrize(
    "question",
    ["只在这次报告里先讲风险，不要长期记住。", "为什么上次报告先讲风险？"],
    ids=["temporary-opt-out", "read-only-followup"],
)
def test_model_suggestion_alone_does_not_grant_memory_consent(
    clients, monkeypatch, question
):
    a, _ = clients
    suggestion = dict(kind="preference", body="研究报告先讲风险。")
    model(monkeypatch, call("suggest_memory", suggestion=suggestion), "好的。")
    reply = post(a, "chat", session_id="temporary", question=question)
    assert not reply.get("memorySaved")
    assert post(a, "memories/search", query="") == []
