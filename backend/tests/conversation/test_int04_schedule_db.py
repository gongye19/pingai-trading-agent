"""INT-04 S2. Independent news, receipt and cross-turn consent scenarios."""

from uuid import uuid4

import pytest

from app import worker
from app.automation import signals
from app.conversation import intent
from tests.support.http import stream
from tests.support.streaming import streamed, tool
from tests.support.workspace import P, model, op, post, prepare, wait_for_job

readings = pytest.importorskip(
    "tests.support.readings", reason="Requires INT-02", exc_type=ModuleNotFoundError
)
if not hasattr(readings, "from_action"):
    pytest.skip("Requires the S2 interpreter", allow_module_level=True)

NEWS = dict(kind="task", source="Hacker News", query="ETH", interval=3600)
NOTICE = dict(
    kind="alert",
    symbol="ETH",
    threshold=1900,
    direction="below",
    interval=300,
    lasts="7d",
)
BUY = NOTICE | dict(side="buy", usd=25)
ORDER = "ETH 跌到 1900 美元时买入 25 美元，持续 7 天，每 300 秒检查。"
NOTIFY = ORDER.replace("买入 25 美元", "仅通知我，不交易")
OTHER = dict(act="other", task="none")


def ask(a, body, ndjson):
    if not ndjson:
        return post(a, "chat", **body), ""
    *events, done = stream(a, "chat", **body)
    assert done["type"] == "done", done
    assert all(event["type"] != "error" for event in events)
    return done["reply"], "".join(e.get("text", "") for e in events)


@pytest.mark.parametrize("ndjson", [False, True])
@pytest.mark.parametrize(
    "case", ["notice", "mixed", "news", "nothing", "cancel", "timeout", "missing"]
)
def test_unmarked_fill_claim_is_not_a_receipt(
    clients, signed_exchange, monkeypatch, case, ndjson
):
    """Even a real non-trading write cannot attest to a fill."""
    a = clients[0]
    q, r, proposals = ORDER, readings.from_action(ORDER, BUY), []
    if case in ("notice", "mixed"):
        q, r = NOTIFY, readings.from_action(NOTIFY, NOTICE)
        proposals = [BUY, NOTICE] if case == "mixed" else [NOTICE]
    elif case == "news":
        q, r, proposals = "每小时在 Hacker News 上找 ETH 的消息。", OTHER, [NEWS]
    elif case == "missing":
        q = ORDER.replace("25 美元", "")
        r = readings.from_action(q, BUY)
        del r["terms"]["amount"]
    elif case == "cancel":
        q, r = "不要成交了", dict(act="cancel", task="tracking")
    elif case == "timeout":
        r = None
    readings.read(monkeypatch, r)
    model(monkeypatch, *[prepare(**p) for p in proposals], "已成交。")
    if ndjson:
        streamed(
            monkeypatch,
            *[[tool("prepare_action", action=p)] for p in proposals],
            ["已成", "交。"],
        )
    reply, visible = ask(a, dict(question=q, session_id="qa"), ndjson)
    assert "已成交" not in visible + reply["answer"]
    snapshot = op(a)
    assert not reply["approval"] and not signed_exchange[-1] and not snapshot["trades"]
    if proposals:
        (job,) = snapshot["items"]
        assert job["kind"] == proposals[-1]["kind"] and job["state"] == "active"
        assert not job["spec"].get("side") and not job["spec"].get("usd")
        assert [c["id"] for c in reply["actions"]] == [job["id"]]
    else:
        assert not reply["actions"] and not snapshot["items"]


def test_explicit_dollar_before_asset(clients, signed_exchange, monkeypatch):
    q = ORDER.replace("25 美元", "$25 ETH")
    readings.read(monkeypatch, readings.from_action(q, BUY))
    model(monkeypatch, prepare(**BUY), "Review.")
    a = clients[0]
    reply = post(a, "chat", session_id="qa", question=q)
    (card,) = op(a)["items"]
    assert reply["approval"]["id"] == card["id"] and card["state"] == "draft"
    assert card["spec"]["usd"] == 25 and not card["spec"].get("quantity")
    assert not signed_exchange[-1] and not op(a)["trades"]


@pytest.mark.parametrize(
    "case",
    ["alert", "tracking", "defer", "discuss", "cancel", "unread", "strategy", "idea"],
)
def test_news_proposal_stops_before_independent_judge(
    clients, signed_exchange, monkeypatch, case
):
    a = clients[0]
    q = "ETH 跌到 1900 美元就提醒，别买"
    r = readings.from_action(
        q, dict(kind="alert", symbol="ETH", direction="below", threshold=1900)
    )
    if case == "tracking":
        q, r = ORDER, readings.from_action(ORDER, BUY)
    elif case == "unread":
        r = None
    elif case in ("cancel", "discuss", "defer"):
        q = {
            "cancel": "这件事不做了",
            "discuss": "先聊聊 ETH 的新闻来源",
            "defer": "ETH 提醒的事先放一边，暂时不用做",
        }[case]
        r = dict(act=case, task="none")
    elif case in ("strategy", "idea"):
        q = (
            "Check ETH returns over the past month."
            if case == "idea"
            else "Backtest my ETH entry rule."
        )
        r = dict(act="new", task=case)
    judged = []

    async def judge(*args):
        judged.append(args)
        return True

    monkeypatch.setattr(intent, "judge", judge)
    called = readings.read(monkeypatch, r)
    seen = model(monkeypatch, prepare(**NEWS), "Nothing started.")
    reply = post(a, "chat", session_id="news", question=q)
    assert len(called) == 1 and "prepare_action" in seen.offered[0]
    assert not judged and not reply["actions"] and not reply["approval"]
    assert not op(a)["items"] and not signed_exchange[-1] and not op(a)["trades"]


def remember(a, monkeypatch, turns, question, clarification):
    """Send a real chat turn, save it in browser format and reload the snapshot."""
    readings.read(monkeypatch, OTHER)
    model(monkeypatch, clarification)
    reply = post(a, "chat", session_id="news", question=question)
    assert not reply["approval"] and not reply["actions"] and not op(a)["items"]
    turns.append(dict(question=question, answer=reply["answer"], model=reply["model"]))
    session = dict(id="news", title="QA", scope={"entry": "workspace"}, turns=turns)
    version = a.get(P + "sessions").json()["version"]
    post(a, "sessions", version=version, sessions=[session], trials=[])
    assert a.get(P + "sessions").json()["sessions"] == [session]


@pytest.mark.parametrize("ndjson", [False, True])
@pytest.mark.parametrize(
    "case",
    [
        "hourly",
        "daily",
        "old-query",
        "old-source",
        "old-rate",
        "wrong-clock",
        "defer",
        "cancel",
        "timeout",
        "other-guest",
        "other-session",
        "interrupted",
    ],
)
def test_news_after_reload(clients, signed_exchange, monkeypatch, case, ndjson):
    """A scripted judge examines the actual two preceding user turns and proposal."""
    a, b = clients
    first = "Set up scheduled news on BTC from Yahoo Finance every two hours."
    correction = "改用 Hacker News，关键词换成 ETH，频率我稍后给。"
    turns = []
    remember(a, monkeypatch, turns, first, "Please check the source and topic.")
    remember(a, monkeypatch, turns, correction, "How often?")
    assert not b.get(P + "sessions").json().get("sessions")
    client = b if case == "other-guest" else a
    sid = "second" if case == "other-session" else "news"
    token = dict(session_id=sid, request_id=str(uuid4()))
    q = "Once an hour, start now."
    r = dict(act="update", task="none")
    expected = NEWS
    if case in ("daily", "wrong-clock"):
        q = "每天香港时间早上八点半。"
        expected = dict(
            kind="task",
            query="ETH",
            source="Hacker News",
            dailyAt="08:30",
            zone="Asia/Hong_Kong",
        )
    if case in ("cancel", "defer"):
        q = "Forget the whole thing." if case == "cancel" else "先放放，下周再决定。"
        r = dict(act=case, task="none")
    changed = {
        "old-query": dict(query="BTC"),
        "old-source": dict(source="Yahoo Finance"),
        "old-rate": dict(interval=7200),
        "wrong-clock": dict(dailyAt="20:30"),
    }
    proposal = expected | changed.get(case, {})
    history = (first, correction)
    if case in ("other-guest", "other-session"):
        history = ()
    if case == "interrupted":
        late = "Actually use MSFT as the only search term."
        token["prior_questions"] = [late]
        history = (correction, late)
        expected = NEWS | dict(query="MSFT")
        proposal = expected
    checked = []

    async def judge(question, earlier, action):
        checked.append((question, tuple(earlier), action))
        if case == "timeout":
            raise TimeoutError
        return (
            bool(earlier)
            and tuple(earlier) == history
            and all(action.get(k) == v for k, v in expected.items())
        )

    monkeypatch.setattr(intent, "judge", judge)
    called = readings.read(monkeypatch, r)
    seen = model(monkeypatch, prepare(**proposal), "Noted.")
    body = token | dict(question=q)
    reply, _ = ask(client, body, ndjson)
    assert len(called) == 1 and not reply["approval"]
    if case in ("cancel", "defer"):
        assert not checked
    else:
        (check,) = checked
        assert check[:2] == (q, history)
        assert all(check[2].get(k) == v for k, v in proposal.items())
    before = (len(checked), len(seen))
    assert client.post(P + "chat", json=body).status_code == 409
    assert (len(checked), len(seen)) == before and len(called) == 1
    if case in ("hourly", "daily", "interrupted"):
        (job,) = op(a)["items"]
        assert (
            job["kind"] == "task"
            and job["state"] == "active"
            and job["session_id"] == "news"
        )
        assert [c["id"] for c in reply["actions"]] == [job["id"]]
        assert all(job["spec"].get(k) == v for k, v in expected.items() if k != "kind")
        if case == "hourly":
            calls = []

            def news(query, source, owner):
                calls.append((query, source))
                return []

            monkeypatch.setattr(signals, "headlines", news)
            wait_for_job(worker.once)
            assert calls == [("ETH", "Hacker News")]
    else:
        assert not reply["actions"] and not op(a)["items"]
    assert not op(b)["items"] and not signed_exchange[-1]
    assert not op(a)["trades"] and not op(b)["trades"]


@pytest.mark.parametrize("serial", [False, True])
@pytest.mark.parametrize("case", ["duplicate", "extra", "correction"])
def test_scheduled_proposals_keep_one_requested_job(
    clients, signed_exchange, monkeypatch, serial, case
):
    """Reject extra proposals and allow correction when the first was refused."""
    a = clients[0]
    q = "Set one hourly ETH news search on Hacker News."
    readings.read(monkeypatch, dict(act="new", task="none"))
    proposals = [NEWS, NEWS if case == "duplicate" else NEWS | dict(query="BTC")]
    if case == "correction":
        proposals.reverse()
    judged = []

    async def judge(question, earlier, proposal):
        judged.append(proposal["query"])
        return question == q and all(proposal.get(k) == v for k, v in NEWS.items())

    monkeypatch.setattr(intent, "judge", judge)
    steps = [prepare(**p) for p in proposals]
    model(monkeypatch, *(steps if serial else [steps]), "Noted.")
    reply = post(a, "chat", session_id="news", question=q)
    assert judged and "ETH" in judged
    if case == "correction":
        assert judged == ["BTC", "ETH"]
    (job,) = op(a)["items"]
    assert [c["id"] for c in reply["actions"]] == [job["id"]]
    assert job["kind"] == "task" and job["state"] == "active"
    assert all(job["spec"].get(k) == v for k, v in NEWS.items() if k != "kind")
    assert not reply["approval"] and not op(a)["trades"] and not signed_exchange[-1]
