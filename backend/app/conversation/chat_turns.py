"""Explicit stops within one API process. A disconnected stream is not a stop."""

import asyncio
from collections import OrderedDict
from time import monotonic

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


async def answer(owner, query, respond):
    if not query.request_id:
        return await respond()
    key = owner, query.session_id, query.request_id
    if key in _active or _stopped.get(key, 0) > monotonic():
        raise Conflict("This question is already in progress or stopped")
    task = asyncio.create_task(respond())
    _active[key] = task
    try:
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
