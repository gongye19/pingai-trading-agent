"""Public trial configuration and persistent limits shared by API and worker.

Charge one provider attempt up front, even if the caller cancels or the wire
fails. Each additional model call must first obtain another unit. There is no
billing estimate here: use a separate currency cap at the model provider.
"""

import asyncio
import hmac
import ipaddress
import os
import re
from contextvars import ContextVar
from dataclasses import dataclass

import psycopg

from app import database
from app.errors import Forbidden, Problem, Unavailable

# Per UTC minute, by source and across the site. Do not let reads consume the
# stop/disable budget or a model limit block access to history.
LIMITS = {
    "identity": (30, 300),
    "password": (8, 50),
    "authorize": (10, 100),
    "turn": (24, 120),
    "stop": (60, 400),
    "market": (150, 900),
    "action": (45, 300),
    "workspace": (300, 1800),
}
DAILY = {"SITE": 500, "IP": 150, "USER": 50}
source = ContextVar("source", default=None)


class Limit(Problem):
    status = 429
    kind = "policy_blocked"


def enabled():
    # Match the Web proxy even when provisioning is only half complete.
    return (
        "PINGAI_PUBLIC_ORIGIN" in os.environ
        or "PINGAI_SERVICE_TOKEN" in os.environ
        or any(name.startswith("RAILWAY_") for name in os.environ)
    )


def research_only():
    """Railway stays research-only unless explicitly deployed for Testnet."""
    return (
        any(name.startswith("RAILWAY_") for name in os.environ)
        and os.getenv("PINGAI_WORKSPACE_MODE") != "testnet"
    )


def hosted_source(provider):
    return (
        os.getenv("PINGAI_WORKSPACE_MODE") == "testnet"
        and os.getenv(f"PINGAI_HOSTED_{provider}") == "1"
    )


def require_accounts():
    if research_only():
        raise Forbidden("Research only. Accounts, wallets and trading are unavailable.")


def daily():
    caps = {}
    for key, default in DAILY.items():
        value = os.getenv(f"PINGAI_{key}_DAILY_REQUESTS", str(default))
        if not re.fullmatch(r"[0-9]{1,8}", value):
            raise Unavailable("Invalid daily request limit")
        caps[key] = int(value)
    return caps


def config():
    origin = os.getenv("PINGAI_PUBLIC_ORIGIN", "")
    token = os.getenv("PINGAI_SERVICE_TOKEN", "")
    if not (
        re.fullmatch(r"https://[a-z0-9-]+(?:\.[a-z0-9-]+)+", origin)
        and re.fullmatch(r"[!-~]{32,256}", token)
        and os.getenv("DATABASE_URL", "").strip()
        and os.getenv("GLM_PROFILE", "standard") == "standard"
        and os.getenv("LLM_API_KEY", "").strip()
    ):
        raise Unavailable("Public workspace is not configured")
    daily()
    return origin, token


def ready():
    if enabled():
        config()
        if not research_only() and os.getenv("PINGAI_WORKSPACE_MODE") == "testnet":
            from app.execution import agent_keys

            if agent_keys.key() is None:
                raise Unavailable("Testnet wallet storage is not configured")
        with database.connect() as db:
            db.execute("SELECT 1 FROM public_usage,public_job_sources LIMIT 0")


def authenticate(origin, service, client_ip):
    expected, token = config()
    if origin != expected or not hmac.compare_digest(service.encode(), token.encode()):
        raise Forbidden("Invalid workspace proxy")
    try:
        ip = ipaddress.ip_address(client_ip)
    except ValueError:
        raise Forbidden("Missing client address") from None
    if "%" in client_ip:
        raise Forbidden("Invalid client address")
    if isinstance(ip, ipaddress.IPv6Address):
        ip = (
            ip.ipv4_mapped
            or ipaddress.ip_network((ip, 64), strict=False).network_address
        )
    return hmac.digest(token.encode(), ip.packed, "sha256").hex()


def debit(db, group, scopes, *, day=False):
    """Always lock global first. Any exceeded cap rolls back all increments.
    Returns the window that was charged."""
    window = None
    for scope, cap in scopes:
        row = db.execute(
            """INSERT INTO public_usage AS u(bucket,window_start,used)
            VALUES (%s,date_trunc(%s, now(), 'UTC'),1)
            ON CONFLICT(bucket) DO UPDATE SET
              window_start=greatest(u.window_start, excluded.window_start),
              used=CASE WHEN u.window_start<excluded.window_start
                        THEN 1 ELSE u.used+1 END
            WHERE u.used<%s OR u.window_start<excluded.window_start
            RETURNING used,window_start""",
            (f"{group}:{scope}", "day" if day else "minute", cap),
        ).fetchone()
        if cap == 0 or not row:
            raise Limit(
                "Daily AI request limit reached. Resets at 00:00 UTC."
                if day
                else "Too many requests. Try again in one minute."
            )
        window = row["window_start"]
    return window


def rate(group, network):
    ip, site = LIMITS[group]
    try:
        with database.connect() as db:
            debit(db, group, [("site", site), (network, ip)])
            if group == "identity":
                db.execute(
                    "DELETE FROM public_usage "
                    "WHERE window_start<now()-interval '2 days'"
                )
    except psycopg.Error:
        raise Unavailable("Workspace usage unavailable") from None


def workspace(db, group, owner):
    # Authenticated actions also have a per-account budget across networks.
    if enabled():
        ip, _ = LIMITS[group]
        debit(db, group, [("user:" + str(owner), ip)])


def remember(db, key):
    """Associate a background run with its originating browser's network."""
    if enabled():
        if not source.get():
            raise Forbidden("Missing job origin")
        db.execute(
            """INSERT INTO public_job_sources(work_id,source) VALUES(%s,%s)""",
            (key, source.get()),
        )


def model_unit(owner, network, *, first=False, claim=None):
    if not network or not owner:
        raise Forbidden("Missing AI request origin")
    caps = daily()
    try:
        with database.connect() as db:
            # Claim and payment commit together. An invalid approval costs nothing,
            # and exhausted credit rolls the claim back so it can still be refused.
            result = claim(db) if claim else None
            if first:
                debit(db, "chat", [("user:" + str(owner), 12)])
            window = debit(
                db,
                "glm",
                [
                    ("site", caps["SITE"]),
                    (network, caps["IP"]),
                    ("user:" + str(owner), caps["USER"]),
                ],
                day=True,
            )
            return result, window
    except psycopg.Error:
        raise Unavailable("AI usage unavailable") from None


@dataclass
class Allowance:
    owner: object
    network: str
    prepaid: bool = True
    window: object = None  # The UTC day that paid for the prepaid unit.


_run = ContextVar("paid_request", default=None)


async def begin(owner, *, claim=None):
    """Reserve a GLM call before side effects or alongside an approval claim."""
    if enabled():
        network = source.get()
        result, window = await asyncio.to_thread(
            model_unit, owner, network, first=True, claim=claim
        )
        _run.set(Allowance(owner, network, window=window))
        return result


def refund(owner, network, window):
    """Return a GLM unit to the day that paid for it, never to a later day."""
    try:
        with database.connect() as db:
            # Lock in debit()'s order so a concurrent charge cannot slip between.
            for scope in ("site", network, "user:" + str(owner)):
                key = ("glm:" + scope, window)
                row = db.execute(
                    """SELECT used FROM public_usage
                    WHERE bucket=%s AND window_start=%s FOR UPDATE""",
                    key,
                ).fetchone()
                if row and row["used"] > 1:
                    db.execute(
                        """UPDATE public_usage SET used=used-1
                        WHERE bucket=%s AND window_start=%s""",
                        key,
                    )
                elif row:
                    db.execute(
                        "DELETE FROM public_usage WHERE bucket=%s AND window_start=%s",
                        key,
                    )
    except psycopg.Error:
        raise Unavailable("AI usage unavailable") from None


async def unused():
    """A fixed server reply did not call the model. The limit checks and the
    per-minute request count still applied; only the prepaid GLM unit returns."""
    if enabled():
        current = _run.get()
        if current and current.prepaid:
            current.prepaid = False
            await asyncio.to_thread(
                refund, current.owner, current.network, current.window
            )


async def before_model():
    if enabled():
        current = _run.get()
        if not current:
            raise Forbidden("Missing AI request budget")
        if current.prepaid:
            current.prepaid = False
        else:
            await asyncio.to_thread(model_unit, current.owner, current.network)


def begin_job(job):
    if not enabled():
        return
    _run.set(None)
    with database.connect() as db:
        row = db.execute(
            "SELECT source FROM public_job_sources WHERE work_id=%s", (job["id"],)
        ).fetchone()
        if not row:
            raise Forbidden("Missing background job origin")
        network = row["source"]
        owner = job["owner"]
        debit(db, "worker", [("site", 240), (network, 90), ("user:" + str(owner), 30)])
    if job["kind"] == "idea":
        model_unit(owner, network)
        _run.set(Allowance(owner, network))
