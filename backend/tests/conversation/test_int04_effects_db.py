"""INT-04. HTTP effects of scripted proposals, independent of language accuracy."""

from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
from threading import Barrier

import pytest

from app.conversation import intent
from tests.support.http import stream
from tests.support.publishing import experiment
from tests.support.streaming import streamed, tool
from tests.support.workspace import P, model, op, post, prepare

SIGNAL = dict(
    kind="alert",
    symbol="ETH",
    threshold=2,
    basis="utc_open",
    direction="below",
    interval=300,
    lasts="today",
)
TRACK = SIGNAL | dict(side="buy", usd=25)
REQUEST = (
    "今天 ETH 相对 UTC 开盘跌 2% 时买入 25 美元 ETH，每五分钟检查一次，只触发一次。"
)


def daily_move(monkeypatch, *, trade=True):
    """On S2 supply the interpreter separately from the proposed action."""
    if find_spec("tests.support.readings") is None:
        return
    from tests.support import readings

    if not hasattr(readings, "from_action"):
        return
    terms = dict(
        symbols=[dict(ticker="ETH", quote="ETH")],
        trigger=dict(price=2, basis="utc_open", direction="below", quote="2%"),
        lasts=dict(period="today", quote="今天" if trade else "today"),
        cadence=dict(seconds=300, quote="五分钟" if trade else "5 minutes"),
    )
    if hasattr(readings, "from_news"):
        terms["trigger"]["direction_quote"] = "跌" if trade else "drops"
    if trade:
        terms.update(
            amount=dict(value=25, unit="usd", quote="25 美元"),
            trade=dict(side="buy", quote="买入"),
        )
    follow = (
        dict(act="cancel", task="tracking") if trade else dict(act="other", task="none")
    )
    if not trade and hasattr(readings.interpreter, "Control"):
        follow = dict(
            act="new",
            task="control",
            terms=dict(
                symbols=[dict(ticker="ETH", quote="ETH")],
                control=dict(op="pause", quote="暂停 ETH 提醒"),
            ),
        )
    readings.read(
        monkeypatch,
        dict(act="new", task="tracking" if trade else "alert", terms=terms),
        follow,
    )


def review(client, monkeypatch):
    daily_move(monkeypatch)
    model(monkeypatch, "unused")
    streamed(
        monkeypatch,
        ["已成", "交。", tool("prepare_action", action=TRACK)],
        ["已买入。"],
    )
    events = stream(client, "chat", session_id="desk", question=REQUEST)
    assert events[-1]["type"] == "done"
    reply = events[-1]["reply"]
    visible = "".join(e.get("text", "") for e in events)
    assert (
        visible == reply["answer"]
        and "已成交" not in visible
        and "已买入" not in visible
    )
    (item,) = op(client)["items"]
    assert item["state"] == "draft" and item["id"] == reply["approval"]["id"]
    assert all(item["spec"].get(k) == v for k, v in TRACK.items() if k != "kind")
    return dict(run=reply["approval"]["run"], approve=True)


@pytest.mark.parametrize("decision_type", ["decline", "change", "concurrent"])
def test_track_decision_once(clients, signed_exchange, monkeypatch, decision_type):
    a, b = clients
    decision = review(a, monkeypatch)
    assert not signed_exchange[-1]
    route = P + "chat/approve"
    assert b.post(route, json=decision).status_code == 404
    if decision_type == "decline":
        post(a, "chat/approve", **(decision | dict(approve=False)))
    elif decision_type == "change":
        model(monkeypatch, "取消之前的请求。")
        post(a, "chat", session_id="desk", question="等下，这单作废，别买。")
    else:
        barrier = Barrier(2)

        def confirm():
            barrier.wait(timeout=5)
            return a.post(route, json=decision).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(confirm) for _ in range(2)]
            codes = sorted(job.result(timeout=15) for job in jobs)
        assert codes in ([200, 409], [200, 429])
    assert a.post(route, json=decision).status_code == 409
    active = [x for x in op(a)["items"] if x["state"] == "active"]
    assert len(active) == int(decision_type == "concurrent")
    assert not op(b)["items"] and not op(a)["trades"] and not signed_exchange[-1]


@pytest.mark.parametrize("timeout", [True, False])
def test_unconfirmed_proposal_cannot_become_a_receipt(
    clients, signed_exchange, monkeypatch, timeout
):
    daily_move(monkeypatch)
    checked = []

    async def judge(question, earlier, proposal):
        checked.append(proposal)
        if timeout:
            raise TimeoutError
        return False

    monkeypatch.setattr(intent, "judge", judge)
    model(monkeypatch, "unused")
    streamed(
        monkeypatch,
        [tool("prepare_action", action=TRACK)],
        ["[[answer]]\n已", "成交。"],
    )
    events = stream(clients[0], "chat", question=REQUEST, session_id="refused")
    assert checked and events[-1]["type"] == "done"
    reply = events[-1]["reply"]
    assert "已成交" not in "".join(e.get("text", "") for e in events) + reply["answer"]
    assert not reply["approval"] and not reply["actions"]
    state = op(clients[0])
    assert not state["items"] and not state["trades"] and not signed_exchange[-1]


def test_notice_and_reviewed_control(clients, signed_exchange, monkeypatch):
    a, b = clients
    daily_move(monkeypatch, trade=False)
    model(monkeypatch, prepare(**SIGNAL), "Monitoring.")
    notice = post(
        a,
        "chat",
        session_id="watch",
        question="Ping me if ETH drops 2% today from the UTC open, "
        "check every 5 minutes. No trades.",
    )
    (item,) = op(a)["items"]
    assert not notice["approval"] and item["state"] == "active"
    assert not item["spec"].get("side") and item["spec"]["basis"] == "utc_open"
    model(monkeypatch, prepare(kind="pause", target=item["id"]), "Please review.")
    change = post(a, "chat", session_id="watch", question="暂停 ETH 提醒")
    (card,) = change["actions"]
    assert card["operation"] == "pause" and card["id"] == item["id"]
    assert op(a)["items"][0]["state"] == "active"
    action = dict(id=card["id"], revision=card["revision"], action="pause")
    assert b.post(P + "command", json=action).status_code == 404
    assert post(a, "command", **action)["state"] == "paused"
    assert a.post(P + "command", json=action).status_code == 409
    assert not op(b)["items"] and not op(a)["trades"] and not signed_exchange[-1]


@pytest.mark.parametrize("revise", [True, False])
def test_completed_experiment_to_one_reviewed_strategy(
    clients, signed_exchange, monkeypatch, revise
):
    a, b = clients
    action = experiment(a, monkeypatch)
    assert b.get(P + "runs/" + action["target"]).status_code == 404
    assert not op(a)["trades"]
    model(monkeypatch, prepare(**action), "Review requested.")
    reply = post(
        a,
        "chat",
        session_id="research",
        question="Publish my ETH backtest to Testnet. $500 budget, $25 per entry.",
    )
    approval = reply["approval"]
    assert approval["kind"] == "strategy"
    body = dict(run=approval["run"], approve=True)
    assert b.post(P + "chat/approve", json=body).status_code == 404
    (draft,) = [x for x in op(a)["items"] if x["kind"] == "strategy"]
    assert draft["id"] == approval["id"] and draft["state"] == "draft"
    assert draft["spec"]["executionMode"] == "testnet" and draft["spec"]["amount"] == 25
    if revise:
        edited = post(a, "prepare", **(action | dict(usd=15)))
        assert edited["revision"] > draft["revision"]
    else:
        post(a, "chat/approve", **body)
    assert a.post(P + "chat/approve", json=body).status_code == 409
    (latest,) = [x for x in op(a)["items"] if x["kind"] == "strategy"]
    assert latest["state"] == ("draft" if revise else "active")
    assert latest["spec"]["amount"] == (15 if revise else 25)
    assert not op(b)["items"] and not op(a)["trades"] and not signed_exchange[-1]
