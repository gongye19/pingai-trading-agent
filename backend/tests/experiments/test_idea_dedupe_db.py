"""#12: a retried reply must not start the same idea check twice in a conversation.

Reproduces QA's report: validate_idea lands, the stream drops before done, and Retry
sends the same question again. Reruns after the check ends, in another conversation,
with other content or for another account still start a new check."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app import worker
from app.automation import work
from tests.support.models import call, returns
from tests.support.readings import from_idea, read
from tests.support.workspace import model, op, post, wait_for_job

IDEA = dict(
    title="BTC vs ETH 90d",
    hypothesis="比较最近90天BTC和ETH涨幅",
    symbols=["BTC", "ETH"],
    days=90,
    method="Total return of BTC and ETH over the last 90 days",
)
QUESTION = "比较最近90天BTC和ETH涨幅"


def ask(client, monkeypatch, idea=IDEA, session="s"):
    seen = model(monkeypatch, call("validate_idea", idea=idea), "已在后台验证。")
    question = QUESTION.replace("90", str(idea["days"]))
    read(monkeypatch, from_idea(question, idea))
    reply = post(client, "chat", question=question, session_id=session)
    return returns(seen)[0], reply


def running(client):
    return [
        i for i in op(client)["items"] if i["kind"] == "idea" and i["state"] == "active"
    ]


def test_retried_reply_returns_the_running_idea(clients, monkeypatch):
    a, b = clients
    first, reply = ask(a, monkeypatch)
    assert first["status"] == "running_in_background"
    assert [x["id"] for x in reply["actions"]] == [first["id"]]
    # Retry after the stream dropped: same question, same conversation.
    again, reply = ask(a, monkeypatch)
    assert again == {
        "status": "already_running",
        "id": first["id"],
        "note": "This check is already running here. Nothing new started.",
    }
    assert [x["id"] for x in reply["actions"]] == [first["id"]]
    # A reworded title is still the same check.
    renamed, _ = ask(a, monkeypatch, IDEA | dict(title="BTC/ETH"))
    assert renamed["id"] == first["id"] and len(running(a)) == 1

    # Other content, another conversation or another account is a new check.
    longer, _ = ask(a, monkeypatch, IDEA | dict(days=180))
    elsewhere, _ = ask(a, monkeypatch, session="other")
    theirs, _ = ask(b, monkeypatch)
    ids = {first["id"], longer["id"], elsewhere["id"], theirs["id"]}
    assert len(ids) == 4 and len(running(a)) == 3 and len(running(b)) == 1


def test_finished_idea_can_run_again(clients, monkeypatch):
    a, _ = clients
    first, _ = ask(a, monkeypatch)
    finding = {"verdict": "supported", "summary": "BTC rose more."}
    monkeypatch.setattr(worker.ideas, "run", lambda job: (finding, "done", {}))
    wait_for_job(lambda: worker.once(True))
    (done,) = [i for i in op(a)["items"] if i["id"] == first["id"]]
    assert done["state"] == "completed" and not running(a)
    rerun, _ = ask(a, monkeypatch)
    assert rerun["status"] == "running_in_background" and rerun["id"] != first["id"]
    assert [i["id"] for i in running(a)] == [rerun["id"]]


def test_concurrent_starts_create_one_idea(clients):
    a, _ = clients
    owner = a.post("/api/v1/identity").json()["id"]
    gate = Barrier(4)

    def start(_):
        gate.wait()
        row, started = work.start_idea(owner, IDEA, "s")
        return str(row["id"]), started

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(start, range(4)))
    assert len({key for key, _ in results}) == 1
    assert sorted(started for _, started in results) == [False, False, False, True]
    assert len(running(a)) == 1
