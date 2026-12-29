"""Model-written Python runs only in fresh, bounded Monty interpreters, never on host.

Signals must stay simple so replays match the DSL. Analyses may use any Python Monty
supports plus its built-in math and statistics, with statistics.correlation added as
sandboxed Python. Monty itself has no files or network, and no host call is ever
served.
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
    """Only the fixed reason code is safe for logs."""

    def __init__(self, message: str, reason: str = "unsupported_code"):
        super().__init__(message)
        self.reason = reason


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
        raise InvalidSignal("Python syntax error", "syntax") from exc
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
            raise InvalidSignal(
                "Signal failed: " + type(exc).__name__, "sandbox_error"
            ) from exc
        if type(result) is not bool:
            raise InvalidSignal("Return True or False", "non_boolean")
        return result

    with Monty(max_processes=1, checkout_timeout=3, request_timeout=3) as pool:
        for index, case in enumerate(plan.checks, 1):
            actual = evaluate(case.closes)
            if actual != case.expected:
                raise InvalidSignal(
                    f"Self-test {index} expected {case.expected}, got {actual}. "
                    "Recompute the fixture and the rule independently. "
                    "Preserve the requested threshold and today's inclusion.",
                    "self_test",
                )
        if evaluate([100.0]) is not False:
            raise InvalidSignal(
                "Insufficient history must return False", "short_history"
            )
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


# CPython's statistics.correlation, which Monty lacks, as sandboxed plain Python. It
# refuses unequal lengths, too few points, non-numbers and a constant series (all
# values equal, checked exactly since a float mean leaves rounding noise).
STATISTICS = ("correlation",)
EXTRA = """
import math as _pingai_math


def _pingai_correlation(x, y, /, *, method="linear"):
    if method != "linear":
        raise ValueError("correlation supports method='linear' only")
    x, y = list(x), list(y)
    if len(x) != len(y):
        raise ValueError("correlation needs two series of the same length")
    if len(x) < 2:
        raise ValueError("correlation needs at least two points")
    for v in x + y:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("correlation needs numbers")
        if not _pingai_math.isfinite(v):
            raise ValueError("correlation needs finite numbers")
    if all(v == x[0] for v in x) or all(v == y[0] for v in y):
        raise ValueError("correlation needs both series to vary; one is constant")
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    return sxy / (sxx * syy) ** 0.5
"""


class Statistics(ast.NodeTransformer):
    """Point statistics.correlation, however imported, at EXTRA."""

    def __init__(self, tree):
        self.modules = {
            alias.asname or alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
            if alias.name == "statistics"
        }
        self.used = False

    def visit_Attribute(self, node):
        self.generic_visit(node)
        value = node.value
        if (
            isinstance(value, ast.Name)
            and value.id in self.modules
            and node.attr in STATISTICS
        ):
            self.used = True
            return ast.copy_location(ast.Name("_pingai_" + node.attr, node.ctx), node)
        return node

    def visit_ImportFrom(self, node):
        if node.module != "statistics" or node.level:
            return node
        extra = [a for a in node.names if a.name in STATISTICS]
        if not extra:
            return node
        self.used = True
        rest = [a for a in node.names if a.name not in STATISTICS]
        kept = [ast.ImportFrom("statistics", rest, 0)] if rest else []
        bound = [
            ast.Assign(
                [ast.Name(a.asname or a.name, ast.Store())],
                ast.Name("_pingai_" + a.name, ast.Load()),
            )
            for a in extra
        ]
        return [ast.copy_location(n, node) for n in kept + bound]


def extended(tree):
    """The code with the EXTRA statistics wired in, or None when it uses none."""
    rewrite = Statistics(tree)
    changed = ast.fix_missing_locations(rewrite.visit(tree))
    return ast.unparse(changed) if rewrite.used else None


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
    wired = extended(tree)
    if wired is not None:
        code, tree = wired, ast.parse(wired)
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
            if wired is not None:
                vm.feed_run(EXTRA, inputs={})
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
