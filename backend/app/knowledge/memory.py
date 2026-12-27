"""Versioned account memories from direct edits and explicit chat preferences."""

import re
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field

from app.accounts import Owner
from app.contracts import Strict
from app.database import connect
from app.errors import Invalid
from app.knowledge.embeddings import embed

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
    with connect() as db:
        # Most accounts have no memories yet: skip the query embedding for them.
        if not db.execute(
            "SELECT 1 FROM memories WHERE owner=%s AND (enabled OR NOT %s) LIMIT 1",
            (owner, context),
        ).fetchone():
            return []
        vector = embed(query, True) if query else None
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


# Any of these anywhere in the message outweighs a durable word in it.
NOT_DURABLE = re.compile(
    "|".join(
        (
            # Declined: "don't keep this", "never remember", "不需要记住", and
            # "不要设为长期偏好" or "don't make it a default" in the same clause.
            r"(?:不要|别|不用|无需|不必|不想|不需要|没必要|勿|不准|不许|禁止).{0,8}"
            r"(?:记|存|保留)|忘掉|忘记|不保存",
            r"(?:不要|别|不用|无需|不必|不想|不需要|没必要|勿|不准|不许|禁止)"
            r"[^，。,.;；!！\n]{0,8}(?:长期|偏好|默认|习惯)",
            r"(?:\b(?:never|not|stop|without|no\s+need\s+to)|n[’'`]t)\b(?:\s+\w+){0,4}?"
            r"\s+(?:remember|sav(?:e|ing)|stor(?:e|ing)|memori[sz]|record|keep\s+"
            r"(?:this|that|it)|preference|default|long[- ]term|permanent)|\bforget\b|"
            r"\bremind\s+me\b|\bremember\s+to\b",
            # Limited to now: this time, today, this conversation or this order.
            r"本次|这次|此次|这一次|这回|本轮|这轮|仅此一次|一次性|(?<!从)今天|今日|今晚|"
            r"暂时|临时|眼下|这会儿|这个对话|本对话|这笔|这单|这份|这篇",
            r"\b(?:just|only)\s+(?:for\s+)?(?:today|now|once|this)\b|\bfor\s+(?:today|"
            r"now|tonight|the\s+(?:moment|time\s+being))\b|\b(?:in|for)\s+this\s+"
            r"(?:chat|session|conversation|reply|question|trade|order|one|report|"
            r"answer|analysis)\b|"
            r"\btoday\s+only\b|\b(?:this|that)\s+(?:time|once)\b|\bone[- ]off\b|"
            r"\btemporar(?:y|ily)\b|\bright\s+now\b|\btonight\b",
            # Not a statement of preference: a question, a recollection, a hypothesis.
            r"[?？]|我记得|还记得|\bI\s+(?:still\s+)?remember\b|假设|假如|设想|"
            r"\bsuppose\b|\bhypothetical|\bimagine\b|\bpretend\b",
            # Trading authority: memories are defaults and never approve anything.
            r"下单|授权|签名|免确认|(?:无需|不用|不需要|不必)确认|直接(?:买|卖|下单|成交|开仓|平仓)|"
            r"自动(?:买|卖|交易|下单|执行|成交|开仓|平仓)",
            r"\bauthori[sz]|\bpermission|\bwithout\s+(?:asking|approv\w*|confirm\w*|"
            r"review\w*)|\bskip\s+(?:the\s+)?(?:approval|confirmation|review|dialog)|"
            r"\bauto[- ]?(?:trad|buy|sell|execut)|\bplace\s+(?:the\s+|an\s+|my\s+)?"
            r"orders?\b|\bexecute\s+(?:the\s+|my\s+)?(?:trade|order)s?\b|"
            r"\bgo\s+ahead\s+and\s+(?:buy|sell|trade)",
            # Secrets.
            r"密码|口令|密钥|秘钥|助记词|私钥|验证码|secret|password|passphrase|token|"
            r"api[_ -]?key|private\s+key|seed\s+phrase|mnemonic|credential|bearer\s|"
            r"sk-[\w-]{16,}|0x[a-f0-9]{40,}|[a-f0-9]{64}",
        )
    ),
    re.I,
)
DURABLE = re.compile(
    r"记住|记一下|偏好|长期|我喜欢|我习惯|我通常|以后|今后|一贯|每次都|"
    r"\b(?:remember|always|prefer|usually|from now on|long.term|my preference)\b",
    re.I,
)


def consented(question, body):
    """A durable preference stated in this message, in these words, and nothing that
    limits, declines or conditions it."""
    return bool(
        body
        and body.casefold() in question.casefold()
        and DURABLE.search(question)
        and not NOT_DURABLE.search(question)
    )


def remember(owner, question, suggestion):
    """Store only durable statements in the user’s own words."""
    body = suggestion.body.strip()
    if not consented(question, body):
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
