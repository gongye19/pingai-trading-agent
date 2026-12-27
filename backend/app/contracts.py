from typing import Annotated, Literal, NamedTuple
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

# Any ticker: a Yahoo symbol (NVDA, XBI, ^NDX, BTC-USD) or an exact Hyperliquid coin
# (ETH, xyz:NVDA). Tradability and data availability are checked when used.
Symbol = Annotated[
    str,
    StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9.^=:/_-]{1,24}$"),
]
MAX_CLOSES = 100
# Short crypto names that Yahoo lists with a -USD suffix.
CRYPTO = frozenset({"BTC", "ETH", "HYPE", "AVAX", "SOL"})


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )


class Check(Strict):
    closes: list[float] = Field(min_length=2, max_length=MAX_CLOSES)
    expected: bool


class Plan(Strict):
    name: str = Field(min_length=1, max_length=80, description="Short title")
    symbol: Symbol = Field(
        description="Yahoo ticker such as GOOGL, XBI or ^NDX, or a Hyperliquid coin "
        "such as ETH or xyz:NVDA when source is hyperliquid"
    )
    source: Literal["yahoo", "hyperliquid"] = Field(
        default="yahoo", description="Daily bars from Yahoo Finance or Hyperliquid"
    )
    missing: Literal["fail", "skip"] = Field(
        default="fail",
        description="skip drops empty or inconsistent rows the data tools reported; "
        "say so in the answer",
    )
    mode: Literal["dsl", "python"] = Field(
        description="dsl only for one percentage change against one basis. Moving "
        "averages, streaks and multi-condition rules need python"
    )
    condition: str = Field(
        min_length=1,
        max_length=500,
        description="Entry rule in the user's language. For dsl state the exact %",
    )
    days: int = Field(ge=30, le=1095, description="Calendar days of history")
    hold: int = Field(
        ge=1, le=365, description="Trading sessions held, then sold at the open"
    )
    capital: float = Field(
        ge=1, le=10000000, multiple_of=0.01, description="Initial cash in USD"
    )
    amount: float = Field(
        ge=1, le=10000000, multiple_of=0.01, description="USD per buy"
    )
    basis: Literal[
        "Previous close", "5 sessions ago", "20-session high", "Session open"
    ] = "Previous close"
    direction: Literal["drops", "rises"] = "drops"
    pct: float = Field(default=3, gt=0, lt=100)
    crossing: bool = Field(default=False, description="Only the first day it triggers")
    code: str = Field(
        default="",
        max_length=2400,
        description="python only: def signal(closes) returning bool. closes holds up "
        "to 100 daily closes oldest first, including today. Return False on short "
        "history. No imports, attributes, annotations or mutating methods. Use "
        "comprehensions, sorted, len, sum, min, max, abs and range",
    )
    checks: list[Check] = Field(
        default_factory=list,
        max_length=5,
        description="python only: one check expected True and one expected False",
    )

    @model_validator(mode="after")
    def validate_logic(self):
        if self.amount > self.capital:
            raise ValueError("Per buy exceeds initial capital")
        if (
            self.mode == "dsl"
            and not {"pct", "direction", "basis"} <= self.model_fields_set
        ):
            raise ValueError("Specify pct, direction and basis explicitly for DSL")
        if self.mode == "dsl" and (self.code or self.checks):
            raise ValueError("DSL must not include code or checks")
        if self.mode == "python" and (
            not self.code or {c.expected for c in self.checks} != {False, True}
        ):
            raise ValueError("Python needs code and both positive and negative tests")
        return self


class Suggestion(Strict):
    kind: Literal["preference", "thesis", "lesson"]
    body: str = Field(min_length=1, max_length=600)


class Need(NamedTuple):
    required: tuple[str, ...]
    use: str


# One table drives validation and the schema the model reads. Reads are model tools.
ACTIONS = {
    "alert": Need(
        ("symbol", "direction", "threshold"),
        "Price alert. For a percent move from the UTC daily open set basis utc_open "
        "and threshold to the positive percent. Never treat a percent as a dollar "
        "level. To act when it fires, also set side and usd (reduce for exits): a "
        "Testnet order card is then prepared for the user to confirm; the coin must "
        "be a Hyperliquid perp.",
    ),
    "task": Need(
        ("query", "source"),
        "Recurring news search with a concise keyword. Keep the requested source. "
        "Daily with dailyAt and zone, otherwise every interval seconds.",
    ),
    "order": Need(
        ("symbol", "side", "usd"),
        "Only an explicit immediate Testnet perp order on an exact coin from "
        "find_market (main or builder dex, such as xyz:NVDA). Never guess the amount, "
        "side, coin or limit. Omit limit for IOC with a price guard. sell reduces a "
        "long unless reduce is false, which opens a short; buy with reduce true "
        "closes a short.",
    ),
    "cancel": Need(
        ("oid",),
        "Cancel one explicit Testnet order id. Give symbol for builder-dex orders.",
    ),
    "publish": Need(
        ("capital", "usd"),
        "Forward-track the latest completed experiment in this conversation. "
        "Ask for both amounts if absent.",
    ),
    "pause": Need(("target",), "Pause one item listed in context.jobs."),
    "resume": Need(("target",), "Resume one item listed in context.jobs."),
    "run": Need(("target",), "Run one active item listed in context.jobs now."),
}
TRADES = frozenset({"order", "cancel"})


class Action(Strict):
    kind: Literal[tuple(ACTIONS)] = Field(
        description=" ".join(
            f"{k}: needs {', '.join(n.required) or 'nothing'}. {n.use}"
            for k, n in ACTIONS.items()
        )
    )
    symbol: Symbol | None = Field(
        default=None,
        description="Exact Hyperliquid coin from find_market for orders and live "
        "alerts (ETH, xyz:NVDA); otherwise a Yahoo ticker",
    )
    direction: Literal["above", "below"] | None = None
    basis: Literal["price", "utc_open"] = "price"
    threshold: float | None = Field(
        default=None, gt=0, le=1e10, description="USD price, or percent for utc_open"
    )
    interval: int = Field(default=300, ge=60, le=604800, description="Seconds")
    dailyAt: str | None = Field(
        default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$", description="HH:MM"
    )
    zone: str = Field(default="Asia/Hong_Kong", max_length=60, description="IANA zone")
    query: str | None = Field(default=None, min_length=1, max_length=150)
    source: Literal["Hacker News", "Yahoo Finance", "X"] | None = Field(
        default=None, description="X requires the user's authorization"
    )
    side: Literal["buy", "sell"] | None = None
    usd: float | None = Field(
        default=None,
        ge=1,
        le=10000000,
        multiple_of=0.01,
        description="Order notional or per-buy amount",
    )
    capital: float | None = Field(
        default=None, ge=1, le=10000000, multiple_of=0.01, description="Initial cash"
    )
    limit: float | None = Field(default=None, gt=0, le=1e9)
    reduce: bool | None = Field(
        default=None, description="Orders only: true closes or reduces a position"
    )
    oid: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,19}$")
    target: UUID | None = Field(default=None, description="Exact id from context.jobs")
    strategy: UUID | None = Field(
        default=None, description="Set by the host for strategy orders. Omit."
    )

    @model_validator(mode="after")
    def required_fields(self):
        if any(getattr(self, k) is None for k in ACTIONS[self.kind].required):
            raise ValueError("Ask for missing tool parameters")
        if self.kind == "alert" and (self.side is None) != (self.usd is None):
            raise ValueError("An alert order needs both side and usd")
        if self.basis == "utc_open" and (self.kind != "alert" or self.threshold >= 100):
            raise ValueError("UTC open requires a percentage alert below 100%")
        if self.kind == "task" and self.interval < 300 and not self.dailyAt:
            raise ValueError("News polling needs at least 300 seconds")
        try:
            ZoneInfo(self.zone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Use an IANA time zone") from None
        return self


class Chat(Strict):
    # The server rebuilds history from this account's synced session.
    session_id: str | None = Field(default=None, max_length=100)
    question: str = Field(min_length=1, max_length=3000)
