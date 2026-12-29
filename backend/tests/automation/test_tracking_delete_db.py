"""A request to delete Tracking rows never targets Signals or venue orders."""

import pytest

from app import worker
from app.automation import signals as evaluator
from app.market import markets
from tests.support.models import call, returns
from tests.support.readings import by_question, control
from tests.support.workspace import P, command, model, op, post, prepare, wait_for_job

REQUEST = "帮我把目前两个tracking删了"
# How the interpreter reads each request (INT-02 S3b): the server, not the model,
# finds the rows from these terms.
READINGS = {
    REQUEST: control(REQUEST, "delete", category="tracking", count=2),
    "只删除 ETH 和 BTC 这两个 Tracking。": control(
        "只删除 ETH 和 BTC 这两个 Tracking。",
        "delete",
        ("ETH", "ETH"),
        ("BTC", "BTC"),
        category="tracking",
        count=2,
    ),
    "暂时不删这两个 Tracking 了，保留原样。": control(
        "暂时不删这两个 Tracking 了，保留原样。", "delete", act="cancel"
    ),
    "删掉 sol 和 doge 这两个 tracking": control(
        "删掉 sol 和 doge 这两个 tracking",
        "delete",
        ("SOL", "sol"),
        ("DOGE", "doge"),
        category="tracking",
        count=2,
    ),
    "把这两个Tracking删了，算了，改成恢复运行。": control(
        "把这两个Tracking删了，算了，改成恢复运行。",
        "resume",
        category="tracking",
        count=2,
    ),
    "能删除这两个 Tracking 吗？": control(
        "能删除这两个 Tracking 吗？", "delete", act="discuss"
    ),
    "把这两个 tracking 删了？我只问问。": control(
        "把这两个 tracking 删了？我只问问。", "delete", act="discuss"
    ),
    "别删除这两个 tracking": control("别删除这两个 tracking", "delete", act="cancel"),
}


@pytest.fixture
def workspace(clients, signed_exchange, monkeypatch):
    a, _ = clients
    by_question(monkeypatch, READINGS)
    rows = markets.directory()
    nvda = dict(rows[0], coin="xyz:NVDA", base="NVDA", dex="xyz")
    monkeypatch.setattr(markets, "directory", lambda: rows + [nvda])

    def start(symbol, threshold, direction="below", **fields):
        card = post(
            a,
            "prepare",
            kind="alert",
            symbol=symbol,
            direction=direction,
            threshold=threshold,
            lasts="7d",
            **fields,
        )
        return command(a, card)

    signals = [start("xyz:NVDA", n, basis="utc_open") for n in (3, 5)]
    # Three rows are paused, but the BTC price notification is still a Signal.
    signals.append(command(a, start("BTC", 4, "above", basis="utc_open"), "pause"))
    tracks = [
        command(a, start(symbol, n, side="buy", usd=20), "pause")
        for symbol, n in [("BTC", 60000), ("ETH", 1900)]
    ]
    items = op(a)["items"]
    assert len(items) == 5 and sum(x["state"] == "paused" for x in items) == 3
    assert {x["id"] for x in items if x["spec"].get("side")} == {
        x["id"] for x in tracks
    }
    return signals, tracks, signed_exchange[-1]


def third_tracking(a):
    card = post(
        a,
        "prepare",
        kind="alert",
        symbol="SOL",
        direction="below",
        threshold=100,
        side="buy",
        usd=20,
        lasts="7d",
    )
    return command(a, command(a, card), "pause")


@pytest.mark.parametrize(
    "mistake", ["pause", "cancel", "cancel_all", "wrong_group", "one_only"]
)
@pytest.mark.parametrize("count", [2, 3])
def test_delete_never_offers_substitute(
    clients, workspace, monkeypatch, mistake, count
):
    a, _ = clients
    signals, tracks, sent = workspace
    if count == 3:
        third_tracking(a)
    before = op(a)["items"]
    steps = {
        "pause": [prepare(kind="pause", target=s["id"]) for s in signals[:2]],
        "cancel": prepare(kind="cancel", oid="123"),
        "cancel_all": prepare(kind="cancel_all"),
        "wrong_group": [prepare(kind="delete", target=s["id"]) for s in signals[:2]],
        "one_only": prepare(kind="delete", target=tracks[0]["id"]),
    }
    model(monkeypatch, call("workspace_records"), steps[mistake], "请指定要删的两条。")
    reply = post(a, "chat", session_id="remove", question=REQUEST)
    assert not sent and op(a)["items"] == before
    assert not reply["approval"] and not op(a)["trades"]
    # The model's targets are never used. The server offers exactly the two
    # Tracking rows the user named, or nothing when two do not match.
    cards = reply["actions"]
    if count == 2:
        assert {c["id"] for c in cards} == {r["id"] for r in tracks}
        assert all(c["operation"] == "delete" for c in cards)
    else:
        assert not cards and "请明确" in reply["answer"]


def request_deletion(a, monkeypatch, question, targets):
    steps = [prepare(kind="delete", target=row["id"]) for row in targets]
    seen = model(monkeypatch, call("workspace_records"), steps, "已删除。")
    before = op(a)["items"]
    reply = post(a, "chat", question=question, session_id="remove")
    assert op(a)["items"] == before and not op(a)["trades"] and not reply["approval"]
    return reply, returns(seen)


def decision(row):
    return dict(action="delete", id=row["id"], revision=row["revision"])


@pytest.mark.parametrize(
    "explicit", [False, True], ids=["two-tracks", "named-of-three"]
)
def test_confirm_only_the_two_tracking_rows(clients, workspace, monkeypatch, explicit):
    a, b = clients
    retained, tracks, sent = workspace
    question = REQUEST
    if explicit:
        retained = [*retained, third_tracking(a)]
        question = "只删除 ETH 和 BTC 这两个 Tracking。"
    before = {x["id"]: x for x in op(a)["items"]}
    reply, _ = request_deletion(a, monkeypatch, question, tracks)
    cards = reply["actions"]
    assert len(cards) == 2 and {c["id"] for c in cards} == {r["id"] for r in tracks}
    assert not sent
    for card in cards:
        assert card["operation"] == "delete" and card["spec"]["side"] == "buy"
        assert card["revision"] == before[card["id"]]["revision"]
        body = decision(card)
        assert b.post(P + "command", json=body).status_code == 404
        deleted = post(a, "command", **body)
        assert (
            deleted["state"] == "deleted"
            and deleted["revision"] == card["revision"] + 1
        )
        assert a.post(P + "command", json=body).status_code == 409
        del before[card["id"]]
        assert {x["id"]: x for x in op(a)["items"]} == before
    assert set(before) == {r["id"] for r in retained}
    fresh = op(a)
    assert {r["id"] for r in tracks} <= {e["ref"] for e in fresh["events"]}
    assert not fresh["trades"] and not sent


@pytest.mark.parametrize("which", ["first-two", "all-three"])
def test_three_tracks_require_a_choice_before_review(
    clients, workspace, monkeypatch, which
):
    a, _ = clients
    _, tracks, sent = workspace
    extra = third_tracking(a)
    targets = tracks if which == "first-two" else [*tracks, extra]
    reply, results = request_deletion(a, monkeypatch, REQUEST, targets)
    assert not reply["actions"] and "已删除" not in reply["answer"]
    assert all(word in reply["answer"] for word in ("Tracking", "3", "请明确"))
    # The model's own delete calls are refused; the server matched three rows.
    assert any(r.get("error") == "policy_blocked" for r in results)
    assert not any("card" in r for r in results)
    assert not sent


def test_stale_review_and_worker_after_deletion(clients, signed_exchange, monkeypatch):
    a, _ = clients
    draft = post(
        a,
        "prepare",
        kind="alert",
        symbol="ETH",
        direction="below",
        threshold=2100,
        side="buy",
        usd=20,
        lasts="7d",
    )
    assert a.post(P + "command", json=decision(draft)).status_code == 409
    active = command(a, draft)
    paused = command(a, active, "pause")
    resumed = command(a, paused, "resume")
    assert a.post(P + "command", json=decision(paused)).status_code == 409
    assert op(a)["items"][0]["state"] == "active"

    # Let a real Worker claim the alert, then delete while its quote is in flight.
    deleted = []

    def quote(symbol):
        deleted.append(post(a, "command", **decision(resumed)))
        return "2000", "fixture"

    monkeypatch.setattr(evaluator, "quote", quote)
    wait_for_job(worker.once)
    assert len(deleted) == 1 and deleted[0]["state"] == "deleted"
    assert not worker.once() and not signed_exchange[-1]
    fresh = op(a)
    assert not fresh["items"] and not fresh["trades"] and not fresh["notifications"]


@pytest.mark.parametrize(
    "question",
    [
        "暂时不删这两个 Tracking 了，保留原样。",
        "删掉 sol 和 doge 这两个 tracking",
        "把这两个Tracking删了，算了，改成恢复运行。",
        "能删除这两个 Tracking 吗？",
        "把这两个 tracking 删了？我只问问。",
        "别删除这两个 tracking",
    ],
    ids=["negated", "unknown-symbols", "revised", "capability", "asking", "dont"],
)
def test_count_alone_is_not_consent_to_delete(
    clients, workspace, monkeypatch, question
):
    a, _ = clients
    _, tracks, sent = workspace
    # Model chose two valid IDs and claimed success despite the user's wording.
    reply, _ = request_deletion(a, monkeypatch, question, tracks)
    # A changed mind may resume them; nothing deletes without the user's words.
    assert not sent and all(c["operation"] != "delete" for c in reply["actions"])
    assert bool(reply["actions"]) == question.endswith("改成恢复运行。")
    assert "已删除" not in reply["answer"]
