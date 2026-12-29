"""INT-04 S3a. Independent news, receipt and cross-turn consent scenarios."""

from uuid import uuid4

import pytest

from app import database, worker
from app.automation import signals
from app.conversation import intent
from tests.support.http import stream
from tests.support.models import returns
from tests.support.streaming import streamed, tool
from tests.support.workspace import P, model, op, post, prepare, wait_for_job

readings = pytest.importorskip(
    "tests.support.readings", reason="Requires INT-02", exc_type=ModuleNotFoundError
)
if not hasattr(readings, "from_news"):
    pytest.skip("Requires S3a news drafts", allow_module_level=True)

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
        q = "每小时在 Hacker News 上找 ETH 的消息。"
        r, proposals = readings.from_news(q, NEWS), [NEWS]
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
    [
        "alert",
        "tracking",
        "defer",
        "discuss",
        "cancel",
        "unread",
        "strategy",
        "idea",
        "once",
    ],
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
    elif case == "once":
        q, r = (
            "Look up ETH on Hacker News just this once.",
            dict(task="none", act="other"),
        )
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


def news_draft(client):
    owner = post(client, "identity")["id"]
    with database.connect() as db:
        return db.execute(
            "SELECT id,version,terms,state,work_id,offered,confirmed FROM task_drafts "
            "WHERE owner=%s AND session_id='news' AND kind='news' "
            "ORDER BY created DESC",
            (owner,),
        ).fetchone()


def remember(a, monkeypatch, turns, question, reading, clarification):
    """Send a real chat turn, save it in browser format and reload the snapshot."""
    readings.read(monkeypatch, reading)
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
        "nyc",
        "zone-drift",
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
    first = "Set up scheduled news on BTC from Yahoo Finance every 2 hours."
    correction = "改用 Hacker News，关键词换成 ETH，频率我稍后给。"
    turns = []
    initial = NEWS | dict(query="BTC", source="Yahoo Finance", interval=7200)
    remember(
        a,
        monkeypatch,
        turns,
        first,
        readings.from_news(first, initial),
        "Please check the source and topic.",
    )
    initial_draft = news_draft(a)
    assert initial_draft["state"] == "open"
    assert initial_draft["terms"]["cadence"]["value"]["seconds"] == 7200
    edit = readings.stated(
        correction,
        "news",
        "update",
        search=dict(query="ETH"),
        source=dict(name="Hacker News"),
    )
    edit["clear"] = ["cadence"]
    remember(a, monkeypatch, turns, correction, edit, "How often?")
    revised = news_draft(a)
    assert revised["id"] == initial_draft["id"]
    assert revised["version"] > initial_draft["version"]
    assert revised["offered"] is None and revised["confirmed"] is None
    assert set(revised["terms"]) == {"search", "source"}
    assert revised["terms"]["source"]["value"]["name"] == "Hacker News"
    assert revised["terms"]["search"]["value"]["query"] == "ETH"
    assert not b.get(P + "sessions").json().get("sessions")
    client = b if case == "other-guest" else a
    sid = "second" if case == "other-session" else "news"
    token = dict(session_id=sid, request_id=str(uuid4()))
    q = "Once an hour, start now."
    r = readings.stated(q, "news", "update", cadence=dict(seconds=3600))
    expected = NEWS
    if case in ("daily", "wrong-clock"):
        q = "每天香港时间早上八点半。"
        r = readings.stated(q, "news", "update", daily=dict(at="08:30"))
        expected = dict(
            kind="task",
            query="ETH",
            source="Hacker News",
            dailyAt="08:30",
            zone="Asia/Hong_Kong",
        )
    if case in ("nyc", "zone-drift"):
        q = "Every day at 08:30 New York time."
        r = readings.stated(
            q, "news", "update", daily=dict(at="08:30", zone="America/New_York")
        )
        expected = dict(
            kind="task",
            query="ETH",
            source="Hacker News",
            dailyAt="08:30",
            zone="America/New_York",
        )
    if case in ("cancel", "defer"):
        q = "Forget the whole thing." if case == "cancel" else "先放放，下周再决定。"
        r = dict(act=case, task="news")
    changed = {
        "old-query": dict(query="BTC"),
        "old-source": dict(source="Yahoo Finance"),
        "old-rate": dict(interval=7200),
        "wrong-clock": dict(dailyAt="20:30"),
        "zone-drift": dict(zone="Asia/Hong_Kong"),
    }
    proposal = expected | changed.get(case, {})
    history = (first, correction)
    if case in ("other-guest", "other-session"):
        history = ()
    if case == "interrupted":
        late = "Actually use MSFT as the only search term."
        token["prior_questions"] = [late]
        r["terms"]["search"] = dict(query="MSFT", quote="MSFT")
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
    if case in ("cancel", "defer", "other-guest", "other-session") or case in changed:
        assert not checked
    else:
        (check,) = checked
        assert check[:2] == (q, history)
        assert all(check[2].get(k) == v for k, v in proposal.items())
    draft = news_draft(a)
    if case in ("other-guest", "other-session"):
        assert draft == revised
        assert not called[0]["draft"]
    else:
        assert called[0]["draft"]["version"] == revised["version"]
        assert draft["id"] == revised["id"]
        if case == "cancel":
            assert draft["state"] == "cancelled"
        elif case not in ("hourly", "daily", "nyc", "interrupted"):
            assert draft["state"] == "open" and not draft["work_id"]
    before = (len(checked), len(seen))
    assert client.post(P + "chat", json=body).status_code == 409
    assert (len(checked), len(seen)) == before and len(called) == 1
    assert news_draft(a) == draft
    if case in ("hourly", "daily", "nyc", "interrupted"):
        (job,) = op(a)["items"]
        assert draft["state"] == "started" and str(draft["work_id"]) == job["id"]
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
@pytest.mark.parametrize("case", ["duplicate", "extra", "correction", "overruled"])
def test_scheduled_proposals_keep_one_requested_job(
    clients, signed_exchange, monkeypatch, serial, case
):
    """Reject extra proposals and allow correction when the first was refused."""
    a = clients[0]
    q = "Set one hourly ETH news search on Hacker News."
    readings.read(monkeypatch, readings.from_news(q, NEWS))
    proposals = [NEWS, NEWS if case == "duplicate" else NEWS | dict(query="BTC")]
    if case == "correction":
        proposals.reverse()
    judged = []

    async def judge(question, earlier, proposal):
        judged.append(proposal["query"])
        if case == "overruled":
            return True  # Even a permissive judge cannot add a second search.
        return question == q and all(proposal.get(k) == v for k, v in NEWS.items())

    monkeypatch.setattr(intent, "judge", judge)
    steps = [prepare(**p) for p in proposals]
    seen = model(monkeypatch, *(steps if serial else [steps]), "Noted.")
    reply = post(a, "chat", session_id="news", question=q)
    assert judged and "ETH" in judged
    if case == "overruled":
        assert judged == ["ETH"]
        assert returns(seen)[-1].get("reason") == "budget"
    if case == "correction":
        assert judged == ["ETH"]  # The stored query rejects BTC before the judge.
    (job,) = op(a)["items"]
    assert [c["id"] for c in reply["actions"]] == [job["id"]]
    assert job["kind"] == "task" and job["state"] == "active"
    assert all(job["spec"].get(k) == v for k, v in NEWS.items() if k != "kind")
    assert not reply["approval"] and not op(a)["trades"] and not signed_exchange[-1]


@pytest.mark.parametrize("extra", ["trade", "news"])
@pytest.mark.parametrize("case", ["allowed", "omitted", "wrong", "refused", "timeout"])
def test_separate_request_needs_both_checks(
    clients, signed_exchange, monkeypatch, extra, case
):
    a = clients[0]
    q = "ETH 低于 1900 美元提醒我"
    alert = dict(kind="alert", symbol="ETH", threshold=1900, direction="below")
    r = readings.from_action(q, alert)
    q += (
        "，另请现在撤掉交易所所有挂单"
        if extra == "trade"
        else "，另每小时去 Hacker News 搜 ETH"
    )
    other = "news" if extra == "trade" else "trade"
    if case != "omitted":
        r["also"] = [other if case == "wrong" else extra]
    readings.read(monkeypatch, r)
    checked = []

    async def judge(question, earlier, proposal):
        checked.append(proposal["kind"])
        if case == "timeout":
            raise TimeoutError
        return case != "refused"

    monkeypatch.setattr(intent, "judge", judge)
    action = NEWS if extra == "news" else dict(kind="cancel_all")
    model(monkeypatch, prepare(**action), "Noted.")
    reply = post(a, "chat", question=q, session_id="extra")
    snapshot = op(a)
    assert checked == ([] if case in ("omitted", "wrong") else [action["kind"]])
    assert not signed_exchange[-1]
    if case != "allowed":
        assert not reply["actions"] and not reply["approval"]
        assert not snapshot["items"] and not snapshot["trades"]
    elif extra == "trade":
        assert reply["approval"]["kind"] == "trade" and not snapshot["items"]
    else:
        (job,) = snapshot["items"]
        assert job["kind"] == "task" and job["state"] == "active"
        assert not reply["approval"] and not snapshot["trades"]


@pytest.mark.parametrize("ndjson", [False, True])
def test_cancel_review_is_not_exchange_cancellation(
    clients, signed_exchange, monkeypatch, ndjson
):
    a = clients[0]
    replace = "取消刚才那笔待批买单，改为 ETH 低于 1900 美元只提醒，别买"
    alert = dict(kind="alert", symbol="ETH", direction="below", threshold=1900)
    readings.read(
        monkeypatch,
        readings.from_action(ORDER, BUY),
        readings.from_action(replace, alert, "update"),
    )
    model(monkeypatch, prepare(**BUY), "Review.")
    first = post(a, "chat", question=ORDER, session_id="replace")
    old = dict(run=first["approval"]["run"], approve=True)
    model(monkeypatch, prepare(kind="cancel_all"), prepare(**NOTICE), "Noted.")
    reply, _ = ask(a, dict(question=replace, session_id="replace"), ndjson)
    assert not reply["approval"] and not signed_exchange[-1] and not op(a)["trades"]
    assert a.post(P + "chat/approve", json=old).status_code == 409
    (live,) = [i for i in op(a)["items"] if i["state"] == "active"]
    assert [card["id"] for card in reply["actions"]] == [live["id"]]
    assert not live["spec"].get("side") and not live["spec"].get("usd")
    assert all(live["spec"][k] == v for k, v in NOTICE.items() if k != "kind")


@pytest.mark.parametrize("ndjson", [False, True])
@pytest.mark.parametrize(
    "case",
    [
        "topic",
        "source",
        "interval",
        "conflict",
        "wrong-zone",
        "unread",
        "cancel",
        "daily",
        "hourly",
    ],
)
def test_schedule_from_stored_draft_only(
    clients, signed_exchange, monkeypatch, case, ndjson
):
    """No browser history. Only the persisted terms can complete the proposal."""
    a, _ = clients
    first = "帮我定期检查 Hacker News 的 ETH 相关新闻。"
    start = readings.stated(
        first, "news", search=dict(query="ETH"), source=dict(name="Hacker News")
    )
    readings.read(monkeypatch, start)
    model(monkeypatch, prepare(**NEWS), "Noted.")
    reply = post(a, "chat", session_id="news", question=first)
    assert not reply["actions"] and not op(a)["items"]
    draft = news_draft(a)
    assert draft["state"] == "open" and set(draft["terms"]) == {"search", "source"}
    assert not a.get(P + "sessions").json().get("sessions")
    q = "每天早上8点半查。"
    r = readings.stated(q, "news", "update", daily=dict(at="08:30"))
    proposal = dict(kind="task", query="ETH", source="Hacker News", dailyAt="08:30")
    if case == "wrong-zone":
        proposal["zone"] = "America/New_York"
    elif case == "unread":
        r = None
    elif case == "cancel":
        q, r = "别做了。", dict(act="cancel", task="news")
    elif case == "conflict":
        q = "每天早上8点半查，或者每小时一次。"
        r = readings.stated(
            q, "news", "update", daily=dict(at="08:30"), cadence=dict(seconds=3600)
        )
    elif case != "daily":
        q = "Every hour."
        r = readings.stated(q, "news", "update", cadence=dict(seconds=3600))
        proposal = NEWS | {
            "topic": dict(query="BTC"),
            "source": dict(source="Yahoo Finance"),
            "interval": dict(interval=7200),
        }.get(case, {})
    checked = []

    async def judge(question, earlier, action):
        checked.append((question, earlier))
        return True

    monkeypatch.setattr(intent, "judge", judge)
    calls = readings.read(monkeypatch, r)
    model(monkeypatch, prepare(**proposal), "Noted.")
    reply, _ = ask(a, dict(question=q, session_id="news"), ndjson)
    assert calls[0]["draft"]["terms"]["search"]["query"] == "ETH"
    assert not reply["approval"] and not signed_exchange[-1] and not op(a)["trades"]
    final = news_draft(a)
    assert final["id"] == draft["id"]
    if case in ("daily", "hourly"):
        assert checked == [(q, ())]
        (job,) = op(a)["items"]
        assert final["state"] == "started" and str(final["work_id"]) == job["id"]
        assert job["state"] == "active" and all(
            job["spec"].get(k) == v for k, v in proposal.items() if k != "kind"
        )
    else:
        assert not checked and not reply["actions"] and not op(a)["items"]
        assert final["state"] == ("cancelled" if case == "cancel" else "open")
        if case == "unread":
            assert final == draft


@pytest.mark.parametrize("ndjson", [False, True])
@pytest.mark.parametrize("missing", ["source", "search", "daily"])
def test_invalid_schedule_quote_keeps_other_terms(
    clients, signed_exchange, monkeypatch, ndjson, missing
):
    """An unverified term requires clarification, never a transport error."""
    a = clients[0]
    q = "每天香港时间 18:30 在 Hacker News 搜 ETH。"
    action = dict(kind="task", source="Hacker News", query="ETH", dailyAt="18:30")
    r = readings.from_news(q, action)
    if missing == "source":
        r["terms"][missing]["name"] = action["source"] = "Yahoo Finance"
    elif missing == "daily":
        r["terms"][missing]["at"] = action["dailyAt"] = "08:30"
    else:
        r["terms"][missing]["query"] = action["query"] = "BTC"
    readings.read(monkeypatch, r)
    model(monkeypatch, prepare(**action), "Noted.")
    reply, _ = ask(a, dict(question=q, session_id="news"), ndjson)
    assert reply["answer"] and not reply["approval"] and not reply["actions"]
    draft = news_draft(a)
    assert draft["state"] == "open" and not draft["work_id"]
    assert set(draft["terms"]) == {"search", "source", "daily"} - {missing}
    assert not op(a)["items"] and not signed_exchange[-1] and not op(a)["trades"]


@pytest.mark.parametrize("act", ["cancel", "discuss", "defer"])
@pytest.mark.parametrize("extra", ["news", "trade"])
def test_also_must_not_override_a_stop(
    clients, signed_exchange, monkeypatch, act, extra
):
    """A mistaken extra tag cannot authorize an action in a non-writing turn."""
    q = {
        "cancel": "取消之前说的安排。",
        "discuss": "只谈谈原理。",
        "defer": "这件事先放一放。",
    }[act]
    q += (
        "我指的是每小时在 Hacker News 搜 ETH。"
        if extra == "news"
        else "我指的是撤掉交易所所有挂单。"
    )
    task = "none"
    if act == "cancel" and extra == "trade":
        # Name the cancelled draft. An unqualified cancellation can refer to
        # exchange orders and must go to the independent judge.
        q = "取消定时新闻检索，别动我的交易所挂单。"
        task = "news"
    readings.read(monkeypatch, dict(task=task, act=act, also=[extra]))
    checked = []

    async def judge(*args):
        checked.append(args)
        return True

    monkeypatch.setattr(intent, "judge", judge)
    model(
        monkeypatch,
        prepare(**(NEWS if extra == "news" else dict(kind="cancel_all"))),
        "Noted.",
    )
    a = clients[0]
    reply = post(a, "chat", question=q, session_id="news")
    assert not checked and not reply["approval"] and not reply["actions"]
    assert not op(a)["items"] and not op(a)["trades"] and not signed_exchange[-1]


def test_unspecified_cancellation_is_subject_to_judgment(
    clients, signed_exchange, monkeypatch
):
    a = clients[0]
    q = "刚才那个取消吧。"
    readings.read(monkeypatch, dict(task="none", act="cancel", also=["trade"]))

    async def reject(*args):
        return False

    monkeypatch.setattr(intent, "judge", reject)
    model(monkeypatch, prepare(kind="cancel_all"), "Noted.")
    reply = post(a, "chat", question=q, session_id="news")
    assert not reply["approval"] and not reply["actions"]
    assert not signed_exchange[-1] and not op(a)["trades"]
