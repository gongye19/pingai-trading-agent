"""Build model input from this account's confirmed memories and synced chat only."""

import json

from . import explanations
from .accounts import conversation
from .memory import active_versions, recall, terms
from .work import experiments, session_jobs

RECENT = 6


def facts(row):
    """Ledger figures the model may quote without doing its own arithmetic."""
    r = (row["result"] or {}).get("result")
    summary = {"state": row["state"]}
    if r:
        summary |= {
            "buys": len(r["fills"]),
            "exits": r["exits"],
            "netUSD": f"{r['net']:.2f}",
            "returnPct": f"{r['net'] * 100 / row['spec']['capital']:.2f}%",
            "maxDrawdownPct": f"{r['drawdown']:.2f}%",
        }
    return summary


def summarize(turn, runs):
    proposal = turn.get("proposal") or {}
    plan = proposal.get("plan")
    if not isinstance(plan, dict):
        return turn["answer"][:600]
    run = runs.get(str(proposal.get("id")))
    plan = {k: v for k, v in plan.items() if k != "checks"}
    plan["code"] = str(plan.get("code", ""))[:650]
    return json.dumps(
        {"summary": run and facts(run), "answer": turn["answer"][:600], "plan": plan},
        ensure_ascii=False,
    )[:2400]


def assemble(owner, query):
    """Return model context, memory references and history from server records."""
    memories = recall(owner, query.question, True)
    refs = [
        {"id": str(m["id"]), "version": m["version"], "kind": m["kind"]}
        for m in memories
    ]
    context = {"memories": [{"kind": m["kind"], "body": m["body"]} for m in memories]}
    if explanations.explaining(query.question):
        explanations.attach(context, owner, query.session_id)
    if not query.session_id:
        return context, refs, []
    jobs = session_jobs(owner, query.session_id)
    if jobs:
        context["jobs"] = jobs
    turns = conversation(owner, query.session_id)
    if not turns:
        return context, refs, []
    valid = active_versions(owner)

    # Ignore model turns that used a since-revoked or edited memory.
    def usable(t):
        return all(valid.get(r["id"]) == r["version"] for r in t.get("recall", []))

    recent = [t for t in turns[-RECENT:] if usable(t)]
    runs = experiments(
        owner,
        [(t.get("proposal") or {}).get("id") for t in recent if t.get("proposal")],
    )
    history = [(t["question"][:1400], summarize(t, runs)) for t in recent]
    if "decisionRecords" in context and recent:
        # Display text comes from browser sync. It cannot establish a fill.
        context["priorAdvice"] = [
            {
                "question": q,
                "answer": a,
                "sourceLabel": str(t.get("evidence", ""))[:300],
            }
            for (q, a), t in zip(history[-3:], recent[-3:], strict=True)
        ]
    older = [t for t in turns[:-RECENT] if usable(t)]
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
    # Keep the last proposal available beyond the rolling recent turns.
    last = next((t["proposal"] for t in reversed(older) if t.get("proposal")), None)
    if last and not any(t.get("proposal") for t in turns[-RECENT:]):
        context["older_proposal"] = json.dumps(last.get("plan"), ensure_ascii=False)[
            :1400
        ]
    return context, refs, history
