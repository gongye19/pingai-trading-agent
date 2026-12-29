"""INT-04. OpenAI-compatible model wire, including GLM's stringified terms."""

import asyncio
import json

import httpx
import pytest

from app import database
from app.conversation import agent
from app.market import market_data
from tests.support.models import bars, feed, plan
from tests.support.workspace import op, post

# Capture the real adapter before the per-test offline reading fixture replaces it.
interpreter = pytest.importorskip(
    "app.conversation.interpreter",
    reason="Requires INT-02 S1",
    exc_type=ModuleNotFoundError,
)
real_read = interpreter.read

Q = "回测 GOOGL 过去45天，按前收跌3% 买入100美元，本金1000美元，持有2天。"
TERMS = {
    "symbols": [dict(ticker="GOOGL", quote="GOOGL")],
    "window": dict(days=45, quote="过去45天"),
    "side": dict(side="long", quote="买入"),
    "entry": dict(rule="跌3% 买入", direction="drops", pct=3, quote="跌3% 买入"),
    "basis": dict(kind="previous_close", quote="前收"),
    "amount": dict(value=100, unit="usd", quote="100美元"),
    "capital": dict(usd=1000, quote="本金1000美元"),
    "hold": dict(sessions=2, quote="持有2天"),
}


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def arguments(case):
    args = dict(act="new", market="unstated", task="strategy", terms=TERMS)
    raw = encode(TERMS)
    if case == "ask":
        return encode(
            args
            | {"terms": encode(TERMS | {"hold": {"to_end": True, "quote": "留到最后"}})}
        )
    if case in ("yes", "dup-confirm"):
        prefix = '"act":"cancel",' if case == "dup-confirm" else ""
        return (
            "{"
            + prefix
            + '"act":"confirm","market":"unstated","task":"strategy","terms":"{}"}'
        )
    if case == "other":
        return encode(dict(act="other", market="unstated", task="none", terms="{}"))
    if case == "nested-string":
        return encode(args | {"terms": {k: encode(v) for k, v in TERMS.items()}})
    if case == "dup-market":
        return '{"market":"spot",' + encode(args)[1:]
    if case == "dup-act":
        return '{"act":"cancel",' + encode(args)[1:]
    if case == "dup-terms":
        return '{"terms":{},' + encode(args)[1:]
    if case == "dup-inner":
        return encode(args).replace('"days":45', '"days":5,"days":45')
    if case == "broken-outer":
        return encode(args)[:-1]
    if case.startswith("str"):
        args["terms"] = {
            "str": raw,
            "str-good-stop": raw,
            "str-cutoff": raw,
            "str-invalid": raw[:-1],
            "str-dup": raw.replace('"days":45', '"days":5,"days":45'),
            "str-double": encode(raw),
            "str-incomplete": raw[:-2],
            "str-array": "[]",
            "str-extra": raw + "{}",
            "str-unknown": encode(TERMS | {"admin": True}),
        }[case]
    return encode(args)


def output(name, args):
    return dict(
        id="call-" + name, type="function", function=dict(name=name, arguments=args)
    )


def send(client, monkeypatch, case, question=Q, *, hold=2):
    """Count the interpreter separately from the main model and its tool result."""
    requests = []

    def respond(req):
        assert req.url.host == "fixture.invalid"
        assert req.url.path == "/v4/chat/completions"
        body = json.loads(req.content)
        tools = [t["function"]["name"] for t in body.get("tools", [])]
        reading = "reading" in tools
        role = "read" if reading else "main"
        requests.append(role)
        finish = "tool_calls"
        message = dict(role="assistant", content=None)
        if reading:
            if case == "truncated-json":
                return httpx.Response(
                    200,
                    headers={"content-type": "application/json"},
                    content=b'{"choices":[',
                )
            if case == "str-good-stop":
                finish = "stop"
            if case == "str-cutoff":
                finish = "length"
            if case == "null-finish":
                finish = None
            if case == "aborted":
                finish = "aborted"
            if case == "timeout":
                raise httpx.ReadTimeout("fixture")
            if case == "limit":
                return httpx.Response(429, json={"error": {"message": "fixture"}})
            if case in ("length", "content_filter"):
                finish = case
            args = arguments(case)
            if question == "确认" and case != "dup-confirm":
                args = arguments("yes")
            message["tool_calls"] = [output("reading", args)]
            if case == "duplicate-call":
                other = output(
                    "reading",
                    encode(dict(act="cancel", market="unstated", task="strategy")),
                )
                message["tool_calls"].append(other | dict(id="other"))
        elif case not in ("other", "ask") and requests.count("main") == 1:
            message["tool_calls"] = [
                output(
                    "propose_strategy", encode({"plan": plan(hold=hold).model_dump()})
                )
            ]
        else:
            finish = "stop"
            message["content"] = "Done."
        choice = dict(index=0, message=message, finish_reason=finish)
        if reading and case == "missing-finish":
            choice.pop("finish_reason")
        return httpx.Response(
            200,
            json=dict(
                id="fake",
                object="chat.completion",
                created=1,
                model="glm-5.4",
                choices=[choice],
            ),
        )

    http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    real = agent.glm
    monkeypatch.setattr(
        agent, "config", lambda: ("glm-5.4", "fixture", "https://fixture.invalid/v4")
    )
    monkeypatch.setattr(agent, "glm", lambda *args: real(*args, http))
    monkeypatch.setattr(
        agent,
        "assistant",
        lambda: agent.build(agent.glm(*agent.config()), agent.settings("glm-5.4")),
    )
    monkeypatch.setattr(interpreter, "read", real_read)
    monkeypatch.setattr(market_data, "series", feed(bars))
    try:
        reply = post(client, "chat", session_id="wire", question=question)
    finally:
        asyncio.run(http.aclose())
    assert requests.count("read") == 1, requests
    assert requests.count("main") == (1 if case in ("other", "ask") else 2), requests
    assert not reply["approval"] and not op(client)["trades"]
    return reply


def saved():
    with database.connect() as db:
        return db.execute("select * from task_drafts").fetchall()


@pytest.mark.parametrize(
    "case",
    [
        "truncated-json",
        "missing-finish",
        "null-finish",
        "aborted",
        "str-good-stop",
        "str-cutoff",
        "str-invalid",
        "nested-string",
        "object",
        "str",
        "length",
        "content_filter",
        "broken-outer",
        "dup-market",
        "dup-act",
        "dup-terms",
        "dup-inner",
        "str-dup",
        "str-double",
        "str-incomplete",
        "str-array",
        "str-extra",
        "str-unknown",
        "timeout",
        "limit",
        "duplicate-call",
    ],
)
def test_reading_http(clients, monkeypatch, case):
    a, b = clients
    reply = send(a, monkeypatch, case)
    drafts = saved()
    assert not op(b)["events"]
    if case in ("object", "str", "nested-string", "str-good-stop"):
        assert (
            reply["id"] and reply["plan"]["days"] == 45 and reply["plan"]["hold"] == 2
        )
        assert len(drafts) == 1 and drafts[0]["state"] == "started"
        assert str(drafts[0]["work_id"]) == reply["id"]
    else:
        assert not drafts and not reply["id"] and not op(a)["events"]


def test_text_turn_does_not_need_a_second_main_request(clients, monkeypatch):
    a, _ = clients
    reply = send(a, monkeypatch, "other", "Hello!")
    assert not reply["id"] and not saved() and not op(a)["events"]


@pytest.mark.parametrize(
    "bad",
    ["dup-confirm", "limit", "timeout", "str-cutoff", "missing-finish", "null-finish"],
)
def test_failed_read_cannot_claim_a_pending_version(clients, monkeypatch, bad):
    a, _ = clients
    # Each call gets a separate adapter, with the HTTP session and schema retained.
    with monkeypatch.context() as m:
        initial = send(a, m, "ask", Q.replace("持有2天", "留到最后"))
    before = saved()
    (pending,) = before
    assert not initial["id"] and pending["offered"] == pending["version"]
    with monkeypatch.context() as m:
        failed = send(a, m, bad, "确认", hold=45)
    assert not failed["id"] and saved() == before and not op(a)["events"]
    with monkeypatch.context() as m:
        success = send(a, m, "yes", "确认", hold=45)
    (row,) = saved()
    assert row["state"] == "started" and str(row["work_id"]) == success["id"]
    assert success["plan"]["hold"] == 45
