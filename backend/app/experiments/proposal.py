"""Convert a typed moving-average proposal to the existing frozen Python plan."""

import re
from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool

from app.contracts import MAX_CLOSES, Plan, PriceBasis, Strict
from app.experiments.sandbox import InvalidSignal


class SimpleMean(Strict):
    sessions: int = Field(ge=2, le=MAX_CLOSES, strict=True)
    include_today: StrictBool


class StrategyProposal(Plan):
    """Only the agent sees the extra basis. Reports and workers use Plan."""

    mode: Literal["dsl", "python"] = Field(
        description="dsl for one percentage vs a fixed basis or simple moving "
        "average. Use python for other custom rules."
    )
    basis: PriceBasis | SimpleMean = Field(
        default="Previous close",
        description="For a simple moving average use {sessions, include_today} "
        "in dsl mode. Supply direction and pct, omit code and checks.",
    )

    def materialize(self) -> Plan:
        if not isinstance(self.basis, SimpleMean):
            return Plan.model_validate(self.model_dump())

        n, today = self.basis.sessions, self.basis.include_today
        size = n if today else n + 1
        if self.mode != "dsl" or size > MAX_CLOSES:
            raise InvalidSignal(
                "Use dsl for a simple mean with at most 100 closes including today.",
                "mean_inputs",
            )
        percentages = re.findall(r"(\d+(?:\.\d+)?)\s*[%％]", self.condition)
        if len(percentages) != 1 or float(percentages[0]) != self.pct:
            raise InvalidSignal("State the exact percentage once.", "mean_pct")
        rising = self.direction == "rises"
        periods = re.findall(
            r"(\d+)\s*[-个]?\s*(?:天|日|交易日|days?|sessions?)\s*"
            r"(?:的)?(?:收盘均价|均价|均线|移动平均|平均|"
            r"(?:simple )?moving average|mean|sma)",
            self.condition,
            re.I,
        )
        opposite = (
            r"低于|低过|下跌|跌幅|\b(?:below|lower|drops?)\b"
            if rising
            else (r"高于|上涨|涨幅|\b(?:above|higher|rises?)\b")
        )
        if (
            any(int(period) != n for period in periods)
            or re.search(opposite, self.condition, re.I)
            or re.search(
                r"加权|指数均|连续|\b(?:ema|weighted|consecutive)\b",
                self.condition,
                re.I,
            )
            or (
                today
                and re.search(
                    r"不包?含(?:当日|当天|今日|今天)|excluding today",
                    self.condition,
                    re.I,
                )
            )
            or (
                not today
                and re.search(
                    r"(?<!不)(?<!不包)含(?:当日|当天|今日|今天)|including today",
                    self.condition,
                    re.I,
                )
            )
        ):
            raise InvalidSignal(
                "The basis conflicts with the rule. Preserve its period, direction "
                "and inclusion. Non-simple or multi-condition rules need Python.",
                "mean_mismatch",
            )
        factor = Decimal("100") + (1 if rising else -1) * Decimal(str(self.pct))
        op = ">=" if rising else "<="
        window = f"closes[-{size}:]" if today else f"closes[-{size}:-1]"
        # Interpolate only validated numbers and fixed operators, never model text.
        code = (
            "def signal(closes):\n"
            f"    return len(closes) >= {size} and "
            f"closes[-1] * {100 * n} {op} sum({window}) * {factor}"
        )

        # Solve x = factor/100 * mean independently with all prior closes at 100.
        # The current close x appears on both sides for an inclusive average.
        boundary = (
            float(factor * (n - 1) * 100 / (100 * n - factor))
            if today
            else float(factor)
        )
        checks = [
            dict(closes=[100.0] * (size - 1) + [boundary * scale], expected=expected)
            for scale, expected in ((0.995, not rising), (1.005, rising))
        ]
        fields = self.model_dump(exclude={"basis", "mode", "checks", "code"})
        return Plan(**fields, mode="python", checks=checks, code=code)
