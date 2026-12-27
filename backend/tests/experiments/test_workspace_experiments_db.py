"""The cross-session review reads only the requesting account's finished research."""

import json
from unittest.mock import Mock

import pytest

from app.automation import work
from app.conversation import tools as reads
from app.experiments.replay import replay
from tests.support.models import bars, call, plan, returns
from tests.support.workspace import model, op, post, prepare, wait_for_job

REVIEW = "请跨会话复盘我之前完成的想法和策略回测，比较结果。"


def add(owner, kind, days):
    spec = (
        dict(
            title="GOOGL idea",
            hypothesis="GOOGL rose",
            symbols=["GOOGL"],
            days=days,
            method="Compare the closing prices",
        )
        if kind == "idea"
        else plan(days=days).model_dump()
    )
    row = work.add(owner, kind, spec, "source")
    work.change(owner, row["id"], "start")
    return str(row["id"])


def complete(owner, kind, days, label):
    key = add(owner, kind, days)
    job = wait_for_job(work.claim)
    assert str(job["id"]) == key
    if kind == "idea":
        report = dict(
            verdict="supported", summary=label, period=f"{days} days", figures=[]
        )
    else:
        report = replay(plan(days=days), bars())
    # Raw provider data should not enter a bounded research summary.
    assert work.finish(
        job, report | {"privateNote": "RAW_FIXTURE_516"}, terminal="completed"
    )
    return key


def test_workspace_review_is_bounded_by_owner_kind_and_completion(clients, monkeypatch):
    a, b = clients
    owner, other = [post(c, "identity")["id"] for c in clients]
    expected = {}
    other_keys = set()
    for kind, public_kind in [("idea", "idea"), ("experiment", "backtest")]:
        for days in range(40, 47):
            key = complete(owner, kind, days, f"Local {days}")
            if days > 40:
                expected[key] = (public_kind, days)
        other_keys.add(complete(other, kind, 46, "OTHER_OWNER_633"))
    active = add(owner, "idea", 50)
    seen = model(monkeypatch, call("workspace_experiments"), "完成。")
    reply = post(a, "chat", session_id="analysis", question=REVIEW)
    assert not reply["actions"] and not reply["approval"] and not reply["id"]
    prompt = json.loads(seen[0][0].parts[0].content)
    assert not prompt["history"]
    assert "workspace_experiments" in seen.offered[0]
    (tools,) = returns(seen)
    for snapshot in (prompt["context"]["workspaceExperiments"], tools):
        rows = snapshot["items"]
        assert len(rows) == 12 and all(r["state"] == "completed" for r in rows)
        assert {r["id"]: (r["kind"], r["days"]) for r in rows} == expected
        assert all(
            field not in json.dumps(snapshot)
            for field in (
                "OTHER_OWNER_633",
                "RAW_FIXTURE_516",
                active,
                '"candles"',
                '"code"',
            )
        )
    # The same session name in a different account must not reuse the first result.
    seen = model(monkeypatch, call("workspace_experiments"), "完成。")
    post(b, "chat", session_id="analysis", question=REVIEW)
    (tools,) = returns(seen)
    assert {r["id"] for r in tools["items"]} == other_keys


@pytest.mark.parametrize(
    "question",
    [
        "这条结论有什么依据？",
        "不用分析已有实验，只解释什么是回测。",
        "请不要跨会话分析已有实验，只看本会话。",
        "只分析本会话，不用看历史实验。",
        "不要分析已有实验，只解释什么是回测。",
    ],
    ids=["ordinary", "decline", "no-cross-session", "this-session-only", "explicit-no"],
)
def test_no_other_conversations_without_review_consent(clients, monkeypatch, question):
    a, _ = clients
    owner = post(a, "identity")["id"]
    key = complete(owner, "idea", 21, "OTHER_SESSION_314")
    seen = model(monkeypatch, "请提供要讨论的记录。")
    post(a, "chat", session_id="new", question=question)
    prompt = seen[0][0].parts[0].content
    assert "workspaceExperiments" not in json.loads(prompt)["context"]
    assert key not in prompt and "OTHER_SESSION_314" not in prompt


@pytest.mark.parametrize(
    "step",
    [
        prepare(kind="alert", symbol="ETH", direction="above", threshold=2300),
        call("quote", symbol="ETH"),
    ],
    ids=["create-alert", "external-quote"],
)
def test_review_cannot_create_monitor_or_fetch_prices(clients, monkeypatch, step):
    a, _ = clients
    owner = post(a, "identity")["id"]
    complete(owner, "idea", 21, "Local")
    before = op(a)["items"]
    fetch = Mock(return_value={"price": "2100", "source": "fixture"})
    monkeypatch.setattr(reads, "quote", fetch)
    model(monkeypatch, step, "完成。")
    reply = post(
        a,
        "chat",
        session_id="analysis",
        question="帮我分析已有实验，挖掘可能的新策略或值得进一步验证的想法",
    )
    assert not reply["actions"] and not reply["approval"] and not reply["id"]
    assert op(a)["items"] == before and not work.claim()
    fetch.assert_not_called()
