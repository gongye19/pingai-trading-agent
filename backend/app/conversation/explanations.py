"""Bounded, read-only evidence for a follow-up in the original conversation."""

import re
from datetime import UTC, datetime

from app.automation import work
from app.execution import orders

WHY = re.compile(
    r"为什么|为何|怎么(?:没|会|就|又)|依据|理由|根据什么|原因|成交了吗|"
    r"\b(?:why|how come|what (?:made|triggered|led to)|did (?:it|you) fill)\b",
    re.I,
)


def explaining(question):
    return bool(WHY.search(question))


def records(owner, session, key=None):
    """Never substitute a similar trade from a different session."""
    if not session and not key:
        return []
    rows = orders.receipts(owner, session, key) + work.decisions(owner, session, key)
    return sorted(rows, key=lambda row: row["at"], reverse=True)


def attach(context, owner, session):
    context["asOf"] = datetime.now(UTC).isoformat()
    context["decisionRecords"] = records(owner, session)


def references(rows):
    return [{k: row[k] for k in ("id", "kind", "at", "title", "state")} for row in rows]
