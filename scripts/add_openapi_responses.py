#!/usr/bin/env python3
"""Add documented responses= to FastAPI route decorators from in-handler HTTPException raises."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

RESPONSE_CONST = {
    400: "RESPONSE_400",
    403: "RESPONSE_403",
    404: "RESPONSE_404",
    409: "RESPONSE_409",
    413: "RESPONSE_413",
    415: "RESPONSE_415",
    422: "RESPONSE_422",
    500: "RESPONSE_500",
    502: "RESPONSE_502",
    503: "RESPONSE_503",
}

IMPORT_LINES = [
    "from api.openapi_responses import (",
    "    merge_responses,",
    "    RESPONSE_400,",
    "    RESPONSE_403,",
    "    RESPONSE_404,",
    "    RESPONSE_409,",
    "    RESPONSE_413,",
    "    RESPONSE_415,",
    "    RESPONSE_422,",
    "    RESPONSE_500,",
    "    RESPONSE_502,",
    "    RESPONSE_503,",
    ")",
]


def _is_router_decorator(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr in {
        "get",
        "post",
        "put",
        "delete",
        "patch",
        "head",
        "options",
    }:
        if isinstance(func.value, ast.Name) and func.value.id in {"router", "app"}:
            return True
    return False


def _status_from_raise(node: ast.Raise) -> int | None:
    if not isinstance(node.exc, ast.Call):
        return None
    fn = node.exc.func
    name: str | None = None
    if isinstance(fn, ast.Name):
        name = fn.id
    elif isinstance(fn, ast.Attribute):
        name = fn.attr
    if name != "HTTPException":
        return None
    for kw in node.exc.keywords:
        if kw.arg == "status_code" and isinstance(kw.value, ast.Constant):
            return int(kw.value.value)
    if node.exc.args and isinstance(node.exc.args[0], ast.Constant):
        return int(node.exc.args[0].value)
    return None


def _collect_status_codes(func: ast.AST) -> set[int]:
    codes: set[int] = set()

    def walk_node(node: ast.AST) -> None:
        if isinstance(node, ast.Raise):
            code = _status_from_raise(node)
            if code is not None:
                codes.add(code)
            return
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            walk_node(child)

    for stmt in func.body:
        walk_node(stmt)
    return codes


def _merge_arg(codes: set[int]) -> str:
    parts = [RESPONSE_CONST[c] for c in sorted(codes)]
    if len(parts) == 1:
        return parts[0]
    return f"merge_responses({', '.join(parts)})"


def _patch_decorator_line(line: str, merge_expr: str) -> str:
    if "responses=" in line:
        return line
    stripped = line.rstrip()
    if stripped.endswith(")"):
        return stripped[:-1] + f", responses={merge_expr})" + ("\n" if line.endswith("\n") else "")
    return line


def _find_import_insert_index(lines: list[str]) -> int:
    """Insert after the full import block (including multi-line imports)."""
    insert_at = 0
    paren_depth = 0
    in_import_block = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if i < 5 and (stripped.startswith('"""') or stripped.startswith("'''")):
            continue
        if not stripped or stripped.startswith("#"):
            if in_import_block and paren_depth == 0:
                return i
            continue
        if paren_depth > 0 or stripped.startswith(("from ", "import ")):
            in_import_block = True
            paren_depth += line.count("(") - line.count(")")
            insert_at = i + 1
            continue
        if in_import_block and paren_depth == 0:
            return i
    return insert_at


def patch_file(path: Path) -> bool:
    source = path.read_text(encoding="utf-8")
    if "from api.openapi_responses import" not in source:
        lines = source.splitlines(keepends=True)
        insert_at = _find_import_insert_index(lines)
        lines[insert_at:insert_at] = [ln + "\n" for ln in IMPORT_LINES] + ["\n"]
        source = "".join(lines)

    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    changed = False

    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        router_deco = None
        for deco in node.decorator_list:
            if _is_router_decorator(deco):
                router_deco = deco
                break
        if router_deco is None:
            continue
        codes = _collect_status_codes(node)
        if not codes:
            continue
        merge_expr = _merge_arg(codes)
        deco_line_idx = router_deco.lineno - 1
        old = lines[deco_line_idx]
        new = _patch_decorator_line(old, merge_expr)
        if new != old:
            lines[deco_line_idx] = new
            changed = True

    if changed:
        path.write_text("".join(lines), encoding="utf-8")
    return changed


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parents[1]
    targets = argv[1:] or [str(p) for p in (root / "api" / "routes").glob("*.py")]
    any_changed = False
    for rel in targets:
        path = Path(rel)
        if not path.is_file():
            path = root / rel
        if patch_file(path):
            print(f"patched {path}")
            any_changed = True
    return 0 if any_changed or not argv[1:] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
