"""Break a module one piece at a time and say which faults no test notices.

    every_piece.py <module> <part> <parts> [--list]
"""

import ast
import sys
import time
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from breaking import WORK, copy, load_libraries, run, summary

TESTS = {
    "utils/logs.py": ["tests/test_logs.py", "tests/test_error_dialog.py"],
    "utils/config.py": ["tests/test_config.py", "tests/test_settings_dialog.py"],
    "ui/error_dialog.py": ["tests/test_error_dialog.py"],
    "ui/settings_dialog.py": ["tests/test_settings_dialog.py"],
}
NO_CONTEXT = '__import__("contextlib").nullcontext()'
OPPOSITE = {
    ast.Lt: "<=",
    ast.LtE: "<",
    ast.Gt: ">=",
    ast.GtE: ">",
    ast.Eq: "!=",
    ast.NotEq: "==",
    ast.Is: "is not",
    ast.IsNot: "is",
    ast.In: "not in",
    ast.NotIn: "in",
}


def faults(source: str) -> Iterator[tuple[int, str, str, str]]:
    """Give the line, what was there, what there is now and the whole module."""
    data = source.encode()
    starts = [0]
    for line in data.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    tree = ast.parse(source)
    types: set[ast.AST] = set()  # Annotations do nothing when the program runs
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            arguments = [*node.args.args, *node.args.posonlyargs, *node.args.kwonlyargs]
            for note in [node.returns, *(each.annotation for each in arguments)]:
                types.update(ast.walk(note) if note else [])
        elif isinstance(node, ast.AnnAssign):
            types.update(ast.walk(node.annotation))
        elif isinstance(node, ast.TypeAlias):
            types.update(ast.walk(node))
    seen = {source}

    def span(node: ast.AST) -> tuple[int, int]:
        return (
            starts[node.lineno - 1] + node.col_offset,
            starts[node.end_lineno - 1] + node.end_col_offset,
        )

    def text(node: ast.AST) -> str:
        first, last = span(node)
        return data[first:last].decode()

    def put(node: ast.AST, new: str) -> Iterator[tuple[int, str, str, str]]:
        first, last = span(node)
        broken = (data[:first] + new.encode() + data[last:]).decode()
        if broken in seen:
            return
        seen.add(broken)
        compile(broken, "broken", "exec")
        yield node.lineno, text(node), new, broken

    inside = {
        id(child)
        for function in ast.walk(tree)
        if isinstance(function, ast.FunctionDef)
        for child in ast.walk(function)
    }
    for node in ast.walk(tree):
        if node in types:
            continue
        match node:
            case ast.Expr(value=ast.Constant()):
                pass  # A docstring
            case ast.Expr(value=ast.Yield()):
                pass
            case ast.Expr() | ast.Assign() | ast.AugAssign() | ast.Raise() if (
                id(node) in inside
            ):
                yield from put(node, "pass")
            case ast.Return(value=ast.expr()):
                yield from put(node, "return None")
            case ast.If(test=test) | ast.IfExp(test=test) | ast.While(test=test):
                yield from put(test, f"(not ({text(test)}))")
            case ast.BoolOp(values=values):
                for value in values:
                    others = [text(other) for other in values if other is not value]
                    word = " and " if isinstance(node.op, ast.And) else " or "
                    yield from put(node, f"({word.join(f'({o})' for o in others)})")
            case ast.Compare(left=left, ops=[operator], comparators=[right]):
                new = f"({text(left)}) {OPPOSITE[type(operator)]} ({text(right)})"
                yield from put(node, f"({new})")
            case ast.Constant(value=bool()):
                yield from put(node, str(not node.value))
            case ast.Constant(value=int() | float()):
                yield from put(node, f"({node.value} + 1)")
            case ast.Call(func=ast.Name(id=name), args=[only], keywords=[]) if (
                name.startswith("_") or name in {"tuple", "sorted", "str"}
            ):
                yield from put(node, f"({text(only)})")
            case ast.Call(func=ast.Attribute(value=value), args=[]) if (
                isinstance(value, ast.expr)
                and node.func.attr in {"strip", "rstrip", "lower"}
            ):
                yield from put(node, f"({text(value)})")
            case ast.Slice(lower=lower, upper=upper):
                for part in (lower, upper):
                    if part is not None:
                        yield from put(part, "None")
            case ast.With(items=items):
                for item in items:
                    if item.optional_vars is None:
                        yield from put(item.context_expr, NO_CONTEXT)
            case ast.comprehension(ifs=ifs):
                for test in ifs:
                    yield from put(test, f"(not ({text(test)}))")
            case ast.keyword(arg=str(name), value=value):
                if name in {"exc_info", "exist_ok", "parents", "encoding", "extra"}:
                    yield from put(value, "None")
            case _:
                pass


def main() -> None:
    module, part, parts = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    path = Path("src/transcriptor") / module
    source = (WORK / path).read_text("utf-8")
    all_of_them = list(faults(source))
    chosen = all_of_them[part::parts]
    if "--list" in sys.argv:
        for line, before, after, _ in chosen:
            print(f"{line:4} {' '.join(before.split())[:90]!r} -> {after[:90]!r}")
        print(len(all_of_them), "faults")
        return

    root = copy("new")
    load_libraries()
    print(f"{module}, no fault: {summary(run(root, *TESTS[module]))}", flush=True)
    survivors: list[str] = []
    start = time.monotonic()
    for line, before, after, broken in chosen:
        (root / path).write_text(broken, "utf-8")
        result = run(root, *TESTS[module], "-x", seconds=60)
        fault = f"{line:4} {' '.join(before.split())[:110]!r} -> {after[:110]!r}"
        if result[0] == 0:
            survivors.append(fault)
        print("  " if result[0] else "**", fault, "|", summary(result), flush=True)
    print(f"\n{len(chosen)} faults in {time.monotonic() - start:.0f} s")
    print(f"== {len(survivors)} that no test notices in {module}, part {part}")
    print("\n".join(survivors))


if __name__ == "__main__":
    main()
