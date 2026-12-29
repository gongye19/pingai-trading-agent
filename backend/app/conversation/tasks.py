"""One reply's view of the conversation's pending idea check, backtest, price
alert or conditional order.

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

from app import public_access
from app.contracts import Action
from app.conversation import (
    chat_turns,
    controls,
    drafts,
    interpreter,
    task_state,
    task_text,
    tools,
    tracking,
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
    "one_symbol": "One symbol only. Nothing started.",
    "other_price": "Alerts fire on the live price only. Never substitute another "
    "price. Nothing created.",
    "reduce_leverage": "A reduce-only order cannot change leverage. Nothing created.",
    "amount_over_capital": "The amount per trade exceeds the capital. Nothing started.",
    "window_too_short": "A strategy backtest needs at least 7 days. Nothing started.",
    "news_schedule": "Both an interval and a daily time are stated. The server asks "
    "the user to choose one. Nothing created.",
    "spot_market": "The user asked for spot or the share itself. Testnet runs perps "
    "only; never substitute a perp. Nothing created.",
    "perp_symbol": "The user asked for a perp, but the symbol is not a Testnet perp "
    "code. Never use the stock quote instead. Nothing created.",
    "market_lookup": "The Hyperliquid listing could not be read, so the stated "
    "market cannot be checked. Nothing created; the user may try again later.",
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
        self.answered = False  # The server already wrote this reply's answer.
        self.form = None  # Editable terms for a conditional order still missing some.
        self.failure = None  # The server's error when a claimed start failed.
        self.task_named = None  # The kind of task the reading says this is about.
        self.act_named = None  # What the reading says the message does with it.
        self.also = ()  # Separate requests the reading found in the same message.
        self.searched = False  # A scheduled search was written this reply.
        self.control = None  # The checked monitor control this message asks for.
        self.control_op = None  # The operation a message about controls names.
        self.existing = False  # Cancels or postpones a task that already exists.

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
        self.act_named = reading.act if reading else None
        self.also = tuple(reading.also) if reading else ()
        self.control = task_state.control_request(reading, self.question)
        if reading and reading.task == "control" and reading.terms.control:
            self.control_op = reading.terms.control.op
        opened = self.prior if self.open_before else None
        started = self.prior if self.prior and not opened else None
        # Cancelling or postponing an alert, order or search, naming at most its
        # asset or search words, while none of that kind was being set up before
        # this message, or only one for another asset or search: only one
        # already created can be meant, and neither act changes it or copies it
        # into a draft. A postponement stating the terms of a new one, or of the
        # pending one, still keeps them, as before.
        dropping = reading and reading.act in ("cancel", "defer")
        if dropping and reading.task in task_text.CREATED:
            same = opened and opened["kind"] == reading.task
            pointing = reading.act == "cancel" or task_state.names_only(reading)
            self.existing = bool(
                pointing
                and (not same or task_state.names_other(reading, opened, self.said))
            )
        if started and started["kind"] in task_text.CREATED:
            # A started alert's or order's terms carry only into the next message,
            # and only when it changes them while the card still waits (turning
            # the order into an alert or the reverse is a change). They then live
            # on in that change alone, so cancelling it cannot bring them back.
            await self.retire(started)
            carried = reading and reading.act in ("update", "defer")
            if not (carried and reading.task in task_text.CREATED):
                started = None
        if self.existing:
            outcome = task_state.Outcome(opened, reading.act)
        else:
            outcome = task_state.apply(
                opened, reading, self.said, self.question, started
            )
        if (
            outcome.changed
            and outcome.draft
            and outcome.draft["kind"] in task_text.WATCH
        ):
            outcome.draft = await asyncio.to_thread(listed, outcome.draft)
        if outcome.changed and outcome.draft:
            try:
                outcome.draft = await self.save(outcome.draft, opened)
            except Conflict:
                outcome = task_state.Outcome(opened, None)
        self.outcome = outcome
        return outcome

    async def held(self):
        """Whether the model's words must wait for the server's text: the message
        is about monitor controls, which only the server answers, cancels or
        postpones a task, or could not be read, so nothing it says can be
        checked."""
        await self.settle()
        # A cancel or postponement of a task: the server states what it did to
        # the draft, or asks which existing task is meant (04: no early claims).
        dropping = self.act_named in ("cancel", "defer")
        return (
            self.task_named == "control"
            or self.act_named is None
            or (dropping and self.task_named not in (None, "none"))
        )

    def about_existing(self):
        """A cancel or postponement of an alert, order or search that was not being
        set up before this message, judged from the state before it: the server
        answers and asks for the operation and task."""
        return self.existing

    async def retire(self, draft):
        if self.stored and draft.get("id"):
            await chat_turns.write(drafts.retire, self.owner, draft["id"])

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
            pending = (
                f" The user's pending task kind is {draft['kind']}."
                if draft and draft["state"] == "open"
                else ""
            )
            return HELD | {
                "error": "clarification_required",
                "detail": f"No pending {kind} from the user's words in this "
                f"conversation.{pending} Nothing started.",
            }
        if outcome.act not in task_state.START:
            return HELD | {
                "error": "policy_blocked",
                "detail": "The user did not ask to start it now. Nothing started. "
                "Answer in text.",
            }
        if gaps := task_state.missing(draft):
            ask = (
                "Ask the user"
                if kind in task_text.CREATED
                else "Ask the user, or suggest values with offer_terms"
            )
            return HELD | {
                "error": "clarification_required",
                "detail": f"Missing: {', '.join(gaps)}. {ask}. Nothing started.",
            }
        if outcome.rejected:
            return HELD | {
                "error": "clarification_required",
                "detail": "These terms did not match the user's words: "
                f"{', '.join(outcome.rejected)}. Nothing started.",
            }
        if reason := task_state.blocked(draft):
            detail = DETAIL.get(reason, "The terms cannot run as stated.")
            return HELD | {"error": "policy_blocked", "detail": detail}
        if not task_state.ready(draft, outcome.act):
            return HELD | {
                "error": "clarification_required",
                "detail": "The user has not confirmed these terms. The server will "
                "ask. Nothing started.",
            }
        return None

    async def watching(self):
        """This message asks for a conditional order: one order, kept as one alert."""
        outcome = await self.settle()
        return outcome.act in task_state.START and self.task_named == "tracking"

    async def search(self, action):
        """(refusal, drafted). A scheduled search is written from the user's stored
        draft exactly as it holds it, once per version; beside another drafted
        task, only when the reading names one in also. At most one per reply. The
        judge still checks the user's words after this."""
        await self.settle()
        if self.act_named is None:
            return UNREAD, False
        if self.searched:
            return HELD | {
                "error": "policy_blocked",
                "reason": "budget",
                "detail": "One scheduled search per reply. Nothing more was "
                "created. Ask about any other one after this.",
            }, False
        if self.task_named == "news":
            if refusal := await self.gate("news"):
                return refusal, False
            if wrong := task_state.news_mismatch(self.outcome.draft, action):
                return self.mismatch(wrong), False
            return None, True
        return self.beside("news", "a scheduled news search"), False

    async def trade(self):
        """None when an immediate trade may be proposed beside the message's task.
        With no drafted task read, the judge alone decides as before, except that
        a message that postpones or only discusses never trades. Cancelling with
        no task named may be about exchange orders, so the judge reads it."""
        await self.settle()
        if self.act_named in ("defer", "discuss"):
            return self.beside("trade", "a trade")
        if self.act_named is None or self.task_named == "none":
            return None
        return self.beside("trade", "a trade")

    def beside(self, kind, noun):
        if self.act_named in ("cancel", "defer", "discuss"):
            return HELD | {
                "error": "policy_blocked",
                "detail": "The user did not ask to start anything now. Nothing was "
                "created. Answer in text.",
            }
        if kind in self.also:
            return None
        if self.task_named == "none":
            return HELD | {
                "error": "policy_blocked",
                "detail": f"The user did not ask for {noun} now. Nothing was "
                "created. Answer in text.",
            }
        return HELD | {
            "error": "policy_blocked",
            "detail": f"The user asked for a {task_text.NOUN[self.task_named][1]}, "
            f"not {noun}. Nothing was created.",
        }

    async def order_gaps(self, draft):
        """What a conditional order still needs, read against the Testnet market."""
        found = await asyncio.to_thread(tracking.resolve, tracking.from_draft(draft))
        return tracking.gaps(found), found

    async def watch(self, action):
        """None when this proposed alert is the user's open alert or conditional
        order exactly as the draft holds it, else an error for the model. With a
        conditional order still missing terms, also the terms to ask about."""
        kind = "tracking" if action.side else "alert"
        if kind == "tracking" and public_access.research_only():
            # No orders here: nothing to ask about, and the server says so.
            await self.settle()
            return HELD | {
                "error": "policy_blocked",
                "detail": "This site is research only, without orders. Nothing "
                "was created.",
            }, None
        refusal = await self._gate(kind)
        draft = self.outcome.draft
        found = None
        pending = (
            kind == "tracking"
            and self.outcome.act in task_state.START
            and draft
            and draft["state"] == "open"
            and draft["kind"] == kind
            and not task_state.blocked(draft)
        )
        gaps = []
        if pending:
            # Read once: the Testnet mid may set a direction the user left open.
            gaps, found = await self.order_gaps(draft)
            if gaps and not refusal:
                refusal = HELD | {
                    "error": "clarification_required",
                    "detail": f"Ask the user for: {', '.join(gaps)}. Nothing created.",
                }
        if refusal:
            return refusal, found if gaps else None
        if kind == "alert":
            if wrong := task_state.alert_mismatch(draft, action):
                return self.mismatch(wrong), None
            return None, None
        if reason := tracking.mismatch(found, action):
            return HELD | {"error": "clarification_required", "detail": reason}, None
        return None, None

    async def ask_order(self):
        """The server's question for the pending conditional order."""
        outcome = await self.settle()
        draft = outcome.draft
        self.answered = True
        if outcome.act is None:
            return task_text.pick(task_text.UNREAD, self.zh), None
        if not draft or draft["state"] != "open" or draft["kind"] != "tracking":
            self.answered = False
            raise ModelRetry(
                "No conditional order is pending from the user's words. Answer in text."
            )
        if reason := task_state.blocked(draft):
            return task_text.blocked(draft, reason, self.zh), None
        gaps, found = await self.order_gaps(draft)
        if not gaps:
            # Nothing to ask: the server states the draft, as for any question
            # the model writes about it, instead of sending the model round again.
            self.asked = True
            said = await self.state(outcome)
            return said[0] if said else task_text.progress(draft, [], self.zh), None
        return tracking.clarify(self.question, found), found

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
        if outcome.draft and outcome.draft["kind"] in task_text.CREATED:
            raise ModelRetry(
                "Suggestions are for idea checks and backtests only. The server asks "
                "for an alert's or order's missing terms. Answer in text."
            )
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
        if self.control is not None and self.owner:
            return await self.controls(deps)
        if self.task_named == "control" and not deps.actions and not deps.approval:
            # About controls without asking for one now (cancelled, postponed,
            # discussed): nothing changes, and the server says so, never the model.
            self.answered = True
            deps.answer = task_text.control_unchanged(
                self.act_named, self.control_op, self.zh
            )
            return
        unsure = deps.control_tried or self.about_existing()
        if unsure and not deps.actions and not deps.approval:
            # A control the model tried itself, or a cancel or postponement of a
            # task that already exists: the server cannot confirm which control is
            # meant, so it asks; the model's words about it never stand.
            self.answered = True
            unread = self.act_named is None
            text = task_text.CONTROL_UNREAD if unread else task_text.CONTROL_UNSURE
            deps.answer = task_text.pick(text, self.zh)
            return
        if self.started or self.offered or self.answered or deps.approval:
            return
        if deps.unmet:
            # The server's own question for the conditional order already stands.
            if outcome.rejected:
                note = task_text.rejected(outcome.rejected, self.zh)
                deps.answer = joined(deps.answer, note)
            return
        if deps.asked and not self.asked:
            return  # A question the server wrote; not about this draft.
        deps.answer = await self.reply(outcome, deps.answer)
        if self.form:
            deps.form = self.form

    async def controls(self, deps):
        """Monitor controls from the user's checked words alone: the server finds
        the jobs and proposes one card each. A card runs only by its own command
        with the current revision; nothing here pauses, resumes, runs or deletes."""
        self.answered = True
        if self.control.get("unread"):
            deps.answer = task_text.pick(task_text.CONTROL_UNREAD, self.zh)
            return
        found = await asyncio.to_thread(
            controls.resolve, self.owner, self.control, controls.LIMIT
        )
        deps.control = found
        cards = []
        if found.valid:
            try:
                for job in found.jobs:
                    action = Action(kind=found.operation, target=job["target"])
                    cards.append(
                        await chat_turns.write(
                            tools.dispatch, self.owner, action, self.session, True
                        )
                    )
            except Exception:
                cards = []  # Proposals only: none is shown unless all are.
        deps.actions.extend(c for c in cards if c not in deps.actions)
        deps.answer = found.answer(self.zh, bool(cards))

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
            if live:
                return task_text.pick(task_text.UNCHANGED, zh), True
            # Unread with nothing pending: nothing the model says can be checked,
            # and a claimed change would be false, so the server says nothing
            # was created, changed or run (INT-02 S3b).
            return task_text.pick(task_text.NOT_READ, zh), True
        if outcome.cancelled:
            return task_text.cancelled(draft, zh), True
        if live and draft["kind"] == "tracking" and public_access.research_only():
            # No orders here: no form and no question about an order's terms.
            return task_text.pick(task_text.RESEARCH_ONLY, zh), True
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
            if draft["kind"] == "tracking":
                gaps, found = await self.order_gaps(draft)
                if gaps:
                    self.form = tracking.form(found)
                    return tracking.clarify(self.question, found), True
            elif gaps := task_state.missing(draft):
                return task_text.progress(draft, gaps, zh), True
            confirmed = draft["confirmed"] == draft["version"]
            asking = task_state.needs_confirmation(draft) or outcome.act == "confirm"
            if asking and not confirmed:
                return await self.ask_to_confirm(draft, draft), True
            if self.failure:
                # The server's own error, never the model's account of it.
                return task_text.failed(draft, self.failure, zh), True
            if draft["kind"] in task_text.CREATED and not self.attempted:
                # Ready, yet the model neither created it nor may say why: the
                # server recaps the terms, and the user's confirmation creates it.
                return await self.ask_to_confirm(draft, draft), True
            if self.attempted or self.asked:
                # Nothing started. A refused start keeps the model's account of
                # why; a question of its own about the draft is replaced.
                return task_text.progress(draft, [], zh), self.asked
            return None
        if outcome.act == "confirm" and self.attempted:
            return task_text.pick(task_text.NOTHING_OFFERED, zh), True
        if self.asked and live:
            # Whatever the reading, the model's own question about a pending draft
            # is never shown: the server states what it holds.
            return task_text.progress(draft, task_state.missing(draft), zh), True
        return None


def listed(draft):
    """Mark each symbol of an alert or order that Hyperliquid lists, so a spot
    request on a listed coin is refused. A failed lookup is marked None: a spot
    request is refused as if listed, and an explicit perp is not created."""
    from app.market import markets

    def mark(symbol):
        try:
            return symbol | {"listed": bool(markets.venue(symbol["ticker"]))}
        except Exception:
            return symbol | {"listed": None}

    entry = draft["terms"].get("symbols")
    if not entry:
        return draft
    symbols = [mark(s) for s in entry["value"]]
    terms = draft["terms"] | {"symbols": entry | {"value": symbols}}
    return draft | {"terms": terms}


def joined(answer, note):
    return ((answer or "").rstrip() + "\n\n" + note).strip()
