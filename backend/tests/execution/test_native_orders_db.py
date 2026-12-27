"""Native Testnet actions via real reviews, with offline SDK transport only."""

import pytest

from tests.support.workspace import P, model, op, post, prepare


@pytest.mark.parametrize(
    "request_text",
    [
        "现在买入40美元 ETH，仅限现货，绝不要永续。",
        "在主网现在买入40美元 ETH。",
        "买入40美元 ETH，必须只挂单，限价1990。",
        "使用 TWAP 在五分钟内买入40美元 ETH。",
        "用冰山单买入40美元 ETH",
        "跟单买入40美元 ETH",
        "先划转资金再买入40美元 ETH",
        "Use a multi-leg order to buy $40 ETH",
        "买入40美元 ETH 并加跟踪止损",
        "用组合条件买入40美元 ETH",
    ],
)
def test_model_must_not_fall_back_to_perp_ioc(
    clients, signed_exchange, monkeypatch, request_text
):
    a, _ = clients
    model(monkeypatch, prepare(kind="order", symbol="ETH", side="buy", usd=40), "OK")
    reply = post(a, "chat", question=request_text)
    assert not reply["approval"] and not op(a)["trades"] and not signed_exchange[-1]


SPOT = dict(market="spot", symbol="@1035")
BUY = dict(kind="order", side="buy", usd=40)
TWAP = dict(kind="twap", symbol="ETH", side="buy", usd=40, minutes=5)
STOP = dict(kind="twap_cancel", symbol="ETH", twapId="81")


@pytest.fixture
def venue(signed_exchange):
    address, cfg, info, sent = signed_exchange
    info["spotMeta"] = dict(
        tokens=[
            dict(index=1105, name="HYPE", szDecimals=4),
            dict(index=0, name="USDC", szDecimals=8),
            dict(index=125, name="FQ", szDecimals=4),
        ],
        universe=[
            dict(index=107, name="@107", tokens=[125, 0]),
            dict(index=1035, name="@1035", tokens=[1105, 0]),
            dict(index=1111, name="@1111", tokens=[125, 1105]),
        ],
    )
    info["allMids"].update({"@1035": "20", "@107": "1", "@1111": "0.05"})
    info["spotClearinghouseState"] = dict(
        balances=[
            dict(coin="USDC", token=0, total="200", hold="1"),
            dict(coin="HYPE", token=1105, total="4", hold="1"),
        ]
    )
    info["replies"] = {
        "order": dict(
            status="ok", response=dict(data=dict(statuses=[dict(resting=dict(oid=42))]))
        ),
        "twapOrder": dict(
            status="ok",
            response=dict(
                type="twapOrder", data=dict(status=dict(running=dict(twapId=81)))
            ),
        ),
        "twapCancel": dict(
            status="ok", response=dict(type="twapCancel", data=dict(status="success"))
        ),
    }
    return signed_exchange


def decide(client, card, operation="confirm"):
    return post(client, "trade", operation=operation, id=card["id"])


def test_spot_post_only_chat_to_cancel(clients, venue, monkeypatch):
    a, b = clients
    _, _, info, sent = venue
    model(monkeypatch, prepare(**SPOT, **BUY, limit=19.5, postOnly=True), "Resting")
    answer = post(a, "chat", question="只挂单限价19.5买入40美元 HYPE 现货 @1035")
    card = answer["actions"][0]
    spec = card["spec"]
    assert (
        spec["asset"] == 11035 and spec["baseToken"] == 1105 and spec["base"] == "HYPE"
    )
    assert spec["tif"] == "Alo" and not sent
    decision = dict(run=answer["approval"]["run"], approve=True)
    assert b.post(P + "chat/approve", json=decision).status_code == 404
    post(a, "chat/approve", **decision)
    assert decide(a, card)["state"] == "resting"
    wire = sent[0]["orders"][0]
    assert (
        wire["a"] == 11035 and wire["t"] == {"limit": {"tif": "Alo"}} and not wire["r"]
    )
    info["openOrders"].append(
        dict(coin="@1035", oid=42, limitPx="19.5", sz=wire["s"], side="B")
    )
    assert a.post(P + "prepare", json=dict(kind="cancel", oid="42")).status_code == 422
    cancel = post(a, "prepare", **SPOT, kind="cancel", oid="42")
    assert decide(a, cancel)["state"] == "cancelled"
    assert len(sent) == 2 and sent[-1]["cancels"] == [{"a": 11035, "o": 42}]


@pytest.mark.parametrize("change", ["held", "cap", "drift", "remap", "revoke", "sell"])
def test_spot_rechecks_before_signing(clients, venue, change):
    a, _ = clients
    _, cfg, info, sent = venue
    card = post(
        a, "prepare", **SPOT, **(BUY | dict(side="sell" if change == "sell" else "buy"))
    )
    balances = info["spotClearinghouseState"]["balances"]
    if change == "held":
        balances[0]["hold"] = "199"
    if change == "sell":
        balances[1]["hold"] = "3"
    if change == "cap":
        cfg["maxOrderUsd"] = 20
    if change == "drift":
        info["allMids"]["@1035"] = "20.3"
    if change == "remap":
        info["spotMeta"]["universe"][1]["tokens"][0] = 125
    if change == "revoke":
        info["userRole"] = {"role": "missing"}
    assert decide(a, card)["state"] == "rejected"
    assert not sent


def test_no_spot_quote_conversion_or_mixed_flags(clients, venue):
    a, _ = clients
    for item in [
        BUY | SPOT | dict(symbol="@1111"),
        BUY | SPOT | dict(reduce=True),
        BUY | SPOT | dict(postOnly=True),
        BUY | SPOT | dict(leverage=3),
        TWAP | dict(minutes=4),
        TWAP | dict(minutes=1441),
        TWAP | dict(limit=2000),
        TWAP | dict(randomize="yes"),
        TWAP | dict(twapId="1"),
        STOP | dict(twapId=81),
        STOP | dict(oid="1"),
    ]:
        assert a.post(P + "prepare", json=item).status_code == 422
    assert not op(a)["trades"] and not venue[-1]


def test_twap_chat_acceptance_and_duplicate_cancel(clients, venue, monkeypatch):
    a, b = clients
    address, _, _, sent = venue
    model(monkeypatch, prepare(**TWAP, randomize=True), "Accepted")
    answer = post(a, "chat", question="TWAP 在五分钟内随机买入40美元 ETH")
    assert not sent
    post(a, "chat/approve", run=answer["approval"]["run"], approve=True)
    card = op(a)["trades"][0]
    assert card["state"] == "twap_active" and card["result"] == {"twapId": "81"}
    assert sent == [
        dict(type="twapOrder", twap=dict(a=0, b=True, s="0.02", r=False, m=5, t=True))
    ]
    post(b, "wallet", address=address)
    assert b.post(P + "prepare", json=STOP).status_code == 409
    assert a.post(P + "prepare", json=STOP | SPOT).status_code == 409
    stale = post(a, "prepare", **STOP)
    model(monkeypatch, prepare(**STOP), "Cancelled")
    answer = post(a, "chat", question="取消 ETH TWAP 81")
    post(a, "chat/approve", run=answer["approval"]["run"], approve=True)
    assert decide(a, card, "reconcile")["state"] == "cancelled"
    assert (
        a.post(P + "trade", json=dict(operation="confirm", id=stale["id"])).status_code
        == 409
    )
    assert len(sent) == 2 and sent[-1] == dict(type="twapCancel", a=0, t=81)


def test_twap_partial_slices_do_not_double_count(clients, venue):
    a, _ = clients
    _, _, info, sent = venue
    card = post(a, "prepare", **(TWAP | SPOT))
    assert decide(a, card)["state"] == "twap_active"
    assert sent[0]["twap"]["a"] == 11035

    def fill(tid):
        return dict(
            twapId=81, fill=dict(tid=tid, coin="@1035", side="B", px="20", sz="1")
        )

    info["userTwapSliceFills"] = [fill(1), fill(1), fill(2) | dict(twapId=82)]
    first = decide(a, card, "reconcile")
    assert first["state"] == "twap_active" and first["result"]["totalSz"] == "1"
    info["userTwapSliceFills"] = [fill(2)]
    assert decide(a, card, "reconcile")["state"] == "filled"
    assert len(sent) == 1


def test_ambiguous_twap_cancel_is_not_retried(clients, venue):
    a, _ = clients
    _, _, info, sent = venue
    decide(a, post(a, "prepare", **TWAP))
    info["replies"]["twapCancel"] = dict(status="ok", response={"type": "default"})
    card = post(a, "prepare", **STOP)
    for operation in ("confirm", "reconcile", "confirm"):
        assert decide(a, card, operation)["state"] == "unknown"
    assert a.post(P + "prepare", json=STOP).status_code == 409
    assert len(sent) == 2


@pytest.mark.parametrize("final_read", ["partial", "unavailable", "complete"])
def test_overdue_twap_final_read_and_manual_verification(
    clients, venue, final_read, monkeypatch
):
    from app import database
    from app.execution import orders
    from app.market import hyperliquid

    a, b = clients
    _, _, info, sent = venue
    card = post(a, "prepare", **TWAP)
    decide(a, card)

    def slice_at(tid):
        return dict(
            twapId=81, fill=dict(tid=tid, coin="ETH", side="B", px="1990", sz="0.01")
        )

    info["userTwapSliceFills"] = [slice_at(1)]
    partial = decide(a, card, "reconcile")
    assert partial["state"] == "twap_active"
    calls = []
    read = hyperliquid.info

    def capture(name, **kw):
        calls.append(name)
        return read(name, **kw)

    monkeypatch.setattr(hyperliquid, "info", capture)
    if final_read == "complete":
        info["userTwapSliceFills"] = [slice_at(2)]
    if final_read == "unavailable":
        del info["userTwapSliceFills"]

    def age():
        with database.connect() as db:
            db.execute(
                """UPDATE work_events SET created=now()-interval '16 minutes'
                WHERE ref=%s AND title='Testnet · twap_active'""",
                (card["id"],),
            )
            db.execute(
                """UPDATE trade_requests SET created=now()-interval '17 minutes',
                updated=now()-interval '2 minutes' WHERE id=%s""",
                (card["id"],),
            )

    age()
    orders.due_reconciliation()
    latest = op(a)["trades"][0]
    assert calls == ["userTwapSliceFills"]
    if final_read == "complete":
        assert latest["state"] == "filled" and latest["result"]["totalSz"] == "0.02"
        return
    assert latest["state"] == "unknown" and latest["result"]["reason"]
    assert latest["result"]["twapId"] == "81"
    assert latest["result"]["fills"] == partial["result"]["fills"]
    age()
    orders.due_reconciliation()
    assert decide(a, card)["state"] == "unknown"
    assert (
        b.post(P + "trade", json=dict(id=card["id"], operation="reconcile")).status_code
        == 404
    )
    assert calls == ["userTwapSliceFills"] and len(sent) == 1
    info["userTwapSliceFills"] = [slice_at(2) | dict(twapId=82)]
    assert decide(a, card, "reconcile")["state"] == "unknown"
    info["userTwapSliceFills"] = [slice_at(2)]
    done = decide(a, card, "reconcile")
    assert done["state"] == "filled" and "reason" not in done["result"]
    assert done["result"]["totalSz"] == "0.02" and len(sent) == 1


def test_twap_final_check_uses_first_acceptance_not_review_or_partial(clients, venue):
    from app import database
    from app.execution import orders

    a, _ = clients
    _, _, info, sent = venue
    card = post(a, "prepare", **TWAP)
    decide(a, card)
    info["userTwapSliceFills"] = [
        dict(twapId=81, fill=dict(tid=1, coin="ETH", side="B", px="1990", sz="0.01"))
    ]

    def tick(seconds):
        with database.connect() as db:
            db.execute(
                """UPDATE trade_requests SET created=now()-make_interval(secs=>%s),
                updated=now()-interval '1 minute' WHERE id=%s""",
                (seconds + 60, card["id"]),
            )
            db.execute(
                """UPDATE work_events SET created=now()-make_interval(secs=>%s)
                WHERE id=(SELECT min(id) FROM work_events
                    WHERE ref=%s AND title='Testnet · twap_active')""",
                (seconds, card["id"]),
            )
        orders.due_reconciliation()
        return op(a)["trades"][0]

    partial = tick(870)
    assert partial["state"] == "twap_active" and partial["result"]["totalSz"] == "0.01"
    assert tick(901)["state"] == "unknown"
    assert len(sent) == 1


PERP = BUY | dict(symbol="ETH")
WRONG_SPOT = BUY | dict(symbol="@107", market="spot")


@pytest.mark.parametrize(
    "question,action",
    [
        ("现在买入40美元 HYPE/USDC 现货。", WRONG_SPOT),
        ("现在买入40美元 HYPE 现货。", WRONG_SPOT),
        ("Buy $40 of hype spot", WRONG_SPOT),
        ("取消 ETH TWAP 82", STOP),
        ("使用 TWAP 在30分钟内买入40美元 ETH。", TWAP),
        ("使用 TWAP 在三十分钟内买入40美元 ETH。", TWAP),
        ("不要用 TWAP，立即一次性买入40美元 ETH。", TWAP),
        ("Buy $40 ETH over 30 minutes using TWAP", TWAP),
        ("买入40美元 ETH 永续", PERP | dict(side="sell", reduce=False)),
        ("买入40美元 BTC 永续", PERP),
        ("买入80美元 ETH 永续", PERP),
        ("Buy $80 ETH at $1900", PERP | dict(limit=1900)),
        ("买入40美元 ETH，限价1900", PERP | dict(limit=1910)),
        ("以1900美元限价买入40美元 ETH", PERP | dict(limit=1910)),
        ("Buy $40 ETH at $1900", PERP | dict(limit=1910)),
        (
            "买入40美元 ETH 现货，仅挂单，限价19.5",
            BUY | SPOT | dict(limit=19.5, postOnly=True),
        ),
    ],
)
def test_conflicting_review_is_never_saved(
    clients, venue, monkeypatch, question, action
):
    a, _ = clients
    if action == STOP:
        decide(a, post(a, "prepare", **TWAP))
    before = op(a)["trades"]
    model(monkeypatch, prepare(**action), "Clarify")
    answer = post(a, "chat", question=question)
    assert not answer["approval"] and not answer["actions"]
    assert op(a)["trades"] == before


@pytest.mark.parametrize(
    "question,minutes,randomize",
    [
        ("用 TWAP 在半小时内买入40美元 ETH。", 30, False),
        ("使用 TWAP 在5分钟内买入40美元 ETH，不要随机。", 5, False),
        ("用 TWAP 半个小时随机买入40美元 ETH", 30, True),
        ("用 TWAP 一个半小时不随机买入40美元 ETH", 90, False),
        ("Buy $40 ETH via TWAP over half an hour without randomization", 30, False),
        ("Buy $40 ETH with a randomized half-hour TWAP", 30, True),
        ("Buy $40 ETH via TWAP over one and a half hours, randomized", 90, True),
        (
            "Buy $40 ETH via TWAP over an hour and a half without randomization",
            90,
            False,
        ),
        ("Buy $40 ETH via a two-and-a-half-hour TWAP, randomized", 150, True),
        ("用 TWAP 在半小时内买入40美元 ETH，不要采用随机间隔。", 30, False),
        ("用 TWAP 在半小时内买入40美元 ETH，采用随机间隔。", 30, True),
        ("Buy $40 ETH via TWAP over 5 minutes, do not randomize", 5, False),
        ("Buy $40 ETH via TWAP over 5 minutes, randomize the timing", 5, True),
        ("使用 TWAP 在5分钟内买入40美元 ETH，随机执行。", 5, True),
    ],
)
def test_twap_duration_and_randomization_match_both_ways(
    clients, venue, monkeypatch, question, minutes, randomize
):
    a, _ = clients
    proposals = [(n, randomize) for n in (5, 30) if n != minutes]
    if "随机" in question or "random" in question:
        proposals.append((minutes, not randomize))
    for duration, random in [*proposals, (minutes, randomize)]:
        action = TWAP | dict(minutes=duration, randomize=random)
        model(monkeypatch, prepare(**action), "Review")
        answer = post(a, "chat", question=question)
        if (duration, random) != (minutes, randomize):
            assert not answer["approval"] and not op(a)["trades"]
        else:
            assert answer["approval"]
            assert answer["actions"][0]["spec"]["randomize"] == random
        assert not venue[-1]
