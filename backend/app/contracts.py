from typing import Literal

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


class Reply(Strict):
    suggestion: Suggestion | None = None
    answer: str = Field(min_length=1, max_length=4500)
    plan: Plan | None = None


class Chat(Strict):
    session_id: str | None = Field(default=None, max_length=100)
    question: str = Field(min_length=1, max_length=3000)
    history: list[tuple[str, str]] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def bounded(self):
        if sum(len(q) + len(a) for q, a in self.history) > 24000:
            raise ValueError("History too long")
        return self
