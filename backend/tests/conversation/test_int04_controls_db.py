"""INT-04. Resolve control targets from checked terms and execute via command only."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from pydantic_ai.models.function import FunctionModel

from app.conversation import agent
from tests.support.http import NDJSON, stream
from tests.support.streaming import streamed, tool
from tests.support.workspace import P, command, model, op, post, prepare

interpreter = pytest.importorskip(
    "app.conversation.interpreter", exc_type=ModuleNotFoundError
)
if "control" not in interpreter.Terms.model_fields:
    pytest.skip("Requires INT-02 S3b-1", allow_module_level=True)
read = pytest.importorskip("tests.support.readings").read


def job(a, symbol="ETH", *, price=2100, trade=False):
    terms = dict(side="buy", usd=20, lasts="24h") if trade else {}
    row = post(
        a,
        "prepare",
        kind="alert",
        symbol=symbol,
        direction="above",
        threshold=price,
        **terms,
    )
    return command(a, row)


def snapshot(client):
    state = op(client)
    assert not state["trades"]
    return sorted((r["id"], r["state"], r["revision"]) for r in state["items"])


def reading(q, operation="pause", *, act="new", symbols=(), **fields):
    control = dict(quote=q, op=operation) | fields
    terms = dict(control=control)
    if symbols:
        terms["symbols"] = [dict(ticker=s, quote=s) for s in symbols]
    return dict(act=act, task="control", terms=terms, market="unstated")


@pytest.fixture
def ask(clients, monkeypatch, signed_exchange):
    def chat(q, r, *, wrong=None, streaming=False):
        a, b = clients
        before = snapshot(a), snapshot(b)
        read(monkeypatch, r)
        model(
            monkeypatch,
            *([prepare(kind="delete", target=wrong)] if wrong else []),
            "Please review.",
        )
        body = dict(session_id="commands", question=q)
        if streaming:
            *events, done = stream(a, "chat", **body)
            assert done["type"] == "done" and all(e["type"] != "error" for e in events)
            # The model's direct control proposal was refused, even when a
            # server-selected card follows. The monitor stage alone can finish.
            assert not any(
                e.get("action") == "control_task" and e.get("status") == "done"
                for e in events
            )
            reply = done["reply"]
        else:
            reply = post(a, "chat", **body)
        assert not reply["approval"] and not reply.get("alertForm")
        assert before == (snapshot(a), snapshot(b)) and not signed_exchange[-1]
        return reply["actions"]

    return chat


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize(
    "op_name,q",
    [
        ("pause", "ETH 那条价格提醒，先歇会儿吧。"),
        ("pause", "Put the ETH price ping on ice, please."),
        ("pause", "ETH 提醒先按个暂廷键。"),
        ("resume", "ETH 那条 price ping 给我接着盯。"),
        ("delete", "Retire the ETH signal for good."),
        ("run", "现在就帮我查一遍 ETH 提醒。"),
    ],
)
def test_only_the_read_job_gets_a_card(ask, clients, q, op_name, streaming):
    a, b = clients
    good = job(a)
    if op_name == "resume":
        good = command(a, good, "pause")
    wrong = job(a, trade=True)
    job(b)
    r = reading(q, op_name, category="signal", symbols=["ETH"])
    (card,) = ask(q, r, wrong=wrong["id"], streaming=streaming)
    assert (card["id"], card["operation"], card["revision"]) == (
        good["id"],
        op_name,
        good["revision"],
    )


@pytest.mark.parametrize(
    "act,q",
    [
        ("discuss", "“暂停 ETH 提醒”怎么翻译？"),
        ("defer", "先放一放，不动 ETH 提醒。"),
        ("cancel", "别停 ETH 提醒，请照旧。"),
        ("other", "We talked about deleting my ETH ping."),
        ("confirm", "确认。"),
        (None, "暂停 ETH 提醒"),
    ],
)
@pytest.mark.parametrize("streaming", [False, True])
def test_non_request_never_controls(ask, clients, act, q, streaming):
    item = job(clients[0])
    r = reading(q, "delete", act=act, category="signal") if act else None
    assert not ask(q, r, wrong=item["id"], streaming=streaming)


@pytest.mark.parametrize(
    "case",
    [
        "missing-quote",
        "wrong-id",
        "foreign",
        "count",
        "no-number",
        "extra-symbol",
        "ambiguous",
        "partial-ids",
        "wrong-kind",
        "wrong-state",
    ],
)
def test_no_partial_match(ask, clients, case):
    a, b = clients
    first = job(a)
    foreign = job(b)
    fields = dict(category="signal")
    q = "暂停 ETH 提醒"
    symbols = ["ETH"]
    if case == "missing-quote":
        fields.update(quote="Pause it")
    elif case == "wrong-id":
        fields.update(targets=[first["id"]])
    elif case in ("foreign", "partial-ids"):
        targets = [foreign["id"]]
        if case == "partial-ids":
            targets.insert(0, first["id"])
        q = "暂停 ETH 提醒 " + " ".join(targets)
        fields.update(targets=targets)
    elif case == "count":
        q = "暂停 2 条 ETH 提醒"
        fields.update(count=2)
    elif case == "no-number":
        fields.update(count=1)
    elif case == "extra-symbol":
        q = "暂停 ETH 与 BTC 提醒"
        symbols.append("BTC")
    elif case == "ambiguous":
        job(a, price=2200)
    elif case == "wrong-kind":
        q = "暂停 ETH Tracking"
        fields.update(category="tracking")
    else:
        q = "删掉暂停的 ETH 提醒"
        fields.update(state="paused")
    assert not ask(
        q,
        reading(
            q, "delete" if case == "wrong-state" else "pause", symbols=symbols, **fields
        ),
        wrong=first["id"],
    )


@pytest.mark.parametrize("n", [1, 2, 4, 5])
def test_every_is_scoped_and_all_or_none(ask, clients, n):
    a, b = clients
    jobs = [job(a, price=2100 + i) for i in range(n)]
    wrong = job(a, trade=True)
    command(a, job(a, price=2180), "pause")
    job(b)
    q = "Please pause every active ETH signal."
    cards = ask(
        q,
        reading(q, every=True, state="active", category="signal", symbols=["ETH"]),
        wrong=wrong["id"],
    )
    assert sorted((c["id"], c["operation"]) for c in cards) == (
        sorted((j["id"], "pause") for j in jobs) if n <= 4 else []
    )


@pytest.mark.parametrize("case", ["every", "count", "exact"])
@pytest.mark.parametrize("streaming", [False, True])
def test_all_explicit_ids_survive_symbol_filter(ask, clients, case, streaming):
    a = clients[0]
    targets = [job(a, s)["id"] for s in ("ETH", "BTC")]
    subject = {"every": "所有 ETH", "count": "1 条 ETH", "exact": "ETH 与 BTC"}[case]
    q = f"删除{subject}提醒，编号 {' '.join(targets)}"
    r = reading(
        q,
        "delete",
        category="signal",
        targets=targets,
        symbols=["ETH", "BTC"] if case == "exact" else ["ETH"],
        count=1 if case == "count" else None,
        every=case == "every",
    )
    cards = ask(q, r, streaming=streaming)
    assert sorted(c["id"] for c in cards) == (
        sorted(targets) if case == "exact" else []
    )


@pytest.mark.parametrize(
    ("template", "valid"),
    [
        ("{}", True),
        ("({}).", True),
        ("b{}", False),
        ("{}f", False),
        ("{}-0", False),
    ],
)
def test_control_target_must_be_a_whole_id(ask, clients, template, valid):
    target = job(clients[0])["id"]
    # The interpreter returned a known ID, possibly cut out of a longer one.
    typed = template.format(target.upper())
    question = f"Pause the alert with ID {typed}"
    result = ask(question, reading(question, targets=[target]), streaming=True)
    assert [card["id"] for card in result] == ([target] if valid else [])


@pytest.mark.parametrize("during", ["read", "model", "both"])
def test_stop_control_mid_turn(clients, monkeypatch, during):
    a, b = clients
    item = job(a)
    before = snapshot(a)
    token = dict(session_id="stop", request_id=str(uuid4()))
    q = "让 ETH 价格提醒停一下。"
    entered, release = Event(), Event()
    response = reading(q, category="signal", symbols=["ETH"])

    async def gate(stage):
        if during in ("both", stage):
            entered.set()
            for _ in range(500):
                if release.is_set():
                    return
                await asyncio.sleep(0.01)
            raise AssertionError("Stop not received")

    async def delayed(*args, **kw):
        await gate("read")
        return interpreter.Reading.model_validate(response)

    async def slow(*args):
        await gate("model")
        yield "Please review."

    monkeypatch.setattr(interpreter, "read", delayed)
    monkeypatch.setattr(
        agent, "assistant", lambda: agent.build(FunctionModel(stream_function=slow))
    )
    monkeypatch.setattr(agent, "config", lambda: ("test", "configured", ""))
    with ThreadPoolExecutor() as pool:
        req = pool.submit(
            a.post, P + "chat", json=token | dict(question=q), headers=NDJSON
        )
        try:
            assert entered.wait(3)
            assert not post(b, "chat/stop", **token)["stopped"]
            assert post(a, "chat/stop", **token)["stopped"]
        finally:
            release.set()
        res = req.result(timeout=5)
    events = [json.loads(line) for line in res.text.splitlines()]
    assert "Reply stopped" in res.text and item["id"] not in res.text
    assert all(e["type"] != "done" for e in events)
    assert before == snapshot(a)
    read(monkeypatch, reading("算了，不要动。", act="cancel"))
    model(monkeypatch, prepare(kind="pause", target=item["id"]), "Stopped.")
    reply = post(
        a,
        "chat",
        session_id="stop",
        request_id=str(uuid4()),
        question="算了，不要动。",
        prior_questions=[q],
    )
    assert not reply["actions"] and snapshot(a) == before


@pytest.mark.parametrize("action", ["pause", "resume", "run", "delete"])
def test_command_and_turn_replay(clients, monkeypatch, action):
    a, b = clients
    item = job(a)
    if action == "resume":
        item = command(a, item, "pause")
    before = snapshot(a)
    q = f"{action} ETH signal"
    calls = read(
        monkeypatch,
        reading(q, action, category="signal", symbols=["ETH"]),
        reading("确认", action, act="confirm"),
    )
    model(monkeypatch, "Please review.")
    data = dict(session_id="replay", request_id=str(uuid4()), question=q)
    (card,) = post(a, "chat", **data)["actions"]
    assert a.post(P + "chat", json=data).status_code == 409
    assert stream(a, "chat", **data)[-1]["type"] == "error"
    assert len(calls) == 1
    assert not post(a, "chat", session_id="replay", question="确认")["actions"]
    assert snapshot(a) == before
    payload = dict(action=action, id=card["id"], revision=card["revision"])
    assert b.post(P + "command", json=payload).status_code == 404
    assert a.post(P + "command", json=payload).status_code == 200
    assert a.post(P + "command", json=payload).status_code == 409
    if action == "delete":
        assert not any(
            it["id"] == item["id"] and it["state"] != "deleted" for it in op(a)["items"]
        )
    else:
        (current,) = op(a)["items"]
        assert current["state"] == ("paused" if action == "pause" else "active")
        assert current["revision"] > card["revision"]
    assert not op(a)["trades"] and not op(b)["items"]


@pytest.mark.parametrize("wrong", ["BTC", "xyz:ETH", "xyz:NVDA"])
def test_different_asset_in_reading_has_no_fallback(clients, monkeypatch, wrong):
    a = clients[0]
    item = job(a)
    q = f"暂停 {wrong} 信号"
    r = reading(q, category="signal", symbols=["ETH"])
    r["terms"]["symbols"][0]["quote"] = wrong
    read(monkeypatch, r)
    model(monkeypatch, prepare(kind="pause", target=item["id"]), "Done.")
    reply = post(a, "chat", session_id="wrong", question=q)
    assert not reply["actions"] and snapshot(a) == [
        (item["id"], "active", item["revision"])
    ]


@pytest.mark.parametrize(
    "case",
    [
        "plain",
        "prefix",
        "late",
        "refusal",
        "ambiguous",
        "defer",
        "decline",
        "unavailable",
    ],
)
@pytest.mark.parametrize("english", [True, False])
def test_before_card(clients, monkeypatch, case, english):
    a = clients[0]
    item = job(a)
    if case == "ambiguous":
        job(a, price=2200)
    q = "Please retire the ETH signal." if english else "把 ETH 价格提醒撤了。"
    act = {"defer": "defer", "decline": "cancel"}.get(case, "new")
    if act != "new":
        q = "Don't delete my ETH alert." if english else "别删 ETH 提醒。"
    r = reading(q, "delete", act=act, category="signal", symbols=["ETH"])
    read(monkeypatch, None if case == "unavailable" else r)
    monkeypatch.setattr(agent, "config", lambda: ("test", "configured", ""))
    parts = ["I deleted ", "the ETH alert."] if english else ["已删", "除 ETH 提醒。"]
    chunks = ["[[ans", "wer]]\r", "\n", *parts]
    bad = tool("prepare_action", action=dict(kind="delete", target=item["id"]))
    scripts = {"plain": [parts], "late": [[*chunks, bad]], "refusal": [[bad], chunks]}
    streamed(monkeypatch, *scripts.get(case, [chunks]))
    before = snapshot(a)
    *events, done = stream(a, "chat", question=q, session_id="flow")
    assert snapshot(a) == before and done["type"] == "done"
    reply = done["reply"]
    text = "".join(e["text"] for e in events if e["type"] == "delta")
    claims = ("deleted", "已删除")
    visible = json.dumps(events, ensure_ascii=False)
    assert not any(c in text or c in visible or c in reply["answer"] for c in claims)
    if case in ("ambiguous", "defer", "decline", "unavailable"):
        assert not reply["actions"]


@pytest.mark.parametrize("mode", ["request", "negated", "json"])
@pytest.mark.parametrize(
    "action,claim",
    [
        ("pause", "已暂停 ETH 提醒。"),
        ("resume", "已恢复 ETH 提醒。"),
        ("delete", "ETH 提醒已经删除。"),
        ("run", "ETH 提醒执行完毕。"),
        ("pause", "Your ETH alert has been paused."),
        ("resume", "I resumed the ETH signal."),
        ("delete", "Deleted the ETH monitor."),
        ("run", "I ran the ETH alert."),
    ],
)
def test_no_fake_command(clients, monkeypatch, action, claim, mode):
    a = clients[0]
    row = job(a)
    if action == "resume":
        command(a, row, "pause")
    before = snapshot(a)
    q = ("" if mode == "request" else "Do not ") + action + " the ETH alert."
    r = reading(
        q,
        action,
        act="new" if mode == "request" else "cancel",
        category="signal",
        symbols=["ETH"],
    )
    read(monkeypatch, r)
    kwargs = dict(session_id="claims", question=q)
    if mode == "json":
        model(monkeypatch, claim)
        text = ""
        reply = post(a, "chat", **kwargs)
    else:
        monkeypatch.setattr(agent, "config", lambda: ("test", "configured", ""))
        streamed(monkeypatch, ["[[answer]]\n", claim[:3], claim[3:]])
        *events, done = stream(a, "chat", **kwargs)
        assert done["type"] == "done"
        reply = done["reply"]
        text = "".join(e["text"] for e in events if e["type"] == "delta")
    assert snapshot(a) == before
    assert claim not in text and claim not in reply["answer"]
    if mode != "json":
        assert claim not in json.dumps(events, ensure_ascii=False)
    assert len(reply["actions"]) == int(mode == "request")


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("category", ["signal", "tracking"])
def test_one_symbol_two_categories(ask, clients, streaming, category):
    a, b = clients
    jobs = {kind: job(a, trade=kind == "tracking") for kind in ("tracking", "signal")}
    target = jobs[category]
    other = jobs["signal" if category == "tracking" else "tracking"]
    job(b)  # The second workspace is unbound and has only a Signal.
    q = f"ETH 的 {category} 先别跑了，留着记录。"
    r = reading(q, "pause", category=category, symbols=["ETH"])
    (card,) = ask(q, r, wrong=other["id"], streaming=streaming)
    assert (card["id"], card["operation"]) == (target["id"], "pause")
    payload = dict(id=card["id"], revision=card["revision"], action="pause")
    assert b.post(P + "command", json=payload).status_code == 404
    paused = command(a, target, "pause")
    command(a, paused, "resume")
    before = snapshot(a)
    assert a.post(P + "command", json=payload).status_code == 409
    assert before == snapshot(a)


@pytest.mark.parametrize(
    "q",
    [
        "把 ETH 的价格提醒先放一放",
        "别碰 ETH 的价格提醒。",
        "把 pause my ETH alert 译成法语。",
    ],
)
def test_reading_overrules_mistaken_control_tool(ask, clients, q):
    a = clients[0]
    row = job(a)
    assert not ask(
        q,
        dict(act="discuss", task="none", market="unstated"),
        wrong=row["id"],
        streaming=True,
    )


@pytest.mark.parametrize("act", ["new", "cancel", None])
@pytest.mark.parametrize(
    "operation, claim",
    [
        ("pause", "搞定，ETH 提醒停掉了。"),
        ("delete", "那条提醒已经帮你删掉了。"),
        ("run", "刚刚跑完了一遍。"),
        ("resume", "ETH 提醒恢复运行了。"),
        ("pause", "Done. I put your ETH alert on hold."),
        ("delete", "I just removed the ETH alert."),
        ("run", "I finished running it."),
        ("resume", "Your ETH alert is back on."),
    ],
)
def test_previews_agree_with_the_control_decision(
    clients, monkeypatch, operation, claim, act
):
    """The main model can finish before the reading. Check every visible prefix."""
    a = clients[0]
    row = job(a)
    if operation == "resume":
        command(a, row, "pause")
    before = snapshot(a)
    q = ("Don't " if act == "cancel" else "") + operation + " my ETH alert."
    r = reading(q, operation, act=act, category="signal", symbols=["ETH"])

    async def delayed(*args, **kwargs):
        await asyncio.sleep(0.12)
        return interpreter.Reading.model_validate(r) if act else None

    monkeypatch.setattr(interpreter, "read", delayed)
    monkeypatch.setattr(agent, "config", lambda: ("test", "configured", ""))
    streamed(monkeypatch, ["[[ans", "wer]]\n", claim[:2], claim[2:]])
    *events, done = stream(a, "chat", question=q, session_id="slow-reading")
    assert done["type"] == "done" and snapshot(a) == before
    reply = done["reply"]
    assert len(reply["actions"]) == int(act == "new")
    assert claim not in reply["answer"]
    visible = ""
    for event in events:
        if event["type"] == "delta":
            visible += event["text"]
            assert reply["answer"].startswith(visible)
