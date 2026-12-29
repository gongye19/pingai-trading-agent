"""INT-04. Follow an existing monitor without resetting drafts or announcing success."""

import pytest

from tests.conversation.test_int04_controls_db import job, reading, snapshot
from tests.conversation.test_int04_watch_db import NEWS, SIGNAL, stored
from tests.support.http import stream
from tests.support.readings import from_action, from_news, read
from tests.support.streaming import streamed
from tests.support.workspace import model, post, prepare


def create(a, monkeypatch, kind="alert"):
    if kind == "news":
        q = "每小时在 Hacker News 上找 ETH 的消息。"
        r, action = from_news(q, NEWS), NEWS
    else:
        q = "Alert me if ETH falls below 1900 USD every 300 seconds for 7 days."
        r, action = from_action(q, SIGNAL), SIGNAL
    read(monkeypatch, r)
    model(monkeypatch, prepare(**action), "Ready.")
    reply = post(a, "chat", question=q, session_id="desk")
    (item,) = reply["actions"]
    assert item["state"] == "active" and not reply["approval"]
    return item


def follow(a, monkeypatch, q, r, *, streaming=True, tried=None):
    before = snapshot(a)
    read(monkeypatch, r)
    claim = "I put your alert on hold for you."
    if tried:
        model(monkeypatch, prepare(kind="pause", target=tried), claim)
    elif streaming:
        streamed(monkeypatch, ["[[ans", "wer]]\n", claim[:10], claim[10:]])
    else:
        model(monkeypatch, claim)
    if streaming:
        *events, done = stream(a, "chat", question=q, session_id="desk")
        assert done["type"] == "done"
        reply = done["reply"]
        visible = ""
        for event in events:
            if event["type"] == "delta":
                visible += event["text"]
                assert reply["answer"].startswith(visible)
    else:
        reply = post(a, "chat", question=q, session_id="desk")
    assert before == snapshot(a)
    assert not reply["approval"] and not reply.get("alertForm")
    for wrong in (claim, "does not ask", "没有要求"):
        assert wrong not in reply["answer"]
    return reply


@pytest.mark.parametrize("act", ["new", "update"])
@pytest.mark.parametrize("multiple", [False, True])
@pytest.mark.parametrize("streaming", [False, True])
def test_pronoun_then_clarification(
    clients, monkeypatch, signed_exchange, act, multiple, streaming
):
    a, b = clients
    job(b)
    if multiple:
        job(a, "BTC")
    eth = create(a, monkeypatch)
    q = "pause it for now"
    reply = follow(a, monkeypatch, q, reading(q, act=act), streaming=streaming)
    if multiple:
        assert not reply["actions"] and "2" in reply["answer"]
        which = "ETH 那条"
        reply = follow(
            a,
            monkeypatch,
            which,
            reading(which, act="update", symbols=["ETH"]),
            streaming=streaming,
        )
    (card,) = reply["actions"]
    assert (card["id"], card["revision"], card["operation"]) == (
        eth["id"],
        eth["revision"],
        "pause",
    )
    assert not signed_exchange[-1]


@pytest.mark.parametrize("kind", ["alert", "tracking", "news"])
@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("act", ["cancel", "defer"])
@pytest.mark.parametrize("named", [False, True])
def test_no_draft_from_existing_job(
    clients, monkeypatch, signed_exchange, kind, act, named, streaming
):
    a = clients[0]
    # A trading job can be active even in a fresh chat with no stored draft.
    if kind == "tracking":
        job(a, trade=True)
        model(monkeypatch, "Ready.")
    else:
        create(a, monkeypatch, kind)
    q = "ETH 那条先停会儿" if named else "pause it for now"
    terms = {}
    if named:
        if kind == "news":
            terms["search"] = dict(query="ETH", quote="ETH")
        else:
            terms["symbols"] = [dict(ticker="ETH", quote="ETH")]
    r = dict(act=act, task=kind, terms=terms)
    reply = follow(a, monkeypatch, q, r, streaming=streaming)
    assert not reply["actions"] and not signed_exchange[-1]
    assert not [d for d in stored(a) if d["state"] == "open"]
    assert ("任务编号" if named else "task ID") in reply["answer"]


@pytest.mark.parametrize("q", ["pause it for now", "这条你先给我停一停"])
def test_refused_model_pause_asks_instead_of_denying(
    clients, monkeypatch, signed_exchange, q
):
    a = clients[0]
    eth = create(a, monkeypatch)
    reply = follow(a, monkeypatch, q, dict(act="other", task="none"), tried=eth["id"])
    assert not reply["actions"] and not signed_exchange[-1]
    assert ("task ID" if q.isascii() else "任务编号") in reply["answer"]


def terms(kind, asset, quote=None):
    if kind == "news":
        return dict(search=dict(query=asset, quote=quote or asset))
    return dict(symbols=[dict(ticker=asset, quote=quote or asset)])


def existing_and_pending(a, monkeypatch, existing, pending):
    create(a, monkeypatch, existing)
    read(monkeypatch, dict(act="new", task=pending, terms=terms(pending, "BTC")))
    model(monkeypatch, "What other terms?")
    noun = "定时检索" if pending == "news" else "提醒"
    post(a, "chat", question=f"另建一条 BTC 的{noun}", session_id="desk")
    before = stored(a)[0]
    assert before["state"] == "open" and before["kind"] == pending
    return before


@pytest.mark.parametrize("kind", ["alert", "news"])
@pytest.mark.parametrize("act", ["cancel", "defer"])
@pytest.mark.parametrize("quote", ["ETH", "BTC"])
def test_unverified_target_cannot_change_draft(
    clients, monkeypatch, signed_exchange, kind, act, quote
):
    a = clients[0]
    before = existing_and_pending(a, monkeypatch, kind, kind)
    # The draft asset conflicts with the quote or the quote is missing.
    r = dict(task=kind, act=act, terms=terms(kind, "BTC", quote))
    reply = follow(a, monkeypatch, "ETH 那条先停一停", r, streaming=False)
    assert not reply["actions"] and not signed_exchange[-1]
    assert stored(a)[0] == before


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("act", ["cancel", "defer"])
@pytest.mark.parametrize("about_pending", [False, True])
@pytest.mark.parametrize(
    "existing,pending",
    [("alert", "news"), ("alert", "alert"), ("news", "news")],
)
def test_pending_and_existing_are_distinct(
    clients,
    monkeypatch,
    signed_exchange,
    act,
    existing,
    pending,
    about_pending,
    streaming,
):
    a = clients[0]
    before = existing_and_pending(a, monkeypatch, existing, pending)
    if about_pending:
        q = "BTC 那条先不建" if act == "cancel" else "BTC 那条先放一放"
        r = dict(act=act, task=pending, terms=terms(pending, "BTC"))
    else:
        q = "ETH 那条先停一停"
        r = dict(act=act, task=existing, terms=terms(existing, "ETH"))
    reply = follow(a, monkeypatch, q, r, streaming=streaming)
    assert not reply["actions"] and not signed_exchange[-1]
    latest = stored(a)[0]
    if about_pending:
        assert "任务编号" not in reply["answer"]
        assert latest["kind"] == pending
        assert latest["state"] == ("cancelled" if act == "cancel" else "open")
    else:
        assert latest == before
        assert "任务编号" in reply["answer"]
