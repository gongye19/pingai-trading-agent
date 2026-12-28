"""A browser starts as a guest and can claim its workspace with a local login."""

import hashlib
import secrets
from typing import Annotated
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.errors import UniqueViolation
from pydantic import Field, SecretStr, model_validator

from app import database, public_access
from app.contracts import Strict

router = APIRouter()
hasher = PasswordHasher()
COOKIE = "pingai_user"


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def lookup(request, db):
    return db.execute(
        """
        SELECT a.id, a.username FROM accounts a JOIN browser_sessions s ON a.id=s.owner
        WHERE token_hash=%s AND expires_at>now()
        AND (a.username IS NULL OR NOT %s)  -- Research visitors are never signed in.
    """,
        (digest(request.cookies.get(COOKIE, "")), public_access.research_only()),
    ).fetchone()


def user(request: Request):
    if not database.url():
        raise HTTPException(503, "Database disabled")
    with database.connect() as db:
        row = lookup(request, db)
        if row and public_access.enabled():
            public_access.workspace(db, request.state.access_group, row["id"])
    if not row:
        raise HTTPException(401, "Sign in again")
    if request.headers.get("x-workspace-id", str(row["id"])) != str(row["id"]):
        raise HTTPException(409, "Workspace changed")
    return row["id"]


Owner = Annotated[UUID, Depends(user)]


def issue(db, response, uid):
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO browser_sessions(token_hash,owner) VALUES (%s,%s)",
        (digest(token), uid),
    )
    response.set_cookie(
        COOKIE,
        token,
        secure=public_access.enabled(),
        max_age=2592000,
        httponly=True,
        samesite="strict",
        path="/api",
    )


@router.post("/identity")
def bootstrap(request: Request, response: Response):
    if not database.url():
        return {"enabled": False}
    with database.connect() as db:
        row = lookup(request, db)
        if not row:
            row = db.execute(
                "INSERT INTO accounts DEFAULT VALUES RETURNING id,username"
            ).fetchone()
            db.execute("INSERT INTO workspaces(owner) VALUES (%s)", (row["id"],))
            issue(db, response, row["id"])
        return {"enabled": True, **row}


class Credentials(Strict):
    username: str = Field(pattern=r"^[A-Za-z0-9_.-]{3,40}$")
    password: SecretStr = Field(min_length=10, max_length=128)


def revoke(db, request):
    db.execute(
        "DELETE FROM browser_sessions WHERE token_hash=%s",
        (digest(request.cookies.get(COOKIE, "")),),
    )


@router.post("/register")
def register(body: Credentials, owner: Owner, request: Request, response: Response):
    try:
        with database.connect() as db:
            row = db.execute(
                """UPDATE accounts SET username=%s,password_hash=%s
                WHERE id=%s AND username IS NULL RETURNING id""",
                (
                    body.username.lower(),
                    hasher.hash(body.password.get_secret_value()),
                    owner,
                ),
            ).fetchone()
            if not row:
                raise HTTPException(409, "Already registered")
            revoke(db, request)
            issue(db, response, owner)
    except UniqueViolation:
        raise HTTPException(409, "Name unavailable") from None
    return {"ok": True}


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, owner: Owner):
    with database.connect() as db:
        row = db.execute(
            "SELECT id,password_hash FROM accounts WHERE username=%s",
            (body.username.lower(),),
        ).fetchone()
        try:
            if not row or not hasher.verify(
                row["password_hash"], body.password.get_secret_value()
            ):
                raise HTTPException(401, "Invalid login")
        except VerifyMismatchError:
            raise HTTPException(401, "Invalid login") from None
        revoke(db, request)
        issue(db, response, row["id"])
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response, owner: Owner):
    with database.connect() as db:
        revoke(db, request)
    response.delete_cookie(
        COOKIE,
        path="/api",
        secure=public_access.enabled(),
        httponly=True,
        samesite="strict",
    )
    return {"ok": True}


# Results the app posts into a conversation carry their record id under one of these
# keys and an empty question. Their text comes from the browser; nobody typed it.
RECEIPTS = ("ideaResult", "trialResult")


def receipt(turn):
    return any(turn.get(k) for k in RECEIPTS)


class Snapshot(Strict):
    version: int = Field(ge=0)
    sessions: list[dict]
    activeSession: str | None = None
    trials: list[dict]

    @model_validator(mode="after")
    def check_scope(self):
        for s in self.sessions:
            if (
                not isinstance(s.get("scope"), dict)
                or s["scope"].get("entry") != "workspace"
                or not isinstance(s.get("id"), str)
                or not isinstance(s.get("title"), str)
                or not isinstance(s.get("turns"), list)
            ):
                raise ValueError("Expected a Workspace conversation")
            for turn in s["turns"]:
                if not isinstance(turn, dict) or not all(
                    isinstance(turn.get(k), str) for k in ("question", "answer")
                ):
                    raise ValueError("Invalid conversation turn")
                refs = turn.get("recall", [])
                if not isinstance(refs, list) or not all(
                    isinstance(ref, dict)
                    and isinstance(ref.get("id"), str)
                    and isinstance(ref.get("version"), int)
                    for ref in refs
                ):
                    raise ValueError("Invalid memory references")
                if turn.get("proposal") and not isinstance(turn["proposal"], dict):
                    raise ValueError("Invalid proposal")
                if any(
                    k in turn
                    and not (isinstance(turn[k], str) and 0 < len(turn[k]) <= 100)
                    for k in RECEIPTS
                ):
                    raise ValueError("Invalid result receipt")
        if any(not t.get("remote") for t in self.trials):
            raise ValueError("Only historical experiments can sync")
        return self


@router.get("/sessions")
def read_sessions(owner: Owner):
    with database.connect() as db:
        row = db.execute(
            "SELECT version,state FROM workspaces WHERE owner=%s", (owner,)
        ).fetchone()
    return {"version": row["version"], **row["state"]}


@router.post("/sessions")
def save_sessions(body: Snapshot, owner: Owner):
    state = body.model_dump_json(exclude={"version"})
    if len(state) > 16000000:
        raise HTTPException(413, "History too large")
    with database.connect() as db:
        row = db.execute(
            """UPDATE workspaces SET version=version+1,state=%s::jsonb
            WHERE owner=%s AND version=%s AND state<>%s::jsonb RETURNING version""",
            (state, owner, body.version, state),
        ).fetchone()
        if not row:
            row = db.execute(
                "SELECT version FROM workspaces WHERE owner=%s AND state=%s::jsonb",
                (owner, state),
            ).fetchone()
            if not row:
                raise HTTPException(409, "Newer session history exists")
    return row


def session_turns(owner, session_id):
    """Every synced turn of this account's conversation, as the browser saved it."""
    with database.connect() as db:
        row = db.execute(
            """SELECT s FROM workspaces w,
            jsonb_array_elements(w.state->'sessions') s
            WHERE w.owner=%s AND s->>'id'=%s AND s->'scope'->>'entry'='workspace'
                LIMIT 1""",
            (owner, session_id),
        ).fetchone()
    return row["s"]["turns"] if row else []


def answered(turn):
    """A finished model reply or a result receipt, not one that created cards."""
    return bool(turn.get("model") or receipt(turn)) and not any(
        turn.get(k)
        for k in ("error", "interrupted", "pending", "tool", "tools", "toolRead")
    )


def conversation(owner, session_id, turns=None):
    if turns is None:
        turns = session_turns(owner, session_id)
    return [t for t in turns if answered(t)]
