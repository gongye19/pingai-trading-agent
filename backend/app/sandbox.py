"""Each daily decision runs in a fresh, bounded Monty interpreter without host tools."""

import ast
from contextlib import contextmanager

from pydantic_monty import Monty

from .contracts import Plan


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
    if fn.name != "signal" or fn.decorator_list or ast.unparse(fn.args) != "closes":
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
def evaluator(plan: Plan):
    if plan.mode == "dsl":
        yield None
        return
    validate(plan.code)

    def evaluate(prices):
        try:
            with pool.checkout(
                limits={
                    "max_memory": 2_000_000,
                    "max_feed_duration_secs": 0.08,
                    "max_recursion_depth": 32,
                    "max_suspensions": 0,
                }
            ) as vm:
                result = vm.feed_run(
                    plan.code
                    + "\nvalue=signal(prices)"
                    + "\nvalue if value is True or value is False else None",
                    inputs={"prices": prices},
                )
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
