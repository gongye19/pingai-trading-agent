"""Board and chat publication from a worker-computed, account-owned experiment."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

import pytest
from test_operations_db import P, command, model, op, post, prepare
from test_research import bars, call, feed, plan

from app import market_data, work, worker


def experiment(client, monkeypatch, symbol="ETH", pct=3):
    spec = plan(name=f"{symbol} dip", symbol=symbol, pct=pct, condition=f"Down {pct}%")
    monkeypatch.setattr(market_data, "series", feed(bars))
    model(monkeypatch, call("propose_strategy", plan=spec.model_dump()), "回测中。")
    reply = post(
        client,
        "chat",
        session_id="research",
        question=f"回测 {symbol} 45天较前收跌{pct}%买100美元，持有2天，本金1000美元。",
    )
    key = reply["id"]
    assert key and not reply["approval"]
    assert worker.once()
    run = client.get(P + "runs/" + key).json()
    assert run["status"] == "Completed"
    # At 5% only the last close triggers. No next open exists to fill it.
    assert run["result"]["pending"]
    assert bool(run["result"]["fills"]) == (pct == 3)
    return dict(kind="publish", target=key, capital=500, usd=25)


def start(card):
    return dict(id=card["id"], revision=card["revision"], action="start")


def test_only_experiments_with_fills_can_be_published(clients, monkeypatch):
    a, _ = clients
    empty = experiment(a, monkeypatch, pct=5)
    owner = UUID(post(a, "identity")["id"])
    draft = work.add(owner, "experiment", plan().model_dump(), "research")
    assert a.get(P + "runs/" + str(draft["id"])).json()["status"] == "Draft"
    idea = dict(
        title="ETH",
        hypothesis="ETH 涨幅超过 BTC",
        symbols=["BTC", "ETH"],
        days=45,
        method="比较涨幅",
    )
    model(monkeypatch, call("validate_idea", idea=idea), "研究中。")
    reply = post(a, "chat", question="比较 ETH 和 BTC 的45天涨幅", session_id="idea")
    (research,) = reply["actions"]
    assert research["kind"] == "idea"
    monkeypatch.setattr(
        worker.ideas, "run", lambda job: ({"verdict": "supported"}, "done", {})
    )
    assert worker.once(True)
    for key in (empty["target"], str(draft["id"]), research["id"]):
        assert a.post(P + "prepare", json=empty | dict(target=key)).status_code == 409
    (only,) = op(a)["items"]
    assert only["id"] == research["id"] and only["state"] == "completed"
    assert not op(a)["trades"]


def test_concurrent_board_preview_then_single_confirmation(clients, monkeypatch):
    a, b = clients
    action = experiment(a, monkeypatch)
    source = P + "runs/" + action["target"]
    original = a.get(source).json()
    assert b.post(P + "prepare", json=action).status_code == 404
    assert a.post(P + "prepare", json=action | dict(target=None)).status_code == 409
    assert a.post(P + "prepare", json=action | dict(usd=None)).status_code == 422
    assert not op(a)["items"]
    gate = Barrier(4, timeout=10)

    def race(path, payload):
        def send(_):
            gate.wait()
            return a.post(P + path, json=payload)

        with ThreadPoolExecutor(4) as pool:
            return list(pool.map(send, range(4)))

    previews = race("prepare", action)
    assert all(r.is_success for r in previews)
    card = previews[0].json()
    assert card["state"] == "draft" and card["source_id"] == action["target"]
    assert (card["spec"]["capital"], card["spec"]["amount"]) == (500, 25)
    assert all(start(r.json()) == start(card) for r in previews)
    assert not worker.once()
    assert b.post(P + "command", json=start(card)).status_code == 404
    incomplete = dict(id=card["id"], action="start")
    assert a.post(P + "command", json=incomplete).status_code == 422
    assert a.post(P + "prepare", json=action | dict(usd=501)).status_code == 422
    assert not worker.once()
    confirmations = race("command", start(card))
    assert sorted(r.status_code for r in confirmations) == [200, 409, 409, 409]
    snapshot = op(a)
    (item,) = snapshot["items"]
    assert item["id"] == card["id"] and item["state"] == "active"
    assert not item["result"].get("lots") and not snapshot["trades"]
    assert a.get(source).json() == original and not op(b)["items"]


@pytest.mark.parametrize("cancel_in", ["chat", "board"])
def test_cancel_preview_retires_approval_but_allows_fresh_review(
    clients, monkeypatch, cancel_in
):
    a, b = clients
    action = experiment(a, monkeypatch)
    model(monkeypatch, prepare(**action), "收到。")
    reply = post(
        a, "chat", question="发布这个策略，本金500，每笔25美元。", session_id="research"
    )
    (draft,) = reply["actions"]
    approval = dict(run=reply["approval"]["run"], approve=True)
    assert b.post(P + "chat/approve", json=approval).status_code == 404
    if cancel_in == "chat":
        post(a, "chat/approve", run=approval["run"], approve=False)
    else:
        command(a, draft, "cancel")
    assert a.post(P + "chat/approve", json=approval).status_code == 409
    assert a.post(P + "command", json=start(draft)).status_code == 409
    assert not worker.once() and not op(a)["trades"]
    # No instance was ever launched. A later explicit request needs a new review.
    fresh = post(a, "prepare", **action)
    assert fresh["state"] == "draft" and start(fresh) != start(draft)
    assert a.post(P + "command", json=start(draft)).status_code == 409
    assert not worker.once()
    assert command(a, fresh)["state"] == "active"
