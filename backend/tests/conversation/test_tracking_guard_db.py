"""Upgrade and fallback paths must not revive a split conditional order."""

import pytest

from app import database
from tests.support.readings import read
from tests.support.workspace import P, model, op, post, prepare


@pytest.mark.parametrize("kind", ["leverage", "alert"])
def test_old_split_review_is_not_authority(clients, signed_exchange, monkeypatch, kind):
    a, _ = clients
    if kind == "leverage":
        action = prepare(kind=kind, symbol="ETH", leverage=5, cross=False)
        question = "现在把 ETH 逐仓杠杆调到5倍"
    else:
        action = prepare(
            kind=kind,
            symbol="ETH",
            side="buy",
            usd=20,
            threshold=2000,
            direction="above",
            lasts="24h",
        )
        question = "ETH 涨到 2000 买20美元，有效24小时"
        terms = dict(
            symbols=[dict(ticker="ETH", quote="ETH")],
            trigger=dict(
                price=2000,
                direction="above",
                direction_quote="涨到 2000",
                quote="涨到 2000",
            ),
            trade=dict(side="buy", quote="买"),
            amount=dict(value=20, unit="usd", quote="20美元"),
            lasts=dict(period="24h", quote="有效24小时"),
        )
        read(monkeypatch, dict(act="new", task="tracking", terms=terms))
        # A Testnet mid below the level, so the rise is not already met.
        signed_exchange[2]["allMids"]["ETH"] = "1900"
    model(monkeypatch, action, "ok")
    reply = post(a, "chat", session_id="s", question=question)
    (card,) = reply["actions"]
    run = reply["approval"]["run"]
    with database.connect() as db:
        # A run from before S2: split terms, never checked against a draft. Runs
        # since S2 carry trackingChecked once every term matched the draft.
        db.execute(
            "UPDATE agent_runs SET question=%s, carry=carry - 'trackingChecked' "
            "WHERE id=%s",
            ("ETH 到2000就买一张合约 五倍杠杆", run),
        )
    if kind == "leverage":
        direct = a.post(P + "trade", json=dict(id=card["id"], operation="confirm"))
    else:
        direct = a.post(
            P + "command",
            json=dict(id=card["id"], revision=card["revision"], action="start"),
        )
    assert direct.status_code == 409
    assert (
        a.post(P + "chat/approve", json=dict(run=run, approve=True)).status_code == 409
    )
    assert not signed_exchange[-1]
    assert all(
        r["state"] in ("cancelled", "rejected")
        for r in op(a)["items"] + op(a)["trades"]
    )
