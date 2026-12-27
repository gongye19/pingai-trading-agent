"""Account owner actions are separate from chat, agents and order APIs."""

import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import SecretStr

from app.accounts import Owner
from app.contracts import Strict
from app.errors import Invalid
from app.execution import account_controls as controls
from app.execution.account_actions import Address, Request

router = APIRouter(prefix="/account")


class Section(Strict):
    address: Address
    section: Literal[
        "transfer", "withdraw", "funding", "staking", "mode", "vaults", "vault"
    ]
    vault: Address | None = None


class Confirmation(Strict):
    id: UUID
    signature: SecretStr


@router.get("/controls")
def recent(owner: Owner):
    return controls.recent(owner)


@router.post("/inspect")
def inspect(body: Section, owner: Owner):
    if (body.section == "vault") != bool(body.vault):
        raise Invalid("Check the selected vault")
    return controls.inspect(owner, body.address, body.section, body.vault)


@router.post("/prepare")
def prepare(body: Request, owner: Owner):
    return controls.prepare(owner, body)


@router.post("/confirm")
def confirm(body: Confirmation, owner: Owner):
    signature = body.signature.get_secret_value()
    if not re.fullmatch(r"0x[0-9a-fA-F]{130}", signature):
        raise Invalid("Expected a wallet signature")
    return controls.confirm(owner, body.id, signature)
