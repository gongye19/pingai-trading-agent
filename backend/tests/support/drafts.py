"""Drafts in memory with the database store's version and start-once rules."""

from uuid import uuid4

from app.conversation import drafts
from app.errors import Conflict


class Drafts:
    def __init__(self):
        self.rows = []

    def current(self, owner, session):
        mine = [r for r in self.rows if (r["owner"], r["session"]) == (owner, session)]
        live = [r for r in mine if r["state"] == "open"] or [
            r for r in mine if r["state"] == "started"
        ]
        return self.public(live[-1]) if live else None

    @staticmethod
    def public(row):
        return {k: v for k, v in row.items() if k not in ("owner", "session")}

    def find(self, owner, key):
        return next(r for r in self.rows if r["owner"] == owner and r["id"] == key)

    def save(self, owner, session, draft, previous):
        if draft.get("id") is None:
            if previous and previous.get("id"):
                row = self.find(owner, previous["id"])
                if row["state"] != "open" or row["version"] != previous["version"]:
                    raise Conflict("Draft changed")
                row["state"] = "superseded"
            if any(
                r["state"] == "open" and (r["owner"], r["session"]) == (owner, session)
                for r in self.rows
            ):
                raise Conflict("Draft changed")
            row = dict(draft, id=str(uuid4()), owner=owner, session=session)
            self.rows.append(row)
            return self.public(row)
        row = self.find(owner, draft["id"])
        expected = previous["version"] if previous else draft["version"]
        if row["state"] != "open" or row["version"] != expected:
            raise Conflict("Draft changed")
        row.update({k: v for k, v in draft.items() if k != "id"})
        return self.public(row)

    def start(self, owner, draft):
        row = self.find(owner, draft["id"])
        if row["state"] != "open" or row["version"] != draft["version"]:
            return False
        row["state"] = "started"
        return True

    def link(self, owner, key, work_id):
        self.find(owner, key)["work_id"] = str(work_id)

    def reopen(self, owner, key):
        row = self.find(owner, key)
        if row["state"] == "started" and not row["work_id"]:
            row["state"] = "open"

    def retire(self, owner, key):
        row = self.find(owner, key)
        if row["state"] == "started" and row["kind"] in ("alert", "tracking", "news"):
            row["state"] = "cancelled"

    def retire_work(self, owner, work_id):
        for row in self.rows:
            if row["owner"] == owner and row.get("work_id") == str(work_id):
                if row["state"] == "started" and row["kind"] in (
                    "alert",
                    "tracking",
                    "news",
                ):
                    row["state"] = "cancelled"


def install(monkeypatch):
    store = Drafts()
    for name in ("current", "save", "start", "link", "reopen", "retire", "retire_work"):
        monkeypatch.setattr(drafts, name, getattr(store, name))
    return store
