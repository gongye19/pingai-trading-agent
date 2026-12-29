"""One reply's view of the conversation's pending idea check or backtest.

The reading starts with the reply and runs beside the main model, so ordinary
answers are not delayed by it. A tool that would start or offer something, and
the end of the reply, wait for it (bounded by the reading's own time limit),
apply it once to the stored draft and decide. Without a valid reading nothing
starts. A reading never approves a card, a trade or a publication.
"""

import asyncio
import contextvars
import re

from pydantic_ai import ModelRetry

from app.conversation import (
    chat_turns,
    drafts,
    interpreter,
    task_state,
    task_text,
)
from app.errors import Conflict

# Calls of this reply that got past every check and began to start their work.
# A stream shows a backtest or idea step only for these (streaming.Steps).
RUNNING = contextvars.ContextVar("running_starts", default=None)


def running(call_id):
    if (calls := RUNNING.get()) is not None:
        calls.add(call_id)


# A refusal while the draft waits for the user. Nothing ran, so no progress step
# shows for it (streaming.Steps); the server's reply says what happens next.
HELD = {"held": True}
UNREAD = HELD | {
    "error": "clarification_required",
    "detail": "The user's intent for this message could not be confirmed. Nothing "
    "started. Ask them to say it again.",
}
DETAIL = {
    "hold_to_end_too_long": "Holding to the end needs more than 365 sessions. "
    "Never shorten it. Nothing started.",
    "amount_unit": "Backtests size each buy in USD only. Never convert the stated "
    "size. Nothing started.",
    "basis_unsupported": "The last buy price is not a supported basis. Never "
    "substitute another. Nothing started.",
    "one_symbol": "A strategy backtest takes one symbol. Nothing started.",
    "amount_over_capital": "The amount per trade exceeds the capital. Nothing started.",
    "window_too_short": "A strategy backtest needs at least 7 days. Nothing started.",
}


class Turn:
    def __init__(self, owner, session, question, earlier=()):
        self.owner, self.session = owner, session
        self.question = question
        self.earlier = tuple(earlier)
        self.said = "\n".join([*self.earlier, question])
        self.zh = bool(re.search(r"[\u4e00-\u9fff]", question))
        self.prior = None  # The stored open or latest started draft.
        self.reading = None
        self.outcome = None
        self._settling = None
        self.attempted = False  # A start or an offer was tried this reply.
        self.offered = False
        self.started = False
        self.refused = False  # A start was refused: no further start this reply.
        self.asked = False  # The model asked its own question about the draft.
        self.task_named = None  # The kind of task the reading says this is about.

    @property
    def stored(self):
        return bool(self.owner and self.session)

    @property
    def open_before(self):
        return bool(self.prior and self.prior["state"] == "open")

    async def begin(self, before):
        """Load the draft and start the reading beside the main model."""
        if self.stored:
            self.prior = await asyncio.to_thread(
                drafts.current, self.owner, self.session
            )
        self.reading = asyncio.create_task(
            interpreter.read(
                self.question, self.earlier, before, task_state.public(self.prior)
            )
        )

    def context(self):
        return task_state.public(self.prior)

    async def settle(self):
        if self._settling is None:
            self._settling = asyncio.ensure_future(self._settle())
        return await asyncio.shield(self._settling)

    async def _settle(self):
        try:
            reading = await self.reading if self.reading else None
        except Exception:
            reading = None
        self.task_named = reading.task if reading else None
        opened = self.prior if self.open_before else None
        started = self.prior if self.prior and not opened else None
        outcome = task_state.apply(opened, reading, self.said, self.question, started)
        if outcome.changed and outcome.draft:
            try:
                outcome.draft = await self.save(outcome.draft, opened)
            except Conflict:
                outcome = task_state.Outcome(opened, None)
        self.outcome = outcome
        return outcome

    async def save(self, draft, previous):
        if not self.stored:
            return draft
        return await chat_turns.write(
            drafts.save, self.owner, self.session, draft, previous
        )

    async def gate(self, kind):
        """None when this draft may start now, else an error for the model. The
        reading is fixed for the reply, so a refusal stands until the next one."""
        refusal = await self._gate(kind)
        self.refused = self.refused or refusal is not None
        return refusal

    async def _gate(self, kind):
        self.attempted = True
        outcome = await self.settle()
        draft = outcome.draft
        if outcome.act is None:
            return UNREAD
        if not draft or draft["state"] != "open" or draft["kind"] != kind:
            return HELD | {
                "error": "clarification_required",
                "detail": f"No pending {kind} from the user's words in this "
                "conversation. Nothing started.",
            }
        if outcome.act not in task_state.START:
            return HELD | {
                "error": "policy_blocked",
                "detail": "The user did not ask to start it now. Nothing started. "
                "Answer in text.",
            }
        if gaps := task_state.missing(draft):
            return HELD | {
                "error": "clarification_required",
                "detail": f"Missing: {', '.join(gaps)}. Ask the user, or suggest "
                "values with offer_terms. Nothing started.",
            }
        if outcome.rejected:
            return HELD | {
                "error": "clarification_required",
                "detail": "These terms did not match the user's words: "
                f"{', '.join(outcome.rejected)}. Nothing started.",
            }
        if reason := task_state.blocked(draft):
            return HELD | {"error": "policy_blocked", "detail": DETAIL[reason]}
        if not task_state.ready(draft, outcome.act):
            return HELD | {
                "error": "clarification_required",
                "detail": "The user has not confirmed these terms. The server will "
                "ask. Nothing started.",
            }
        return None

    def mismatch(self, names):
        return HELD | {
            "error": "clarification_required",
            "detail": "Use exactly the terms in context.task, as the user stated "
            f"them. Different: {', '.join(names)}. Nothing started.",
        }

    async def claim(self):
        """Take this draft version for one start."""
        if self.started:
            return False
        draft = self.outcome.draft
        if self.stored:
            if not await chat_turns.write(drafts.start, self.owner, draft):
                return False
        self.started = True
        return True

    async def link(self, work_id):
        if self.stored:
            key = self.outcome.draft["id"]
            await chat_turns.write(drafts.link, self.owner, key, work_id)

    async def release(self):
        """The claimed start failed: the same draft may start again."""
        self.started = False
        if self.stored:
            key = self.outcome.draft["id"]
            await chat_turns.write(drafts.reopen, self.owner, key)

    async def offer(self, terms):
        """Suggest values for missing terms; returns the server's question."""
        self.attempted = True
        outcome = await self.settle()
        if outcome.act is None:
            self.offered = True
            return task_text.pick(task_text.UNREAD, self.zh)
        if outcome.act not in task_state.START:
            # Suggestions are recorded only when the user asks to go ahead with
            # the task; otherwise nothing is offered and the server says what it
            # holds.
            self.offered = True
            fallback = (
                task_text.NOT_NOW
                if outcome.act == "defer"
                else task_text.NOTHING_STARTED
            )
            answer = await self.reply(outcome, task_text.pick(fallback, self.zh))
            draft = outcome.draft
            if answer == task_text.pick(fallback, self.zh) and draft:
                if draft["state"] == "open":
                    gaps = task_state.missing(draft)
                    deferred = outcome.act == "defer"
                    answer = task_text.progress(draft, gaps, self.zh, deferred)
            return answer
        draft = outcome.draft
        if not draft or draft["state"] != "open":
            raise ModelRetry("Nothing is pending to suggest terms for. Answer in text.")
        new, conflicts = task_state.offer(draft, terms)
        if conflicts:
            raise ModelRetry(
                f"Keep the user's own {', '.join(conflicts)}. Offer only missing terms."
            )
        if gaps := task_state.missing(new):
            raise ModelRetry(
                f"Offer every missing term in one call ({', '.join(gaps)}), or ask "
                "in text."
            )
        self.offered = True
        if reason := task_state.blocked(new):
            return task_text.blocked(new, reason, self.zh)
        return await self.ask_to_confirm(new, draft)

    async def ask_to_confirm(self, draft, previous):
        draft = draft | {"offered": draft["version"]}
        try:
            draft = await self.save(draft, previous)
        except Conflict:
            return task_text.pick(task_text.UNREAD, self.zh)
        self.outcome.draft = draft
        return task_text.recap(draft, self.zh)

    async def finish(self, deps):
        """The server states what this message did to the draft. The model's words
        about a draft are never trusted to state it, streamed or not."""
        outcome = await self.settle()
        if self.started or self.offered or deps.approval:
            return
        if deps.asked and not self.asked:
            return  # A conditional-order question; not about this draft.
        deps.answer = await self.reply(outcome, deps.answer)

    async def reply(self, outcome, answer):
        if said := await self.state(outcome):
            text, replace = said
            answer = text if replace else joined(answer, text)
        if outcome.rejected:
            answer = joined(answer, task_text.rejected(outcome.rejected, self.zh))
        return answer

    async def state(self, outcome):
        """The server's text, and whether it replaces the model's."""
        draft, zh = outcome.draft, self.zh
        live = bool(draft) and draft["state"] == "open"
        if outcome.act is None:
            if self.attempted:
                return task_text.pick(task_text.UNREAD, zh), True
            # Unread with a draft pending: the model cannot know what was kept,
            # so its words about it are replaced by what the server holds.
            return (task_text.pick(task_text.UNCHANGED, zh), True) if live else None
        if outcome.cancelled:
            return task_text.cancelled(draft, zh), True
        named = (draft or {}).get("kind"), "none"
        about = live and (outcome.changed or self.task_named in named)
        if outcome.act == "defer" and about:
            if reason := task_state.blocked(draft):
                return task_text.blocked(draft, reason, zh), True
            # Nothing is offered while postponed: a later "go" gets the recap first.
            gaps = task_state.missing(draft)
            return task_text.progress(draft, gaps, zh, deferred=True), True
        moved = outcome.changed or self.attempted or outcome.act == "confirm"
        if live and moved and outcome.act in task_state.START:
            if reason := task_state.blocked(draft):
                return task_text.blocked(draft, reason, zh), True
            if gaps := task_state.missing(draft):
                return task_text.progress(draft, gaps, zh), True
            confirmed = draft["confirmed"] == draft["version"]
            asking = task_state.needs_confirmation(draft) or outcome.act == "confirm"
            if asking and not confirmed:
                return await self.ask_to_confirm(draft, draft), True
            if self.attempted or self.asked:
                # Nothing started. A failed start keeps the model's account of why;
                # a question of its own about the draft is replaced.
                return task_text.progress(draft, [], zh), self.asked
            return None
        if outcome.act == "confirm" and self.attempted:
            return task_text.pick(task_text.NOTHING_OFFERED, zh), True
        if self.asked and live:
            # Whatever the reading, the model's own question about a pending draft
            # is never shown: the server states what it holds.
            return task_text.progress(draft, task_state.missing(draft), zh), True
        return None


def joined(answer, note):
    return ((answer or "").rstrip() + "\n\n" + note).strip()
