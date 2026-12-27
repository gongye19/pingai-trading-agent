"""Exercise the published rule, forward ledger and SDK using only fixed inputs."""

import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from eth_account import Account

from app import worker
from app.automation import strategies, work
from app.market import market_data, markets
from tests.support.models import bars, feed
from tests.support.publishing import experiment, start
from tests.support.workspace import P, command, model, op, post, prepare, wait_for_job


def publish(client, monkeypatch, *, usd=25):
    action = experiment(client, monkeypatch) | dict(usd=usd)
    draft = post(client, "prepare", **action)
    assert draft["state"] == "draft" and not worker.once()

    # Approve before yesterday's close. Only the final bar falls in the live window.
    yesterday = datetime.now(UTC) - timedelta(days=1)

    class AtStart(datetime):
        @classmethod
        def now(cls, tz):
            return yesterday.astimezone(tz)

    with monkeypatch.context() as clock:
        clock.setattr(work, "datetime", AtStart)
        active = command(client, draft)
    assert active["state"] == "active" and active["spec"] == draft["spec"]
    sample = bars()
    delta = yesterday.date() - sample[-1].day
    series = [replace(b, day=b.day + delta) for b in sample]
    monkeypatch.setattr(market_data, "series", feed(series))
    return active


def rounding_failures(snapshot, strategy_id):
    for event in snapshot["events"]:
        if event["ref"] != strategy_id:
            continue
        reason = f"{event['title']} {event['detail']}"
        if re.search(r"round|取整", reason, re.I) and re.search(
            r"(?<!\d)10(?!\d)", reason
        ):
            yield event


@pytest.mark.parametrize(("usd", "size"), [(25, "0.0124"), (10.05, "0.005")])
def test_board_strategy_places_one_order_per_new_close(
    clients, signed_exchange, monkeypatch, usd, size
):
    a, b = clients
    _, _, info, submitted = signed_exchange
    fill = dict(oid=601, avgPx="2000", totalSz=size)
    info["replies"] = {
        "order": {
            "status": "ok",
            "response": {"data": {"statuses": [{"filled": fill}]}},
        }
    }
    active = publish(a, monkeypatch, usd=usd)
    assert active["spec"]["executionMode"] == "testnet" and not submitted
    wait_for_job(worker.once)
    command(a, active, "run")
    wait_for_job(worker.once)
    data = op(a)
    (item,) = data["items"]
    assert item["result"]["canEnter"] and not item["result"]["changes"]
    assert Decimal(item["testnet"]["quantity"]) == Decimal(fill["totalSz"])
    (trade,) = data["trades"]
    assert trade["state"] == "filled" and trade["strategy"] == active["id"]
    assert trade["result"] == fill
    (order,) = submitted
    (buy,) = order["orders"]
    assert buy["b"] and Decimal(buy["s"]) == Decimal(size)
    assert Decimal(buy["p"]) == 2010 and not op(b)["trades"]
    assert not list(rounding_failures(data, active["id"]))


def test_rounded_order_below_minimum_reports_one_failure_per_signal(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    _, _, info, submitted = signed_exchange
    # ETH mid 2000, protected price 2010. Four decimals leave 0.0049 ETH
    # worth 9.849 USD. The amount passed review but the order cannot be sent.
    assert info["allMids"]["ETH"] == "2000"
    active = publish(a, monkeypatch, usd=10)
    assert active["spec"]["executionMode"] == "testnet"

    def check_close():
        wait_for_job(worker.once)
        snapshot = op(a)
        (item,) = snapshot["items"]
        assert item["result"]["canEnter"] and not submitted
        assert all(t["state"] == "rejected" for t in snapshot["trades"])
        return item["result"]["last"], list(rounding_failures(snapshot, active["id"]))

    day, first = check_close()
    if first:
        post(a, "read", id=first[0]["id"])
    command(a, active, "run")
    same_day, again = check_close()
    assert same_day == day
    assert (len(first), len(again)) == (1, 1)
    assert again[0]["id"] == first[0]["id"] and not again[0]["unread"]


@pytest.mark.parametrize("usd", [1, 9.99])
def test_testnet_publish_reports_minimum_before_activation(
    clients, signed_exchange, monkeypatch, usd
):
    a, _ = clients
    action = experiment(a, monkeypatch)
    response = a.post(P + "prepare", json=action | dict(usd=usd))
    if response.is_success:
        draft = response.json()
        assert draft["state"] == "draft" and draft["spec"]["executionMode"] == "testnet"
        response = a.post(P + "command", json=start(draft))
    assert response.status_code in (400, 409, 422), response.text
    # The refusal must tell the user the USD floor, not just report invalid input.
    assert re.search(r"(?<!\d)10(?!\d)", response.json()["detail"])
    snapshot = op(a)
    assert not any(item["state"] == "active" for item in snapshot["items"])
    assert not worker.once() and not snapshot["trades"] and not signed_exchange[-1]


def test_simulation_rejects_strategy_order_even_after_listing(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    eth = next(r for r in markets.directory() if r["coin"] == "ETH")
    eth["isolatedOnly"] = True
    active = publish(a, monkeypatch)
    assert active["spec"]["executionMode"] == "simulation"
    eth["isolatedOnly"] = False
    wait_for_job(worker.once)
    (item,) = op(a)["items"]
    assert item["result"]["canEnter"] and item["testnet"] is None
    order = dict(kind="order", symbol="ETH", strategy=item["id"], usd=25, side="buy")
    assert a.post(P + "prepare", json=order).status_code == 409
    assert not op(a)["trades"] and not signed_exchange[-1]


def replace_account(client, signed_exchange):
    original, cfg, info, _ = signed_exchange
    assert op(client)["address"] == original
    post(client, "wallet", address=None)
    # A second valid signer is not permission to move a published rule to it.
    other = "0x" + "2" * 40
    post(client, "wallet", address=other)
    cfg["agentKey"] = Account.create().key
    info["userRole"]["data"]["user"] = other
    snapshot = op(client)
    assert snapshot["address"] == other and snapshot["signing"]


@pytest.mark.parametrize("via", ["board", "chat"])
def test_switch_after_preview_invalidates_start(
    clients, signed_exchange, monkeypatch, via
):
    a, _ = clients
    action = experiment(a, monkeypatch)
    if via == "chat":
        model(monkeypatch, prepare(**action), "收到。")
        reply = post(
            a, "chat", question="发布，本金500美元，每笔25美元。", session_id="research"
        )
        (draft,) = reply["actions"]
    else:
        draft = post(a, "prepare", **action)
    assert draft["state"] == "draft" and draft["spec"]["executionMode"] == "testnet"
    replace_account(a, signed_exchange)
    if via == "chat":
        decision = dict(run=reply["approval"]["run"], approve=True)
        # A rejected tool call can also be explained in a normal chat response.
        assert a.post(P + "chat/approve", json=decision).status_code in (200, 409)
    else:
        assert a.post(P + "command", json=start(draft)).status_code == 409
    assert not any(row["state"] == "active" for row in op(a)["items"])
    assert not worker.once() and not op(a)["trades"] and not signed_exchange[-1]

    fresh = post(a, "prepare", **action)
    assert fresh["state"] == "draft" and start(fresh) != start(draft)
    assert a.post(P + "command", json=start(draft)).status_code == 409
    assert command(a, fresh)["state"] == "active"


def test_replacing_the_signing_account_requires_a_new_strategy_review(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    active = publish(a, monkeypatch)
    assert active["spec"]["executionMode"] == "testnet"
    replace_account(a, signed_exchange)
    worker.once()  # Revocation may also have paused the strategy.
    assert not signed_exchange[-1] and not op(a)["trades"]


@pytest.mark.parametrize("refusal", ["role", "cap"])
def test_strategy_rechecks_signer_and_order_cap_at_execution(
    clients, signed_exchange, monkeypatch, refusal
):
    a, _ = clients
    _, cfg, info, submitted = signed_exchange
    active = publish(a, monkeypatch)
    if refusal == "role":
        info["userRole"] = {"role": "missing"}
    else:
        cfg["maxOrderUsd"] = 20
    wait_for_job(worker.once)
    (trade,) = op(a)["trades"]
    assert trade["strategy"] == active["id"] and trade["state"] == "rejected"
    assert trade["result"]["reason"] and not submitted


@pytest.mark.parametrize("loss", ["address", "signing"])
def test_missing_authority_and_resume_do_not_backfill_entries(
    clients, signed_exchange, monkeypatch, loss
):
    a, _ = clients
    address, cfg, _, submitted = signed_exchange
    active = publish(a, monkeypatch)
    key = cfg["agentKey"]
    if loss == "address":
        post(a, "wallet", address=None)
    else:
        cfg.clear()
    wait_for_job(worker.once)
    data = op(a)
    (item,) = data["items"]
    assert not data["signing"] and not data["trades"] and not submitted
    assert item["result"]["canEnter"] and not item["error"]
    paused = command(a, active, "pause")
    assert paused["state"] == "paused" and not worker.once()
    if loss == "address":
        post(a, "wallet", address=address)
    else:
        cfg["agentKey"] = key
    assert op(a)["signing"]
    resumed = command(a, paused, "resume")
    assert not resumed["result"]["pending"] and not resumed["result"]["canEnter"]
    wait_for_job(worker.once)
    assert not op(a)["trades"] and not submitted


@pytest.mark.parametrize("action", ["pause", "cancel"])
def test_revocation_during_evaluation_discards_the_signal(
    clients, signed_exchange, monkeypatch, action
):
    a, b = clients
    active = publish(a, monkeypatch)
    request = dict(id=active["id"], revision=active["revision"], action=action)
    assert b.post(P + "command", json=request).status_code == 404
    evaluate = strategies.evaluate
    stopped = []

    def revoke(job):
        outcome = evaluate(job)
        if outcome[0]["canEnter"]:
            stopped.append(command(a, active, action))
        return outcome

    monkeypatch.setattr(strategies, "evaluate", revoke)
    wait_for_job(worker.once)
    (receipt,) = stopped
    data = op(a)
    (item,) = data["items"]
    assert item["state"] == ("paused" if action == "pause" else "cancelled")
    assert item["revision"] == receipt["revision"] and not item["result"]["canEnter"]
    assert not data["trades"] and not signed_exchange[-1] and not worker.once()
    assert a.post(P + "command", json=request).status_code == 409
    if action == "cancel":
        resume = dict(id=item["id"], revision=item["revision"], action="resume")
        assert a.post(P + "command", json=resume).status_code == 409
        source = a.get(P + "runs/" + item["source_id"]).json()
        assert source["status"] == "Completed" and source["result"]["fills"]
