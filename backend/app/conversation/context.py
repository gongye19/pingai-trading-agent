"""Build model input from this account's confirmed memories and synced chat only."""

import json
import re

from app.accounts import conversation, receipt, session_turns
from app.automation.work import experiments, findings, session_jobs
from app.conversation import explanations, follow_up, library
from app.knowledge.memory import active_versions, recall, terms

RECENT = 6
# Characters of early history: keyword matches first, then short lines for the rest.
EARLY = 2400
# Words that may start a correction or limit ("改为只看 MSFT，预算 620 美元，不要交易").
# Such a turn's line is kept first, with the sentences that matched.
CORRECTION = re.compile(
    r"改为|改成|换成|改用|更正|纠正|说错|只看|只要|只做|只用|不要|不用|不准|禁止|"
    r"别再|别买|别卖|别交易|别下单|勿|预算|上限|下限|不超过|最多|至多|止损|"
    r"以后|今后|从现在|记住|"
    r"\b(?:instead|actually|correction|only|never|budget|limit|cap|stop[- ]loss|"
    r"at\s+most|no\s+more\s+than|from\s+now\s+on|change\s+(?:it\s+)?to|"
    r"switch\s+to|do\s+not|don['’]?t)\b",
    re.I,
)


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


def finding(row):
    """A finished idea check or backtest as the server stored it, for follow-ups."""
    r = row["result"] or {}
    out = {"kind": row["kind"], "id": str(row["id"]), "state": row["state"]}
    if row["error"]:
        out["error"] = row["error"][:300]
    spec = row["spec"]
    if row["kind"] == "experiment":
        keep = ("name", "symbol", "side", "condition", "days", "hold", "capital")
        out["kind"] = "backtest"
        out["plan"] = {k: spec[k] for k in keep if k in spec}
        if r.get("net") is not None and r.get("fills") is not None:
            out["summary"] = {
                "buys": r["fills"],
                "exits": r["exits"],
                "netUSD": f"{r['net']:.2f}",
                "returnPct": f"{r['net'] * 100 / spec['capital']:.2f}%",
                "maxDrawdownPct": f"{r['drawdown']:.2f}%",
            }
        return out

    def brief(report, size):
        figures = [f"{f['label']}: {f['value']}" for f in report.get("figures", [])]
        return {
            "verdict": report.get("verdict"),
            "summary": str(report.get("summary", ""))[:size],
            "figures": figures[:6],
            "period": report.get("period"),
        }

    out |= {k: spec.get(k) for k in ("title", "days")}
    out["hypothesis"] = str(spec.get("hypothesis", ""))[:300]
    if r.get("verdict"):
        out |= brief(r, 600)
        out["caveats"] = [str(c)[:160] for c in r.get("caveats", [])[:4]]
        out["sources"] = r.get("sources", [])[:5]
    if isinstance(r.get("recent"), dict) and spec.get("days") != 30:
        out["last30Days"] = brief(r["recent"], 300)
    return out


def started(row):
    """A check or backtest still running: what it covers and when it began, never
    figures, account details or code."""
    spec = row["spec"]
    out = {"id": str(row["id"]), "state": "running"}
    if row["kind"] == "experiment":
        keep = ("name", "symbol", "days")
        out |= {"kind": "backtest", "plan": {k: spec[k] for k in keep if k in spec}}
    else:
        symbols = spec.get("symbols")
        out |= {
            "kind": "idea",
            "title": spec.get("title"),
            "symbols": symbols[:5] if isinstance(symbols, list) else [],
            "days": spec.get("days"),
        }
    return out | {"startedAt": row["created"].isoformat(timespec="seconds")}


def clip(text, size, ends=False):
    """At most `size` characters: the start, or with `ends` the start and the end,
    where a long message often says what it changes."""
    text = " ".join(str(text).split())
    if len(text) <= size:
        return text
    if not ends:
        return text[: size - 1] + "…"
    head = size // 3
    return text[:head] + "…" + text[head + 1 - size :]


def excerpt(question, size):
    """The question in at most `size` characters: whole if it fits, otherwise the
    sentences that may correct something, wherever they are, then both ends of the
    other sentences. Also says whether any sentence may be a correction."""
    text = " ".join(str(question).split())
    # Split the original text, so line breaks still end sentences. A full stop ends
    # one too; the point in 620.75 does not.
    parts = re.split(r"(?<=[。！？；!?;\n])|(?<=\.)(?=\s|$)", str(question))
    parts = [" ".join(x.split()) for x in parts if x.strip()]
    said = " ".join(x for x in parts if CORRECTION.search(x))
    if len(text) <= size or not said:
        return clip(text, size, True), bool(said)
    said = clip(said, size, True)
    rest = " ".join(x for x in parts if not CORRECTION.search(x))
    room = size - len(said) - 1
    return said + (" " + clip(rest, room, True) if rest and room >= 20 else ""), True


def line(n, t):
    """One early turn in a few words, with what it created or decided."""
    question, corrects = excerpt(t["question"], 200)
    if not corrects:
        question = clip(question, 100, True)
    entry = {"turn": n, "question": question}
    if corrects:
        entry["possibleCorrection"] = True
    entry["answer"] = clip(t["answer"], 100)
    plan = (t.get("proposal") or {}).get("plan")
    if isinstance(plan, dict):
        entry["backtest"] = clip(f"{plan.get('name', '')} {plan.get('symbol', '')}", 80)
    if t.get("decision"):
        entry["decision"] = str(t["decision"])[:20]
    return entry


def digest(older, budget):
    """Early turns as short lines within `budget` characters: possible corrections
    first, then turns that created or decided something, then the newest, each
    group newest first. The stored turns stay unchanged. Returns the lines in
    conversation order and how many turns did not fit."""
    lines = [line(n, t) for n, t in older]

    def rank(e):
        acted = bool(e.keys() & {"backtest", "decision"})
        return "possibleCorrection" in e, acted, e["turn"]

    ranked = sorted(lines, key=rank, reverse=True)
    kept, used = [], 0
    for entry in ranked:
        used += len(json.dumps(entry, ensure_ascii=False))
        if used > budget:
            break
        kept.append(entry)
    return sorted(kept, key=lambda e: e["turn"]), len(lines) - len(kept)


def guided(turn):
    # Reconstruct a completed exchange without inventing answers to stopped turns.
    prior = turn.get("priorQuestions")
    if not isinstance(prior, list) or not prior:
        return turn
    start = [q[:3000] for q in prior[:12] if isinstance(q, str) and q.strip()]
    if not start:
        return turn
    latest = turn["question"]
    question = "\n".join([*start, latest])
    if len(question) > 1400:
        question = question[:495] + " … " + question[-900:]
    return turn | {"question": question}


def assemble(owner, query):
    """Return model context, memory references and history from server records."""
    if library.requested(query.question):
        return {"workspaceExperiments": library.snapshot(owner)}, [], []
    local_only = library.declined(query.question)
    memories = [] if local_only else recall(owner, query.question, True)
    refs = [
        {"id": str(m["id"]), "version": m["version"], "kind": m["kind"]}
        for m in memories
    ]
    context = {"memories": [{"kind": m["kind"], "body": m["body"]} for m in memories]}
    if local_only:
        context["localOnly"] = True
    if getattr(query, "prior_questions", None):
        context["interruptedQuestions"] = query.prior_questions
    if explanations.explaining(query.question):
        explanations.attach(context, owner, query.session_id)
    if not query.session_id:
        return context, refs, []
    jobs = session_jobs(owner, query.session_id)
    if jobs:
        context["jobs"] = jobs
    raw = session_turns(owner, query.session_id)
    turns = conversation(owner, query.session_id, raw)
    # Result receipts are not questions the person asked; their text is the
    # browser's. Follow-ups read the stored results instead, receipt or not.
    runs = findings(owner, query.session_id)
    if done := [finding(r) for r in runs if r["state"] != "active"]:
        context["results"] = done
    if running := [started(r) for r in runs if r["state"] == "active"]:
        context["running"] = running
    # The turn that started a check is not in history; the raw turns link it.
    if check := follow_up.latest(runs, raw):
        context["latestCheck"] = check
    turns = [guided(t) for t in turns if not receipt(t)]
    if not turns:
        return context, refs, []
    valid = active_versions(owner) if any(t.get("recall") for t in turns) else {}

    # Ignore model turns that used a since-revoked or edited memory.
    def usable(t):
        return all(valid.get(r["id"]) == r["version"] for r in t.get("recall", []))

    recent = [t for t in turns[-RECENT:] if usable(t)]
    if recent and (recent[-1] is not turns[-1] or len(recent[-1]["answer"]) > 600):
        # A filtered or truncated reply is not evidence of a single recommendation.
        context["skipWindowOffer"] = True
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
    numbered = [(n, t) for n, t in enumerate(turns[:-RECENT], 1) if usable(t)]
    older = [t for _, t in numbered]
    if older:
        tokens = set(terms(query.question))

        def score(t):
            return len(tokens.intersection(terms(t["question"])))

        picked = sorted(
            (t for t in reversed(older) if score(t)), key=score, reverse=True
        )[:3]
        context["earlier"] = []
        for n, t in numbered:
            if any(t is p for p in picked):
                question, corrects = excerpt(t["question"], 250)
                entry = {"turn": n, "question": question}
                if corrects:
                    entry["possibleCorrection"] = True
                context["earlier"].append(entry | {"answer": t["answer"][:300]})
        # Everything else early in the conversation, in what is left of the budget.
        left = EARLY - len(json.dumps(context["earlier"], ensure_ascii=False))
        chosen = {id(t) for t in picked}
        rest = [(n, t) for n, t in numbered if id(t) not in chosen]
        lines, omitted = digest(rest, left)
        if lines:
            context["digest"] = lines
        if omitted:
            context["digestOmitted"] = omitted
    # Keep the last proposal available beyond the rolling recent turns.
    last = next((t["proposal"] for t in reversed(older) if t.get("proposal")), None)
    if last and not any(t.get("proposal") for t in turns[-RECENT:]):
        context["older_proposal"] = json.dumps(last.get("plan"), ensure_ascii=False)[
            :1400
        ]
    return context, refs, history
