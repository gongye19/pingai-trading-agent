"""Versioned account memories from direct edits and explicit chat preferences."""

import re
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field

from .accounts import Owner
from .contracts import Strict
from .database import connect
from .embeddings import embed
from .errors import Invalid

router = APIRouter()
FIELDS = "id,kind,body,enabled,source,version,updated_at"
Kind = Literal["preference", "thesis", "lesson"]


class Entry(Strict):
    id: UUID
    body: str = Field(min_length=1, max_length=600)
    kind: Kind
    source: Literal["settings", "chat"] = "settings"
    enabled: bool = True
    version: int = Field(ge=0)


class Lookup(Strict):
    query: str = Field(default="", max_length=3000)


class Remove(Strict):
    id: UUID
    version: int = Field(ge=1)


def terms(query):
    tokens = set(re.findall(r"[a-z0-9]{2,}", query.lower()))
    for word in re.findall(r"[\u4e00-\u9fff]+", query):
        tokens.update(word[i : i + 2] for i in range(len(word) - 1))
    return sorted(
        tokens
        - {
            "the",
            "and",
            "for",
            "what",
            "is",
            "of",
            "我的",
            "帮我",
            "怎么",
            "一下",
            "目前",
            "哪些",
            "什么",
        }
    )[:48]


def recall(owner, query, context=False):
    vector = embed(query, True) if query else None
    with connect() as db:
        rows = db.execute(
            """
        WITH scores AS (
          SELECT id,kind,body,enabled,source,version,updated_at,
             strpos(lower(body),lower(%s))>0 AS exact,
             keywords @@ plainto_tsquery('simple',%s) AS fulltext,
             (SELECT count(*) FROM unnest(%s::text[]) AS word
                 WHERE strpos(lower(body),word)>0) AS hits,
             coalesce(1-(embedding <=> %s::vector),0) AS similarity
          FROM memories WHERE owner=%s AND (enabled OR NOT %s)
        )
        SELECT * FROM scores WHERE exact OR fulltext OR hits>0 OR similarity>=0.86
             OR (%s AND kind='preference')
        ORDER BY exact DESC, fulltext DESC, hits DESC, similarity DESC, updated_at DESC
        """,
            (
                query,
                query,
                terms(query),
                str(vector) if vector else None,
                owner,
                context,
                context,
            ),
        ).fetchall()
    for row in rows:
        for key in ("similarity", "hits", "exact", "fulltext"):
            row.pop(key)
    return rows[:6] if context else rows


@router.post("/memories/search")
def search(body: Lookup, owner: Owner):
    return recall(owner, body.query)


@router.get("/memories/{key}")
def detail(key: UUID, owner: Owner):
    with connect() as db:
        current = db.execute(
            "SELECT " + FIELDS + " FROM memories WHERE owner=%s AND id=%s", (owner, key)
        ).fetchone()
        if not current:
            raise HTTPException(404, "No memory")
        revisions = db.execute(
            """SELECT version,kind,body,enabled,updated_at FROM memory_revisions
            WHERE owner=%s AND id=%s ORDER BY version DESC""",
            (owner, key),
        ).fetchall()
        return {**current, "revisions": revisions}


@router.post("/memories")
def save(item: Entry, owner: Owner):
    return store_entry(item, owner)


def store_entry(item, owner, deduplicate=False):
    if re.search(
        r"sk-[\w-]{16,}|0x[a-f0-9]{64}|私钥|助记词|api[_ -]?key|seed phrase|"
        r"private key",
        item.body,
        re.I,
    ):
        raise HTTPException(422, "Do not store secrets")
    v = embed(item.body) if item.enabled else None
    vector = str(v) if v else None
    with connect() as db:
        if deduplicate:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (str(owner),))
            match = db.execute(
                "SELECT " + FIELDS + " FROM memories WHERE owner=%s AND kind=%s "
                "AND lower(body)=lower(%s) ORDER BY updated_at DESC LIMIT 1",
                (owner, item.kind, item.body),
            ).fetchone()
            if match:
                if not match["enabled"]:
                    raise Invalid("Memory is disabled")
                return match
        if not item.version:
            db.execute(
                """INSERT INTO memories(owner,id,kind,body,source,enabled,embedding)
                VALUES(%s,%s,%s,%s,%s,%s,%s::vector) ON CONFLICT DO NOTHING""",
                (
                    owner,
                    item.id,
                    item.kind,
                    item.body,
                    item.source,
                    item.enabled,
                    vector,
                ),
            )
        row = db.execute(
            "SELECT " + FIELDS + " FROM memories WHERE owner=%s AND id=%s FOR UPDATE",
            (owner, item.id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "No memory")
        if (row["body"], row["kind"], row["enabled"]) == (
            item.body,
            item.kind,
            item.enabled,
        ):
            return row
        if item.version != row["version"]:
            raise HTTPException(409, "Version conflict")
        db.execute(
            """INSERT INTO memory_revisions
            SELECT owner,id,version,body,kind,enabled,updated_at
            FROM memories WHERE owner=%s AND id=%s""",
            (owner, item.id),
        )
        return db.execute(
            """UPDATE memories SET body=%s,kind=%s,enabled=%s,embedding=%s::vector,
            version=version+1,updated_at=now() WHERE owner=%s AND id=%s RETURNING """
            + FIELDS,
            (item.body, item.kind, item.enabled, vector, owner, item.id),
        ).fetchone()


def remember(owner, question, suggestion):
    """Store only durable statements in the user’s own words."""
    body = suggestion.body.strip()
    denied = re.search(
        r"(?:不要|别|不用|无需|不必|不想).{0,8}(?:记|存)|忘掉|忘记|不保存|仅本次|"
        r"这一次|只在这次|临时|假设|密码|口令|下单|交易授权|签名|助记词|私钥|"
        r"secret|password|token|do not (?:save|remember)|don.t (?:save|remember)|"
        r"forget|just this time|0x[a-f0-9]{40,}|[a-f0-9]{64}|[?？]",
        question,
        re.I,
    )
    durable = re.search(
        r"记住|记一下|偏好|长期|我喜欢|我习惯|我通常|以后|今后|一贯|每次都|"
        r"\b(?:remember|always|prefer|usually|from now on|long.term|my preference)\b",
        question,
        re.I,
    )
    if denied or not durable or not body or body.casefold() not in question.casefold():
        raise Invalid("Use only a durable preference explicitly stated in this message")
    try:
        item = Entry(
            id=uuid4(), body=body, kind=suggestion.kind, source="chat", version=0
        )
        row = store_entry(item, owner, deduplicate=True)
    except HTTPException as exc:
        raise Invalid("Memory was not saved") from exc
    return {k: row[k] for k in ("id", "version", "kind", "body")}


@router.post("/memories/delete")
def remove(item: Remove, owner: Owner):
    with connect() as db:
        deleted = db.execute(
            "DELETE FROM memories WHERE owner=%s AND id=%s AND version=%s",
            (owner, item.id, item.version),
        ).rowcount
        if (
            not deleted
            and db.execute(
                "SELECT 1 FROM memories WHERE owner=%s AND id=%s", (owner, item.id)
            ).fetchone()
        ):
            raise HTTPException(409, "Version conflict")
    return {"deleted": bool(deleted)}


def active_versions(owner):
    with connect() as db:
        return {
            str(m["id"]): m["version"]
            for m in db.execute(
                "SELECT id,version FROM memories WHERE owner=%s AND enabled", (owner,)
            )
        }
