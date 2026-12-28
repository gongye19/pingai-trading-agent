"""Model-written Python runs only in fresh, bounded Monty interpreters, never on host.

Signals must stay simple so replays match the DSL. Analyses may use any Python Monty
supports plus its built-in math and statistics; Monty itself has no files or network,
and no host call is ever served.
"""

import ast
import builtins
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from pydantic_monty import CollectString, Monty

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


# Monty's own pure modules; analyses use them for sqrt, stdev and the like.
MODULES = {"math", "statistics"}


def loaded(tree):
    nodes = ast.walk(tree)
    return {
        n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
    }


def names(code):
    """Names the code reads, or none when it does not parse."""
    try:
        return loaded(ast.parse(code))
    except SyntaxError:
        return set()


def unknown(tree, given):
    """Names read but never defined, passed in or built in. Monty stops on them with an
    opaque suspension error, so say which they are before running."""
    bound = set(given) | set(dir(builtins))
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            bound.add(node.id)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            bound.add(node.name)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, ast.alias):
            bound.add((node.asname or node.name).partition(".")[0])
        elif isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar):
            bound.add(node.name)
        elif isinstance(node, ast.MatchMapping):
            bound.add(node.rest)
    return sorted(loaded(tree) - bound)


def returned(tree, code):
    """A calculation ending in `result = ...` returns that value too."""
    last = tree.body[-1] if tree.body else None
    if isinstance(last, ast.Assign) and len(last.targets) == 1:
        target = last.targets[0]
    elif isinstance(last, ast.AugAssign | ast.AnnAssign) and last.value is not None:
        target = last.target
    else:
        return code
    return code + "\n" + target.id if isinstance(target, ast.Name) else code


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
    if require_series and not loaded(tree) & data.keys():
        raise Invalid("Use a series fetched for this window in the calculation")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            modules = {"" if node.level else node.module}
        else:
            continue
        if not modules <= MODULES:
            raise Invalid("No imports except math and statistics; no files or network")
    variables = ", ".join(data) or "none"
    if missing := unknown(tree, data):
        raise Invalid(
            f"Undefined: {', '.join(missing[:8])}. Variables passed: {variables}. "
            "Name fetched series in series or pass numbers in data; import only math "
            "or statistics."
        )
    printed = CollectString()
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
            value = vm.feed_run(
                returned(tree, code), inputs=data, print_callback=printed
            )
    except Exception as exc:
        detail = str(exc)
        if "suspension limit" in detail:
            # No host call is served: files, input, globals and the like stop here.
            detail = (
                "it called something the sandbox does not provide (files, input, "
                f"globals or other host functions). Variables passed: {variables}"
            )
        raise Invalid(f"Calculation failed: {detail[:240]}") from None
    text = json.dumps(value, default=str)
    if len(text) > 4000:
        raise Invalid("Result too large. Return a summary, not raw series")
    output = printed.output.strip()
    if value is None and not output:
        raise Invalid(
            "The calculation returned nothing. End with the value to return, such as "
            "a dict of the figures"
        )
    result = {"source": "Monty sandbox", "result": json.loads(text)}
    return result | ({"printed": output[-2000:]} if output else {})
