from time import monotonic, sleep

from app import database
from app.conversation import agent
from tests.support.models import call, scripted

P = "/api/v1/"


def post(client, path, **body):
    res = client.post(P + path, json=body)
    assert res.is_success, res.text
    return res.json()


def op(client):
    return client.get(P + "operations").json()


def command(client, item, action="start"):
    return post(
        client, "command", id=item["id"], revision=item["revision"], action=action
    )


def force_due():
    with database.connect() as db:
        db.execute(
            "UPDATE work_items SET due=now(),lease_until=now()-interval '1 second'"
        )


def model(monkeypatch, *steps):
    """The real agent and tools behind a scripted model: tool calls, then text."""
    fn, seen = scripted(*steps)
    monkeypatch.setattr(agent, "assistant", lambda: agent.build(fn))
    monkeypatch.setattr(agent, "config", lambda: ("test", "configured", ""))
    return seen


def prepare(**action):
    return call("prepare_action", action=action)


def wait_for_job(claim):
    """Mirror worker polling if the dev DB clock briefly moves backwards.

    Only retry an empty queue. Never repeat a claimed job or its side effects.
    """
    end = monotonic() + 2
    while not (result := claim()):
        if monotonic() >= end:
            raise AssertionError("No job became due in the isolated test queue")
        sleep(0.05)
    return result
