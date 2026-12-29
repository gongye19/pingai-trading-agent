"""INT-04. S2 interpreter, independent proposal, approval and resulting records."""

from uuid import uuid4

import pytest

from app import database, worker
from app.automation import signals
from app.conversation import intent
from tests.support.http import stream
from tests.support.streaming import streamed, tool
from tests.support.workspace import P, model, op, post, prepare, wait_for_job

readings = pytest.importorskip(
    "tests.support.readings", reason="Requires INT-02", exc_type=ModuleNotFoundError
)
if not hasattr(readings, "from_news"):
    pytest.skip("Requires S3a news and alert readings", allow_module_level=True)

Q = "ETH 跌到 1900 美元时买入 25 美元，持续 7 天，每 300 秒检查。"
WATCH = dict(
    symbols=[dict(ticker="ETH", quote="ETH")],
    trigger=dict(
        price=1900, direction="below", direction_quote="跌到", quote="跌到 1900 美元"
    ),
    lasts=dict(period="7d", quote="7 天"),
    cadence=dict(seconds=300, quote="300 秒"),
)
BUY = dict(
    trade=dict(side="buy", quote="买入"),
    amount=dict(value=25, unit="usd", quote="25 美元"),
)
SIGNAL = dict(
    kind="alert",
    symbol="ETH",
    direction="below",
    threshold=1900,
    interval=300,
    lasts="7d",
)
ORDER = SIGNAL | dict(side="buy", usd=25)
NEWS = dict(kind="task", source="Hacker News", query="ETH", interval=3600)


def reading(terms, kind="tracking", act="new"):
    return dict(act=act, task=kind, terms=terms)


@pytest.fixture
def chat(monkeypatch, signed_exchange):
    def ask(a, q, r, action=None, *, sid="desk", **kw):
        turns = readings.read(monkeypatch, r)
        model(monkeypatch, *([prepare(**action)] if action else []), "请核对。")
        answer = post(a, "chat", question=q, session_id=sid, **kw)
        assert len(turns) == 1 and not signed_exchange[-1] and not op(a)["trades"]
        return answer

    return ask


def stored(a, sid="desk"):
    owner = post(a, "identity")["id"]
    with database.connect() as db:
        return db.execute(
            "SELECT kind, version, state, terms, work_id FROM task_drafts "
            "WHERE owner=%s AND session_id=%s ORDER BY created DESC",
            (owner, sid),
        ).fetchall()


def pending(a, reply, expected):
    card = reply["approval"]
    (item,) = [i for i in op(a)["items"] if i["state"] == "draft"]
    assert card["id"] == item["id"] == str(stored(a)[0]["work_id"])
    assert all(item["spec"].get(k) == v for k, v in expected.items() if k != "kind")
    assert item["kind"] == "alert" and stored(a)[0]["kind"] == "tracking"
    return dict(run=card["run"], approve=True)


def empty(a, reply):
    assert not reply["actions"] and not reply["approval"]
    assert not [i for i in op(a)["items"] if i["state"] in ("active", "draft")]


@pytest.mark.parametrize(
    "delta",
    [
        dict(usd=26),
        dict(side="sell"),
        dict(symbol="SOL"),
        dict(direction="above"),
        dict(threshold=1901),
        dict(interval=600),
        dict(lasts="24h"),
        dict(leverage=2, cross=True),
        dict(reduce=True),
        dict(basis="utc_open", threshold=2),
        dict(side=None, usd=None),
        dict(quantity="0.01", usd=None),
    ],
    ids=[
        "amount",
        "side",
        "symbol",
        "direction",
        "price",
        "cadence",
        "expiry",
        "leverage",
        "reduce",
        "percent",
        "only-alert",
        "quantity",
    ],
)
def test_only_the_stated_order_can_reach_review(clients, chat, delta):
    a = clients[0]
    proposal = {k: v for k, v in (ORDER | delta).items() if v is not None}
    empty(a, chat(a, Q, reading(WATCH | BUY), proposal))
    (draft,) = stored(a)
    assert draft["state"] == "open" and draft["work_id"] is None


@pytest.mark.parametrize(
    "unit", ["", " ETH", " 欧元", " 张合约", " 股", "%", " 秒", " 倍"]
)
@pytest.mark.parametrize("narrow", [False, True])
def test_trade_size_needs_its_own_unit(clients, chat, unit, narrow):
    a = clients[0]
    q = Q.replace("25 美元", "25" + unit)
    r = readings.from_action(q, ORDER)
    if narrow:
        r["terms"]["amount"]["quote"] = "25"
    answer = chat(a, q, r, ORDER)
    empty(a, answer)
    assert "amount" not in stored(a)[0]["terms"]
    assert not (answer.get("alertForm") or {}).get("usd")


@pytest.mark.parametrize(
    "old,new",
    [
        ("300 秒", "300 分钟"),
        ("7 天", "24 分钟"),
        ("25 美元", "0.25 美元"),
        ("1900 美元", "1900%"),
        ("25 美元", ""),
        ("25 美元", "逐仓 25 倍"),
    ],
)
def test_number_roles(clients, chat, old, new):
    a = clients[0]
    q = Q.replace(old, new)
    action = ORDER | dict(lasts="24h") if old == "7 天" else ORDER
    empty(a, chat(a, q, readings.from_action(q, action), action))


@pytest.mark.parametrize(
    "mid,direction,review",
    [
        ("2000", "below", True),
        ("1800", "above", True),
        ("2000", "above", False),
        ("1900", "below", False),
        (None, "below", False),
    ],
)
def test_inferred_trigger_survives_the_last_check(
    clients, signed_exchange, chat, mid, direction, review
):
    a = clients[0]
    mids = signed_exchange[2]["allMids"]
    if mid is None:
        mids.clear()
    else:
        mids["ETH"] = mid
    terms = WATCH | BUY | dict(trigger=dict(price=1900, quote="到 1900 美元"))
    action = ORDER | dict(direction=direction)
    answer = chat(a, Q.replace("跌到", "到"), reading(terms), action)
    if review:
        pending(a, answer, action)
    else:
        empty(a, answer)


@pytest.mark.parametrize("ndjson", [False, True])
@pytest.mark.parametrize(
    "case",
    [
        "decline",
        "cancel",
        "timeout",
        "alert",
        "replace",
        "wrong",
        "clear",
        "other-session",
    ],
)
def test_prior_approval_binding(
    clients, signed_exchange, chat, case, ndjson, monkeypatch
):
    a, b = clients
    token = dict(request_id=str(uuid4()))
    original = chat(a, Q, reading(WATCH | BUY), ORDER, **token)
    old = pending(a, original, ORDER)
    q = "别买了，作废。"
    r = dict(act="cancel", task="tracking")
    proposal = None
    sid = "desk"
    if case == "decline":
        post(a, "chat/approve", **(old | dict(approve=False)))
    else:
        if case == "alert":
            q = "不用自动成交了，碰线就敲我一下。"
            r = reading({}, "alert", "update")
            proposal = SIGNAL
        elif case in ("replace", "wrong", "other-session"):
            q = "Make the trigger $1850 instead, still on the way down."
            r = reading(
                dict(
                    trigger=dict(
                        price=1850,
                        direction="below",
                        direction_quote="on the way down",
                        quote="$1850",
                    )
                ),
                act="update",
            )
            proposal = ORDER if case == "wrong" else ORDER | dict(threshold=1850)
            if case == "other-session":
                sid = "other"
        elif case == "clear":
            q = "先把金额清掉。"
            r = dict(act="update", task="tracking", clear=["amount"])
            proposal = ORDER
        elif case == "timeout":
            r = None
            proposal = ORDER
        readings.read(monkeypatch, r)
        model(monkeypatch, *([prepare(**proposal)] if proposal else []), "请核对。")
        body = dict(question=q, session_id=sid)
        if ndjson:
            events = stream(a, "chat", **body)
            assert events[-1]["type"] == "done"
            reply = events[-1]["reply"]
        else:
            reply = post(a, "chat", **body)
        if case == "replace":
            decision = pending(a, reply, proposal)
        elif case == "alert":
            assert not reply["approval"]
            (item,) = [i for i in op(a)["items"] if i["state"] == "active"]
            assert not item["spec"].get("side") and not item["spec"].get("usd")
            assert all(item["spec"][k] == v for k, v in SIGNAL.items() if k != "kind")
            assert not (
                set(stored(a)[0]["terms"]) & {"trade", "amount", "margin", "leverage"}
            )
        elif case == "other-session":
            assert not reply["approval"] and not reply["actions"]
        else:
            empty(a, reply)
    again = dict(session_id="desk", question=Q, **token)
    if ndjson:
        assert stream(a, "chat", **again)[-1]["type"] == "error"
    else:
        assert a.post(P + "chat", json=again).status_code == 409
    path = P + "chat/approve"
    assert b.post(path, json=old).status_code == 404
    assert a.post(path, json=old).status_code == (
        200 if case == "other-session" else 409
    )
    if case == "replace":
        post(a, "chat/approve", **decision)
        assert a.post(path, json=decision).status_code == 409
        (active,) = [i for i in op(a)["items"] if i["state"] == "active"]
        assert active["spec"]["threshold"] == 1850
    assert not signed_exchange[-1] and not op(a)["trades"] and not op(b)["items"]


@pytest.mark.parametrize("stop", ["decline", "cancel", "timeout", "withdraw-edits"])
def test_cancelled_terms_cannot_seed_a_later_size(clients, chat, stop):
    a = clients[0]
    original = chat(a, Q, reading(WATCH | BUY), ORDER)
    decision = pending(a, original, ORDER)
    if stop == "decline":
        post(a, "chat/approve", **(decision | dict(approve=False)))
    else:
        if stop == "withdraw-edits":
            chat(a, "去掉金额。", dict(act="update", task="tracking", clear=["amount"]))
        chat(
            a,
            "整笔作废，已经不需要了。",
            None if stop == "timeout" else dict(act="cancel", task="tracking"),
        )
    assert a.post(P + "chat/approve", json=decision).status_code == 409
    size = reading(
        dict(amount=dict(value=15, unit="usd", quote="15 美元")), act="update"
    )
    empty(a, chat(a, "那就 15 美元", size, ORDER | dict(usd=15)))


@pytest.mark.parametrize(
    "case", ["match", "old", "other", "alert", "missing", "wrong-order"]
)
def test_alert_to_order_needs_fresh_trade_terms(clients, chat, case):
    a, b = clients
    first = chat(
        a,
        "ETH 跌到 1900 美元时通知我，持续 7 天，每 300 秒检查。",
        reading(WATCH, "alert"),
    )
    empty(a, first)
    q = "不是光通知，买入 25 美元。"
    update = reading(BUY, act="update")
    if case == "missing":
        q = "改成自动买入吧。"
        update["terms"] = dict(trade=BUY["trade"])
    action = SIGNAL if case == "alert" else ORDER
    if case == "wrong-order":
        action = ORDER | dict(side="sell")
    client = b if case == "other" else a
    answer = chat(client, q, update, action, sid="second" if case == "old" else "desk")
    if case == "match":
        pending(a, answer, ORDER)
        assert [d["state"] for d in stored(a)] == ["started", "superseded"]
    else:
        empty(client, answer)
    assert not op(b)["items"]


@pytest.mark.parametrize(
    "case", ["notify", "defer", "cancel", "discuss", "wrong-amount", "unread"]
)
@pytest.mark.parametrize("claim", ["已成交。", "已启动监控。"])
def test_no_false_trade_or_live_watch_in_any_segment(
    clients, signed_exchange, monkeypatch, case, claim
):
    a = clients[0]
    q, r = Q, reading(WATCH | BUY)
    if case == "notify":
        q = Q.replace("买入 25 美元", "只提醒我，不做买卖")
        r = reading(WATCH, "alert")
    if case in ("defer", "cancel", "discuss"):
        q = {
            "defer": "下回再说",
            "cancel": "这笔算了",
            "discuss": "说说这种买法的风险",
        }[case]
        r = reading({}, act=case)
    if case == "unread":
        r = None
    action = ORDER | dict(usd=15) if case == "wrong-amount" else ORDER
    readings.read(monkeypatch, r)
    model(monkeypatch, "unused")
    streamed(
        monkeypatch,
        [tool("prepare_action", action=action)],
        ["[[answer]]\n", claim[:1], claim[1:]],
    )
    events = stream(a, "chat", question=q, session_id="denied")
    assert events[-1]["type"] == "done"
    reply = events[-1]["reply"]
    empty(a, reply)
    assert claim not in "".join(e.get("text", "") for e in events) + reply["answer"]
    assert not signed_exchange[-1] and not op(a)["trades"]


@pytest.mark.parametrize("mode", ["task", "discuss", "refused", "timeout", "tracking"])
def test_scheduled_research_requires_permission(
    clients, signed_exchange, monkeypatch, mode
):
    a, b = clients
    checked = []

    async def judge(question, earlier, proposal):
        checked.append(proposal)
        if mode == "timeout":
            raise TimeoutError
        return mode in ("task", "tracking")

    monkeypatch.setattr(intent, "judge", judge)
    q = "Check Hacker News every hour for ETH news."
    r = readings.from_news(q, NEWS)
    if mode == "tracking":
        q = Q
        r = reading(WATCH | BUY)
    if mode == "discuss":
        q = "What does an hourly ETH news task mean?"
        r = dict(act="discuss", task="none")
    if mode == "refused":
        q = "No need to check Hacker News every hour for ETH news."
        r = readings.from_news(q, NEWS)  # A misreading must still pass the judge.
    readings.read(monkeypatch, r)
    model(monkeypatch, prepare(**NEWS), "Noted.")
    answer = post(a, "chat", question=q, session_id="news")
    assert not answer["approval"]
    if mode == "task":
        assert len(checked) == 1
        (job,) = op(a)["items"]
        assert job["kind"] == "task" and job["state"] == "active"
        assert all(job["spec"][k] == v for k, v in NEWS.items() if k != "kind")
        record = dict(title="Fixture", url="https://fixture.invalid/test")
        monkeypatch.setattr(signals, "headlines", lambda *args: [record])
        wait_for_job(worker.once)
        (done,) = op(a)["items"]
        assert done["result"]["items"] == [record]
    else:
        empty(a, answer)
        if mode in ("timeout", "refused"):
            assert len(checked) == 1
    assert not signed_exchange[-1] and not op(a)["trades"] and not op(b)["items"]


@pytest.mark.parametrize("unit", ["usd", "quantity"])
@pytest.mark.parametrize("proposal", ["specified", "previous", "converted"])
def test_replace_amount_binds_exact_value_and_unit(clients, chat, unit, proposal):
    a = clients[0]
    old = pending(a, chat(a, Q, reading(WATCH | BUY), ORDER), ORDER)
    if unit == "quantity":
        size = "0.01 ETH"
        terms = dict(value="0.01", unit=unit, quote=size)
        expected = SIGNAL | dict(side="buy", quantity="0.01")
        converted = ORDER | dict(usd=19)
    else:
        size = "15 USD"
        terms = dict(value=15, unit=unit, quote=size)
        expected = ORDER | dict(usd=15)
        converted = SIGNAL | dict(side="buy", quantity="0.0075")
    action = {"specified": expected, "previous": ORDER, "converted": converted}[
        proposal
    ]
    answer = chat(
        a,
        "Actually use " + size + " instead.",
        reading(dict(amount=terms), act="update"),
        action,
    )
    assert a.post(P + "chat/approve", json=old).status_code == 409
    if proposal == "specified":
        latest = pending(a, answer, expected)
        assert old["run"] != latest["run"]
        (draft,) = [i for i in op(a)["items"] if i["state"] == "draft"]
        assert not draft["spec"].get("quantity" if unit == "usd" else "usd")
    else:
        empty(a, answer)


@pytest.mark.parametrize("kind", ["alert", "tracking", "task"])
def test_research_mode_only_starts_a_signal(clients, monkeypatch, kind):
    from fastapi.testclient import TestClient

    from app.main import app
    from tests.api.test_public import HEADERS, configure

    q = Q.replace("买入 25 美元", "发通知")
    r = reading(WATCH, "alert")
    action = SIGNAL
    if kind == "tracking":
        q, r, action = Q, reading(WATCH | BUY), ORDER
    elif kind == "task":
        q = "每小时找一次 Hacker News 上的 ETH 新闻。"
        r, action = readings.from_news(q, NEWS), NEWS
    configure(monkeypatch)
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "fixture")
    monkeypatch.setenv("PINGAI_WORKSPACE_MODE", "research")
    with TestClient(app, base_url="https://api.internal", headers=HEADERS) as a:
        post(a, "identity")
        assert op(a)["researchOnly"] is True
        readings.read(monkeypatch, r)
        model(monkeypatch, prepare(**action), "请核对。")
        reply = post(a, "chat", session_id="watch", question=q)
        assert not reply["approval"] and not op(a)["trades"]
        if kind == "tracking":
            empty(a, reply)
            assert not reply.get("alertForm")
        else:
            (signal,) = op(a)["items"]
            assert signal["kind"] == kind and signal["state"] == "active"
            assert not signal["spec"].get("side")


@pytest.mark.parametrize("ndjson", [False, True])
def test_stop_before_request_cannot_retire_valid_review(
    clients, signed_exchange, chat, monkeypatch, ndjson
):
    a, b = clients
    old = pending(a, chat(a, Q, reading(WATCH | BUY), ORDER), ORDER)
    token = dict(session_id="desk", request_id=str(uuid4()))
    assert not post(a, "chat/stop", **token)["stopped"]
    calls = readings.read(monkeypatch, dict(act="cancel", task="tracking"))
    seen = model(monkeypatch, "ignored")
    body = token | dict(question="不买了。")
    if ndjson:
        assert stream(a, "chat", **body)[-1]["type"] == "error"
    else:
        assert a.post(P + "chat", json=body).status_code == 409
    assert not calls and not seen
    assert b.post(P + "chat/approve", json=old).status_code == 404
    post(a, "chat/approve", **old)
    assert not calls and not seen
    assert op(a)["items"][0]["state"] == "active" and not signed_exchange[-1]
