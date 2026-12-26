"""Build model input from this account's confirmed preferences and current chat only."""

import json

from .accounts import conversation
from .memory import active_versions, recall, terms
from .work import session_jobs


def assemble(owner, query):
    memories = recall(owner, query.question, True)
    refs = [
        {"id": str(m["id"]), "version": m["version"], "kind": m["kind"]}
        for m in memories
    ]
    context = {"memories": [{"kind": m["kind"], "body": m["body"]} for m in memories]}
    if not query.session_id:
        return context, refs
    jobs = session_jobs(owner, query.session_id)
    if jobs:
        context["jobs"] = jobs
    turns = conversation(owner, query.session_id)
    if not turns:
        return context, refs
    valid = active_versions(owner)

    # Ignore old model turns that used a since-revoked or edited memory.
    def usable(t):
        return all(valid.get(r["id"]) == r["version"] for r in t.get("recall", []))

    # Only this workspace's persisted model turns can supply cross-refresh context.
    if not query.history:
        query.history = [(t["question"][:1400], t["answer"][:600]) for t in turns[-6:]]
    blocked = {t["question"][:1400] for t in turns if not usable(t)}
    query.history = [(q, a) for q, a in query.history if q not in blocked]
    older = [t for t in turns[:-6] if usable(t)]
    if older:
        tokens = set(terms(query.question))

        def score(t):
            return len(tokens.intersection(terms(t["question"])))

        picked = sorted(
            (t for t in reversed(older) if score(t)), key=score, reverse=True
        )[:3]
        context["earlier"] = [
            {"question": t["question"][:250], "answer": t["answer"][:300]}
            for t in reversed(picked)
        ]
    # Keep the last proposal available beyond the rolling six turns.
    last = next((t["proposal"] for t in reversed(older) if t.get("proposal")), None)
    if last and not any(t.get("proposal") for t in turns[-6:]):
        context["older_proposal"] = json.dumps(last.get("plan"), ensure_ascii=False)[
            :1400
        ]
    return context, refs
