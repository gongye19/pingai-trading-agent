from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Symbol = Literal[
    "GOOGL",
    "AAPL",
    "NVDA",
    "AMZN",
    "MSFT",
    "TSLA",
    "META",
    "BTC",
    "ETH",
    "HYPE",
    "AVAX",
    "SOL",
]
MAX_CLOSES = 100
CRYPTO = frozenset({"BTC", "ETH", "HYPE", "AVAX", "SOL"})


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )


class Check(Strict):
    closes: list[float] = Field(min_length=2, max_length=MAX_CLOSES)
    expected: bool


class Plan(Strict):
    name: str = Field(min_length=1, max_length=80)
    symbol: Symbol
    mode: Literal["dsl", "python"]
    condition: str = Field(min_length=1, max_length=500)
    days: int = Field(ge=30, le=1095)
    hold: int = Field(ge=1, le=365)
    capital: float = Field(ge=1, le=10000000, multiple_of=0.01)
    amount: float = Field(ge=1, le=10000000, multiple_of=0.01)
    basis: Literal[
        "Previous close", "5 sessions ago", "20-session high", "Session open"
    ] = "Previous close"
    direction: Literal["drops", "rises"] = "drops"
    pct: float = Field(default=3, gt=0, lt=100)
    crossing: bool = False
    code: str = Field(default="", max_length=2400)
    checks: list[Check] = Field(default_factory=list, max_length=5)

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


class Action(Strict):
    kind: Literal[
        "quote",
        "account",
        "list",
        "alert",
        "task",
        "order",
        "cancel",
        "publish",
        "pause",
        "resume",
        "run",
    ]
    symbol: Symbol | None = None
    direction: Literal["above", "below"] | None = None
    basis: Literal["price", "utc_open"] = "price"
    threshold: float | None = Field(default=None, gt=0, le=1e10)
    interval: int = Field(default=300, ge=60, le=604800)
    dailyAt: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    zone: str = Field(default="Asia/Hong_Kong", max_length=60)
    query: str | None = Field(default=None, min_length=1, max_length=150)
    source: Literal["Hacker News", "Yahoo Finance", "X"] | None = None
    side: Literal["buy", "sell"] | None = None
    usd: float | None = Field(default=None, ge=1, le=10000000, multiple_of=0.01)
    capital: float | None = Field(default=None, ge=1, le=10000000, multiple_of=0.01)
    limit: float | None = Field(default=None, gt=0, le=1e9)
    oid: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,19}$")
    target: UUID | None = None
    strategy: UUID | None = None

    @model_validator(mode="after")
    def required_fields(self):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        required = {
            "alert": ["symbol", "threshold", "direction"],
            "task": ["query", "source"],
            "quote": ["symbol"],
            "order": ["symbol", "side", "usd"],
            "cancel": ["oid"],
            "publish": ["usd", "capital"],
            "pause": ["target"],
            "resume": ["target"],
            "run": ["target"],
        }
        if any(getattr(self, k) is None for k in required.get(self.kind, [])):
            raise ValueError("Ask for missing tool parameters")
        if self.basis == "utc_open" and (
            self.kind != "alert" or self.symbol not in CRYPTO or self.threshold >= 100
        ):
            raise ValueError("UTC open requires a Testnet percentage alert below 100%")
        if self.kind == "order" and self.symbol not in CRYPTO:
            raise ValueError("Only supported crypto perpetuals can trade")
        if self.kind == "task" and self.interval < 300 and not self.dailyAt:
            raise ValueError("News polling needs at least 300 seconds")
        try:
            ZoneInfo(self.zone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Use an IANA time zone") from None
        return self


class Reply(Strict):
    action: Action | None = None
    suggestion: Suggestion | None = None
    answer: str = Field(min_length=1, max_length=4500)
    plan: Plan | None = None

    @model_validator(mode="after")
    def single_action(self):
        if self.action and (self.plan or self.suggestion):
            raise ValueError("Return one action or one experiment")
        return self


class Chat(Strict):
    session_id: str | None = Field(default=None, max_length=100)
    question: str = Field(min_length=1, max_length=3000)
    history: list[tuple[str, str]] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def bounded(self):
        if sum(len(q) + len(a) for q, a in self.history) > 24000:
            raise ValueError("History too long")
        return self
