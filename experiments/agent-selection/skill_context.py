"""Offline probe for capability loading and history reuse with synthetic data."""

import os

os.environ["PYDANTIC_AI_NO_VERSION_CHECK"] = "1"
os.environ["PYDANTIC_AI_NO_BANNER"] = "1"

from pydantic_ai import Agent
from pydantic_ai.capabilities import Capability
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

MARKER = "OLD_REVIEW_INSTRUCTION_01"
review = Capability(
    id="equity_review", description="Review financial statements.",
    instructions=MARKER, defer_loading=True,
)


@review.tool_plain
def read_filing() -> str:
    raise AssertionError("This probe only inspects tool visibility.")


def main():
    seen = []

    def respond(messages, info):
        tools = {t.name for t in info.function_tools}
        previous = MARKER in str(messages) or MARKER in (info.instructions or "")
        seen.append(("load_capability" in tools, "read_filing" in tools, previous))
        if len(seen) == 1:
            return ModelResponse(parts=[ToolCallPart("load_capability", {"id": "equity_review"})])
        return ModelResponse(parts=[TextPart("done")])

    agent = Agent(FunctionModel(respond))
    first = agent.run_sync("Review issuer A", capabilities=[review])
    for caps in ([review], []):
        agent.run_sync("Follow up", capabilities=caps, message_history=first.all_messages())
    agent.run_sync("New task with safe summary", capabilities=[])

    expected = [
        ("catalog", (True, False, False)),
        ("loaded", (True, True, True)),
        ("reuse full history", (True, True, True)),
        ("remove capability, reuse full history", (False, False, True)),
        ("remove capability, fresh context", (False, False, False)),
    ]
    for (case, wanted), observed in zip(expected, seen, strict=True):
        print(case, observed)
        assert observed == wanted, case


if __name__ == "__main__":
    main()
