"""prepare_action asks the intent check once per card, before any write."""

from uuid import uuid4

import pytest

from app.conversation import agent, intent
from tests.support.workspace import model, op, post, prepare

ORDER = dict(kind="order", symbol="ETH", side="buy", usd=20)


def verdict(monkeypatch, answer):
    seen = []

    async def judge(question, earlier, proposal):
        seen.append((question, earlier, proposal))
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(intent, "judge", judge)
    return seen


@pytest.mark.parametrize("answer", [False, TimeoutError("slow"), "true"])
def test_anything_but_true_creates_nothing(clients, monkeypatch, answer):
    a, _ = clients
    seen = verdict(monkeypatch, answer)
    model(monkeypatch, prepare(**ORDER), "已下单。")
    # Plain order words pass every earlier guard; only the check says no.
    reply = post(a, "chat", session_id="s", question="现在买入20美元ETH")
    assert not reply["actions"] and not reply["approval"]
    assert not op(a)["items"] and not op(a)["trades"]
    (call,) = seen
    assert call[0] == "现在买入20美元ETH" and call[1] == ()
    assert call[2]["kind"] == "order" and float(call[2]["usd"]) == 20
    assert reply["answer"] == agent.NOTHING[0]


def test_yes_goes_to_review_and_approval_is_not_judged_again(
    clients, signed_exchange, monkeypatch
):
    a, _ = clients
    seen = verdict(monkeypatch, True)
    model(monkeypatch, prepare(**ORDER), "请审批。")
    reply = post(a, "chat", session_id="s", question="现在买入20美元ETH")
    (card,) = reply["actions"]
    assert reply["approval"]["id"] == card["id"] and len(seen) == 1
    post(a, "chat/approve", run=reply["approval"]["run"], approve=False)
    assert len(seen) == 1 and not signed_exchange[-1]


def test_earlier_is_the_last_two_user_messages(clients, monkeypatch):
    a, _ = clients
    turns = [dict(question=q, answer="ok", model="t") for q in ("一", "二", "三")]
    chat = dict(id="s", title="t", scope={"entry": "workspace"}, turns=turns)
    post(a, "sessions", version=0, sessions=[chat], trials=[])
    seen = verdict(monkeypatch, False)
    alert = dict(kind="alert", symbol="ETH", direction="below", threshold=1900)
    model(monkeypatch, prepare(**alert), "好的。")
    post(a, "chat", session_id="s", question="ETH 跌到1900提醒我")
    assert seen[0][1] == ("二", "三")


def test_earlier_ends_with_the_interrupted_messages(clients, monkeypatch):
    a, _ = clients
    turns = [dict(question=q, answer="ok", model="t") for q in ("旧一", "旧二")]
    chat = dict(id="s", title="t", scope={"entry": "workspace"}, turns=turns)
    post(a, "sessions", version=0, sessions=[chat], trials=[])
    seen = verdict(monkeypatch, False)
    task = dict(kind="task", source="Hacker News", query="NVDA", interval=3600)
    model(monkeypatch, prepare(**task), "好的。")
    prior = ["每小时检索 NVDA", "取消，不创建任务，只讨论"]
    post(
        a,
        "chat",
        session_id="s",
        request_id=str(uuid4()),
        question="来源用 Hacker News。",
        prior_questions=prior,
    )
    # The cancellation the user typed last is what the check must see.
    assert seen[0][1] == tuple(prior) and not op(a)["items"]
