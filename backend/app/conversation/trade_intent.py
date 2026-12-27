"""Refuse incompatible trade proposals before the Agent can create a review."""

import re

from app.contracts import Action, dangerous, direct_order_requested

CAPABILITIES = """
Describe available actions from the tools, even when the user is not connected.
Capability questions are read-only. Distinguish a missing permission from a missing
feature. Chat reviews Testnet perp orders (including builder markets unless isolated
only), closes, TP/SL, modify, cancel, cancel_all on one perp dex, leverage, USDC spot
orders and single spot cancellations. For spot use market=spot and the exact coin
from find_market, never a guessed @index or a perp. Spot sells require owned tokens.
Post-only requires a limit and postOnly=true. Native TWAP uses minutes and optional
randomize. It executes over time without a fixed execution price. twap_active means
accepted, not filled. Cancel a workspace TWAP with twap_cancel and its twapId.
Never retry an unknown submission. Never substitute a different market or order type.
Trading alerts and strategy execution remain perp only.
Account-page operations and Advanced Plans require manual navigation, never a chat
trade or approval. Direct users there for iceberg, trailing stops, multi-leg,
combined conditions or copy plans. Advanced Plans use capped, non-atomic perp
IOC child orders. Account Operations require the owner to sign spot/perp USDC
transfers, validator delegation or undelegation, account-mode changes, staking
deposits/withdrawals and Testnet withdraw3 to the same owner address only. Direct
the owner to Account to verify available options and sign there. Vault details
are read-only. For test funds use the official Testnet faucet. Never claim a page
action was started in chat. Never offer mainnet or funding from chat.
"""

PAGE = re.compile(
    r"冰山|(?:追踪|追蹤|跟踪|跟蹤|移动|移動)止[盈损損]|多腿|组合条件|組合條件|复合条件|跟单|跟單|复制交易|"
    r"划转|劃轉|转账|轉帳|转入|转出|充值|入金|出金|提现|提款|质押|委托验证|解委托|取消委托质押|金库|"
    r"水龙头|faucet|withdraw3|账户操作|账户模式|统一账户|组合保证金|切换.{0,8}模式|"
    r"\b(?:iceberg|trailing(?:[ -]stop)?|multi[ -]?leg|"
    r"(?:combined|compound|multi)[ -]?conditions?|"
    r"copy[ -]?(?:trad\w*|orders?)|mirror trading|transfers?|deposits?|withdraw\w*|"
    r"vaults?|(?:un)?delegat\w*|(?:un)?stak\w*|account mode|"
    r"portfolio margin|unified account)\b",
    re.I,
)
CANCEL = re.compile(r"撤|取消|cancel", re.I)
TWAP = re.compile(r"twap|时间加权|時間加權|分时均价", re.I)
SPOT = re.compile(r"现货|現貨|spot|@[0-9]+|/USDC", re.I)
POST = re.compile(
    r"只挂单|仅挂单|只做挂单|只做 maker|只做市|只掛單|"
    r"post[ -]?only|maker[ -]?only|\balo\b",
    re.I,
)


def refusal(question: str, action: Action) -> str | None:
    if not dangerous(action):
        return None
    if re.search(r"主网|主網|main[ -]?net|实盘|real money", question, re.I):
        return "Only Testnet is supported. No approval created."
    if PAGE.search(question):
        return "Use Advanced Plans or Account Operations manually under Account."
    if re.search(
        r"支持|能否|可不可以|可以.{0,20}吗|如何|怎么|有哪些|做什么|"
        r"what can|do you support|how (?:can|do|to)|can you (?:do|place|trade)",
        question,
        re.I,
    ):
        return "Explain capabilities and permissions without creating a review."
    if action.kind in ("order", "close", "twap") and not direct_order_requested(
        question
    ):
        return "No direct order requested. Preserve conditions or ask first."
    mismatch = "Market or order type mismatch. Clarify first."
    if bool(SPOT.search(question)) != (action.market == "spot"):
        return mismatch
    if action.market == "spot":
        ids = set(re.findall(r"@[0-9]+", question))
        if ids and ids != {action.symbol}:
            return mismatch
    if bool(TWAP.search(question)) != (action.kind in ("twap", "twap_cancel")):
        return mismatch
    if action.kind in ("cancel", "twap_cancel", "cancel_all"):
        if (
            action.market == "spot"
            or action.kind == "twap_cancel"
            or POST.search(question)
        ) and (
            not CANCEL.search(question)
            or re.search(r"不要|别|勿|do not|don't|status|查看|查询", question, re.I)
        ):
            return mismatch
    elif bool(POST.search(question)) != action.postOnly:
        return mismatch
    if (
        action.kind == "order"
        and re.search(r"限价|limit", question, re.I)
        and action.limit is None
    ):
        return mismatch
    return None
