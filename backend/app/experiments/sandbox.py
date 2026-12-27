"""Model-written Python runs only in fresh, bounded Monty interpreters, never on host.

Signals must stay simple so replays match the DSL. Analyses may use any Python Monty
supports; Monty itself has no files, network or imports.
"""

import ast
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from pydantic_monty import Monty

from app.contracts import Plan
from app.errors import Invalid


class InvalidSignal(ValueError):
    pass


ALLOWED = {
    "len",
    "sum",
    "min",
    "max",
    "abs",
    "sorted",
    "range",
    "round",
    "all",
    "any",
    "enumerate",
    "zip",
    "int",
    "float",
    "bool",
    "list",
    "reversed",
}


def validate(code: str):
    try:
        body = ast.parse(code).body
    except SyntaxError as exc:
        raise InvalidSignal("Python syntax error") from exc
    if len(body) != 1 or not isinstance(body[0], ast.FunctionDef):
        raise InvalidSignal("Only define signal(closes)")
    fn = body[0]
    if (
        fn.name != "signal"
        or fn.decorator_list
        or fn.returns is not None
        or fn.type_params
        or ast.unparse(fn.args) != "closes"
    ):
        raise InvalidSignal("Use def signal(closes): without decorators or annotations")
    for node in ast.walk(fn):
        if isinstance(
            node,
            (
                ast.Import,
                ast.ImportFrom,
                ast.Attribute,
                ast.ClassDef,
                ast.Global,
                ast.Nonlocal,
                ast.While,
            ),
        ):
            raise InvalidSignal(
                "Use simple Python loops and lists without imports or attributes"
            )
        if isinstance(node, ast.Call) and (
            not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED
        ):
            raise InvalidSignal(
                "Unsupported function. Use basic math, sorted, sum, range and len"
            )


@contextmanager
def monty_signal(plan: Plan) -> Iterator[Callable[[list[float]], bool]]:
    """Preflight and run a single Python plan. Never execute it on the host."""
    if plan.mode != "python":
        raise InvalidSignal("Monty requires a Python plan")
    validate(plan.code)

    program = (
        plan.code
        + "\nvalue=signal(prices)"
        + "\nvalue if value is True or value is False else None"
    )

    def evaluate(prices: list[float]) -> bool:
        try:
            with pool.checkout(
                limits={
                    "max_memory": 2_000_000,
                    "max_feed_duration_secs": 0.08,
                    "max_recursion_depth": 32,
                    "max_suspensions": 0,
                }
            ) as vm:
                result = vm.feed_run(program, inputs={"prices": prices})
        except Exception as exc:
            raise InvalidSignal("Signal failed: " + type(exc).__name__) from exc
        if type(result) is not bool:
            raise InvalidSignal("Return True or False")
        return result

    with Monty(max_processes=1, checkout_timeout=3, request_timeout=3) as pool:
        for case in plan.checks:
            if evaluate(case.closes) != case.expected:
                raise InvalidSignal("Self-test failed for " + str(case.closes[:30]))
        if evaluate([100.0]) is not False:
            raise InvalidSignal("Insufficient history must return False")
        yield evaluate


def analyze(code: str, data: dict[str, list[float]], require_series: bool = False):
    """Run one calculation over numbers the agent already fetched; return its value."""
    if len(code) > 4000:
        raise Invalid("Keep the calculation under 4000 characters")
    if len(data) > 12 or any(len(v) > 3000 for v in data.values()):
        raise Invalid("Pass at most 12 series of 3000 numbers")
    if not all(k.isidentifier() for k in data):
        raise Invalid("Data names must be Python identifiers")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise Invalid(f"Python syntax error at line {exc.lineno}: {exc.msg}") from None
    if require_series and not any(
        isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in data
        for n in ast.walk(tree)
    ):
        raise Invalid("Use a series fetched for this window in the calculation")
    if any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(tree)):
        raise Invalid("No imports. Use plain Python; x ** 0.5 for square roots")
    try:
        with (
            Monty(max_processes=1, checkout_timeout=3, request_timeout=5) as pool,
            pool.checkout(
                limits={
                    "max_memory": 32_000_000,
                    "max_feed_duration_secs": 2,
                    "max_recursion_depth": 64,
                    "max_suspensions": 0,
                }
            ) as vm,
        ):
            value = vm.feed_run(code, inputs=data)
    except Exception as exc:
        raise Invalid(f"Calculation failed: {str(exc)[:240]}") from None
    text = json.dumps(value, default=str)
    if len(text) > 4000:
        raise Invalid("Result too large. Return a summary, not raw series")
    return {"source": "Monty sandbox", "result": json.loads(text)}
