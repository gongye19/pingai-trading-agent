"""Agent runs paused for a person's decision. Each run resumes at most once."""

from uuid import uuid4

from psycopg.types.json import Jsonb

from app.automation import work
from app.conversation import tracking
from app.database import connect
from app.errors import Conflict, NotFound
from app.execution import orders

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


def session_for(owner, key):
    """Look up the session before taking its turn lock. Only claim consumes a run."""
    with connect() as db:
        row = db.execute(
            "SELECT session_id FROM agent_runs WHERE owner=%s AND id=%s", (owner, key)
        ).fetchone()
    if not row:
        raise NotFound("Unknown approval")
    return row["session_id"]


def claim(owner, key):
    """Take a waiting run exactly once; a repeat or late decision is a conflict."""
    with connect() as db:
        return claim_in(db, owner, key)


def claim_in(db, owner, key):
    """Consume inside the caller's transaction, including any usage checks.

    Only within created <= now < expires: the database clock can step back, so a
    run created at its own expiry, or seemingly in the future, is never taken."""
    row = db.execute(
        """UPDATE agent_runs SET state='resumed' WHERE owner=%s AND id=%s
        AND state='waiting' AND created<=now() AND now()<expires RETURNING *""",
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


def abandon(owner, session, cards):
    """A stop can land between creating a review and saving its pending run."""
    supersede(owner, session)
    with connect() as db:
        for card in cards:
            if card.get("kind") == "trade" and card.get("state") == "review":
                orders.supersede_review(db, owner, card["id"])
            elif (
                card.get("kind") in ("strategy", "alert")
                and card.get("state") == "draft"
            ):
                work.supersede_draft(db, owner, card["id"], card["revision"])


def supersede(owner, session):
    """A pending chat review is valid only until this conversation continues."""
    if not session:
        return
    with connect() as db:
        rows = db.execute(
            """UPDATE agent_runs SET state='superseded'
            WHERE owner=%s AND session_id=%s AND state='waiting'
            RETURNING pending->0 AS request,carry->'actions' AS cards""",
            (owner, session),
        ).fetchall()
        for row in rows:
            request = row["request"]
            key = request["id"]
            if request["kind"] == "trade":
                orders.supersede_review(db, owner, key)
            else:
                for card in row["cards"]:
                    if card.get("id") == key and card.get("kind") == request["kind"]:
                        work.supersede_draft(db, owner, key, card.get("revision"))
                        break


def unsafe_legacy(row):
    """Old split proposals cannot be approved through either confirmation route."""
    kind = row["pending"][0]["kind"]
    if kind == "trade":
        return tracking.requested(row["question"])
    return (
        kind == "alert"
        and tracking.extended(row["question"])
        and not row["carry"].get("trackingChecked")
    )


def check_legacy(owner, key):
    with connect() as db:
        rows = db.execute(
            """SELECT pending, question, carry FROM agent_runs
               WHERE owner=%s AND pending->0->>'id'=%s""",
            (owner, str(key)),
        ).fetchall()
    if any(unsafe_legacy(row) for row in rows):
        raise Conflict("Conditional order needs a new review.")
