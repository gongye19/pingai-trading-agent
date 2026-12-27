"""Agent runs paused for a person's decision. Each run resumes at most once."""

from uuid import uuid4

from psycopg.types.json import Jsonb

from .database import connect
from .errors import Conflict, NotFound

MINUTES = 10


def save(owner, session, question, messages, pending, carry):
    """Store the paused conversation; messages is Pydantic AI's JSON history."""
    key = uuid4()
    with connect() as db:
        db.execute(
            """INSERT INTO agent_runs(id,owner,session_id,question,messages,pending,
            carry,expires) VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s,
            now()+make_interval(mins => %s))""",
            (
                key,
                owner,
                session,
                question,
                messages.decode() if isinstance(messages, bytes) else messages,
                Jsonb(pending),
                Jsonb(carry),
                MINUTES,
            ),
        )
    return key


def claim(owner, key):
    """Take a waiting run exactly once; a repeat or late decision is a conflict."""
    with connect() as db:
        row = db.execute(
            """UPDATE agent_runs SET state='resumed' WHERE owner=%s AND id=%s
            AND state='waiting' AND expires>now() RETURNING *""",
            (owner, key),
        ).fetchone()
        if row:
            return row
        old = db.execute(
            "SELECT state FROM agent_runs WHERE owner=%s AND id=%s", (owner, key)
        ).fetchone()
    if not old:
        raise NotFound("Unknown approval")
    raise Conflict(
        "Already decided" if old["state"] != "waiting" else "Approval expired"
    )
