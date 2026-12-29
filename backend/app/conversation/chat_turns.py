"""Explicit stops within one API process. A disconnected stream is not a stop.

A request id is answered once: the database remembers it, so an identical request
sent again, to this process or another, is refused before it can write anything.
"""

import asyncio
from collections import OrderedDict
from time import monotonic

from app.database import connect
from app.errors import Conflict

# HTTP requests may arrive out of order. Keep a bounded set of stopped tokens
# for longer than the proxy timeout, so a late POST cannot restart a stopped turn.
_stopped = OrderedDict()
_active = {}


def _remember(key):
    now = monotonic()
    while _stopped and (len(_stopped) >= 4096 or next(iter(_stopped.values())) < now):
        _stopped.popitem(last=False)
    _stopped[key] = now + 150
    _stopped.move_to_end(key)


def _first(owner, session, request):
    with connect() as db:
        return bool(
            db.execute(
                """INSERT INTO chat_requests(owner,session_id,request_id)
                VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING 1""",
                (owner, session, request),
            ).fetchone()
        )


def _stopping(key):
    return _stopped.get(key, 0) > monotonic()


async def answer(owner, query, respond):
    if not query.request_id:
        return await respond()
    key = owner, query.session_id, query.request_id
    if key in _active or _stopping(key):
        raise Conflict("This question is already in progress or stopped")
    _active[key] = None  # Held while the id is recorded.
    try:
        if not await asyncio.to_thread(_first, *key):
            raise Conflict("This question was already answered")
        if _stopping(key):
            raise Conflict("Reply stopped")
        task = asyncio.create_task(respond())
        _active[key] = task
        return await task
    except asyncio.CancelledError:
        if key not in _stopped:
            raise
        raise Conflict("Reply stopped") from None
    finally:
        del _active[key]


async def stop(owner, body):
    key = owner, body.session_id, body.request_id
    _remember(key)
    task = _active.get(key)
    if not task or task.done():
        return False
    if not task.cancelling():
        task.cancel()
    # Wait for the session lock and capacity to be released before steering.
    await asyncio.wait([task])
    return True


async def write(fn, *args, interrupted=None):
    """A thread cannot be cancelled. Finish its write before releasing the turn."""
    task = asyncio.create_task(asyncio.to_thread(fn, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.gather(task, return_exceptions=True)
        if interrupted and not task.cancelled() and not task.exception():
            interrupted(task.result())
        raise
