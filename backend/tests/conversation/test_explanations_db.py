"""Inspect evidence seen by the scripted agent, independent of generated prose."""

import json
from datetime import UTC, datetime, timedelta

from app import worker
from app.automation import signals, work
from tests.support.readings import read
from tests.support.workspace import force_due, model, op, post, prepare, wait_for_job

ETH = [dict(ticker="ETH", quote="ETH")]


def context(seen):
    return json.loads(seen[0][0].parts[0].content)["context"]


def test_original_advice_and_missing_evidence(clients, monkeypatch):
    a, b = clients
    turn = dict(
        question="要不要加仓",
        answer="波动较高，建议等待",
        evidence="原始来源 A",
        model="test",
    )
    chat = dict(id="why", title="ETH", scope=dict(entry="workspace"), turns=[turn])
    post(a, "sessions", version=0, sessions=[chat], trials=[])
    for client, session in ((a, "why"), (b, "why"), (a, "other")):
        seen = model(monkeypatch, "无交易记录")
        answer = post(client, "chat", session_id=session, question="为什么这样建议？")
        data = context(seen)
        assert answer["evidence"] == data["decisionRecords"] == []
        if client is a and session == "why":
            (advice,) = data["priorAdvice"]
            assert advice["sourceLabel"] == turn["evidence"]
            assert advice["answer"] == turn["answer"]
        else:
            assert "priorAdvice" not in data


def test_followup_never_replaces_observations_with_current_price(clients, monkeypatch):
    a, b = clients
    alert = prepare(kind="alert", symbol="ETH", direction="below", threshold=1900)
    model(monkeypatch, alert, "核对提醒")
    # The coin is named: a reading keeps only what the user wrote (INT-02 S2).
    trigger = dict(
        price=1900, direction="below", direction_quote="低于1900", quote="低于1900"
    )
    read(
        monkeypatch,
        dict(act="new", task="alert", terms=dict(symbols=ETH, trigger=trigger)),
    )
    (draft,) = post(a, "chat", session_id="s", question="ETH 低于1900提醒")["actions"]
    job = draft
    assert job["state"] == "active"
    monkeypatch.setattr(signals, "quote", lambda s: ("2000", "fixture"))
    wait_for_job(worker.once)
    monkeypatch.setattr(signals, "quote", lambda s: ("1700", "later"))
    order = prepare(kind="order", symbol="ETH", side="buy", usd=20)
    seen = model(monkeypatch, order, "未触发")
    reply = post(a, "chat", session_id="s", question="为什么没买？")
    (record,) = context(seen)["decisionRecords"]
    (sample,) = record["samples"]
    assert sample["latest"] == dict(hit=False, price="2000", source="fixture")
    assert sample["revision"] == job["revision"] and sample["hits"] == 0
    assert record["rule"]["threshold"] == 1900
    assert reply["evidence"][0]["id"] == job["id"]
    # A why-question is offered nothing that writes.
    assert "prepare_action" not in seen.offered[0] and reply["answer"] == "未触发"
    assert not reply["approval"] and not op(a)["trades"]
    assert not op(a)["items"][0]["result"].get("observations")

    def unavailable(s):
        raise ValueError()

    monkeypatch.setattr(signals, "quote", unavailable)
    force_due()
    wait_for_job(worker.once)
    seen = model(monkeypatch, "行情读取失败")
    post(a, "chat", session_id="s", question="why didn't it trigger?")
    (sample,) = context(seen)["decisionRecords"][0]["samples"]
    assert sample["errors"] == sample["successful"] == 1
    assert sample["latest"]["error"] and "hit" not in sample["latest"]
    for client, session in ((a, "other"), (b, "s")):
        assert not post(client, "chat", session_id=session, question="为何没买")[
            "evidence"
        ]


def test_approval_trigger_and_uncertain_receipt(clients, signed_exchange, monkeypatch):
    a, _ = clients
    action = prepare(
        kind="alert",
        symbol="ETH",
        direction="above",
        threshold=1900,
        side="buy",
        usd=20,
        lasts="today",
    )
    model(monkeypatch, action, "已批准")
    # Every term in the user's words; the Testnet mid is below the level, so the
    # rise is not met yet when the review is made (INT-02 S2).
    question = "ETH 涨到 1900 时买入 20 美元，今天有效"
    terms = dict(
        symbols=ETH,
        trigger=dict(
            price=1900,
            direction="above",
            direction_quote="涨到 1900",
            quote="涨到 1900",
        ),
        trade=dict(side="buy", quote="买入"),
        amount=dict(value=20, unit="usd", quote="20 美元"),
        lasts=dict(period="today", quote="今天有效"),
    )
    read(monkeypatch, dict(act="new", task="tracking", terms=terms))
    mids = signed_exchange[2]["allMids"]
    mids["ETH"], mid = "1800", mids["ETH"]
    approval = post(a, "chat", session_id="s", question=question)["approval"]
    mids["ETH"] = mid
    (item,) = post(a, "chat/approve", run=approval["run"], approve=True)["evidence"]
    assert item["state"] == "active" and item["id"] == approval["id"]
    monkeypatch.setattr(signals, "quote", lambda s: ("2000", "fixture"))
    wait_for_job(worker.once)
    seen = model(monkeypatch, "尚未核实")
    reply = post(a, "chat", session_id="s", question="这笔成交依据是什么？")
    rows = {r["kind"]: r for r in context(seen)["decisionRecords"]}
    assert rows["trade"]["trigger"] == "alert:" + rows["alert"]["id"]
    assert rows["alert"]["samples"][0]["hits"] == 1
    assert rows["trade"]["state"] == "unknown"
    assert signed_exchange[0] not in json.dumps(rows)
    assert len(reply["evidence"]) == 2 and len(signed_exchange[-1]) == 1


def test_observations_keep_previous_day_and_bound_history():
    job = dict(result={}, revision=2)
    now = datetime.now(UTC)
    for i in range(10):
        job["result"]["observations"] = work.observations(
            job, dict(price=str(i), hit=i == 8), now + timedelta(days=i), None
        )
    days = job["result"]["observations"]
    assert len(days) == 7 and days[-2]["hits"] == 1 and days[-1]["hits"] == 0
