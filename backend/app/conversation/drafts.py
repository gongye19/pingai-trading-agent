"""Stored drafts of pending idea checks, backtests, price alerts and conditional
orders, per account and conversation.

At most one open draft per conversation. A write names the version it replaces,
so a concurrent change is a conflict, never a silent overwrite. Starting moves an
open version to started exactly once; work that fails to start reopens it.
"""

from uuid import uuid4

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from app.database import connect
from app.errors import Conflict

COLUMNS = "id,kind,version,state,terms,offered,confirmed,question,work_id"


def shaped(row):
    if not row:
        return None
    draft = dict(row)
    draft["id"] = str(draft["id"])
    draft["work_id"] = str(draft["work_id"]) if draft["work_id"] else None
    return draft


def current(owner, session):
    """The open draft, else the latest started one, of this conversation."""
    with connect() as db:
        row = db.execute(
            f"""SELECT {COLUMNS} FROM task_drafts
            WHERE owner=%s AND session_id=%s AND state IN ('open','started')
            ORDER BY state='open' DESC, updated DESC LIMIT 1""",
            (owner, session),
        ).fetchone()
    return shaped(row)


def save(owner, session, draft, previous):
    """Store `draft`, made from `previous` (the open draft it replaces, if any)."""
    try:
        with connect() as db:
            if draft.get("id") is None:
                if previous and previous.get("id"):
                    retired = db.execute(
                        """UPDATE task_drafts SET state='superseded',updated=now()
                        WHERE owner=%s AND id=%s AND version=%s AND state='open'
                        RETURNING id""",
                        (owner, previous["id"], previous["version"]),
                    ).fetchone()
                    if not retired:
                        raise Conflict("Draft changed")
                row = db.execute(
                    f"""INSERT INTO task_drafts(id,owner,session_id,kind,version,state,
                    terms,offered,confirmed,question)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {COLUMNS}""",
                    (
                        uuid4(),
                        owner,
                        session,
                        draft["kind"],
                        draft["version"],
                        draft["state"],
                        Jsonb(draft["terms"]),
                        draft["offered"],
                        draft["confirmed"],
                        draft["question"],
                    ),
                ).fetchone()
            else:
                row = db.execute(
                    f"""UPDATE task_drafts SET version=%s,state=%s,terms=%s,offered=%s,
                    confirmed=%s,updated=now()
                    WHERE owner=%s AND session_id=%s AND id=%s AND version=%s
                    AND state='open' RETURNING {COLUMNS}""",
                    (
                        draft["version"],
                        draft["state"],
                        Jsonb(draft["terms"]),
                        draft["offered"],
                        draft["confirmed"],
                        owner,
                        session,
                        draft["id"],
                        previous["version"] if previous else draft["version"],
                    ),
                ).fetchone()
                if not row:
                    raise Conflict("Draft changed")
    except UniqueViolation:
        raise Conflict("Draft changed") from None
    return shaped(row)


def start(owner, draft):
    """Claim this exact version to start. True once; False if anything changed."""
    with connect() as db:
        row = db.execute(
            """UPDATE task_drafts SET state='started',updated=now()
            WHERE owner=%s AND id=%s AND version=%s AND state='open' RETURNING id""",
            (owner, draft["id"], draft["version"]),
        ).fetchone()
    return bool(row)


def link(owner, key, work_id):
    with connect() as db:
        db.execute(
            "UPDATE task_drafts SET work_id=%s,updated=now() WHERE owner=%s AND id=%s",
            (work_id, owner, key),
        )


def reopen(owner, key):
    """The claimed work did not start: the draft may be started again."""
    with connect() as db:
        db.execute(
            """UPDATE task_drafts SET state='open',updated=now()
            WHERE owner=%s AND id=%s AND state='started' AND work_id IS NULL""",
            (owner, key),
        )


def retire(owner, key):
    """A started alert's or order's terms are not carried into later messages."""
    with connect() as db:
        db.execute(
            """UPDATE task_drafts SET state='cancelled',updated=now()
            WHERE owner=%s AND id=%s AND state='started'
            AND kind IN ('alert','tracking','news')""",
            (owner, key),
        )


def retire_work(owner, work_id):
    """The card from this draft was approved or declined: its terms end there."""
    with connect() as db:
        db.execute(
            """UPDATE task_drafts SET state='cancelled',updated=now()
            WHERE owner=%s AND work_id=%s AND state='started'
            AND kind IN ('alert','tracking','news')""",
            (owner, work_id),
        )
