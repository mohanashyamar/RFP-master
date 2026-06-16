#!/usr/bin/env python3
"""Add documented responses= to FastAPI route decorators from in-handler HTTPException raises."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

RESPONSE_CONST = {
    400: "RESPONSE_400",
    401: "RESPONSE_401",
    403: "RESPONSE_403",
    404: "RESPONSE_404",
    409: "RESPONSE_409",
    410: "RESPONSE_410",
    413: "RESPONSE_413",
    415: "RESPONSE_415",
    422: "RESPONSE_422",
    500: "RESPONSE_500",
    501: "RESPONSE_501",
    502: "RESPONSE_502",
    503: "RESPONSE_503",
}

IMPORT_LINES = [
    "from api.openapi_responses import (",
    "    merge_responses,",
    "    RESPONSE_400,",
    "    RESPONSE_401,",
    "    RESPONSE_403,",
    "    RESPONSE_404,",
    "    RESPONSE_409,",
    "    RESPONSE_410,",
    "    RESPONSE_413,",
    "    RESPONSE_415,",
    "    RESPONSE_422,",
    "    RESPONSE_500,",
    "    RESPONSE_501,",
    "    RESPONSE_502,",
    "    RESPONSE_503,",
    ")",
]

ROUTER_METHODS = {"get", "post", "put", "delete", "patch", "head", "options"}
ROUTER_TARGETS = {"router", "app", "admin_router", "public_router"}


def _is_router_decorator(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr not in ROUTER_METHODS:
        return False
    return isinstance(func.value, ast.Name) and func.value.id in ROUTER_TARGETS


def _raise_exception_name(exc_call: ast.Call) -> str | None:
    fn = exc_call.func
    if isinstance(fn, ast.Name):
        return fn.id
    if isinstance(fn, ast.Attribute):
        return fn.attr
    return None


def _status_from_keyword(call: ast.Call) -> int | None:
    for kw in call.keywords:
        if kw.arg == "status_code" and isinstance(kw.value, ast.Constant):
            return int(kw.value.value)
    return None


def _status_from_positional(call: ast.Call) -> int | None:
    if not call.args or not isinstance(call.args[0], ast.Constant):
        return None
    return int(call.args[0].value)


def _status_from_raise(node: ast.Raise) -> int | None:
    if not isinstance(node.exc, ast.Call):
        return None
    if _raise_exception_name(node.exc) != "HTTPException":
        return None
    return _status_from_keyword(node.exc) or _status_from_positional(node.exc)


def _child_nodes_for_raise_scan(node: ast.AST) -> list[ast.AST]:
    return [
        child
        for child in ast.iter_child_nodes(node)
        if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def _collect_raise_nodes(root: ast.AST) -> list[ast.Raise]:
    nodes: list[ast.Raise] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Raise):
            nodes.append(node)
            continue
        stack.extend(_child_nodes_for_raise_scan(node))
    return nodes


def _collect_status_codes(func: ast.AST) -> set[int]:
    codes: set[int] = set()
    for stmt in func.body:
        for raise_node in _collect_raise_nodes(stmt):
            code = _status_from_raise(raise_node)
            if code is not None:
                codes.add(code)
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
    """Insert after the module-level import block (excluding indented imports)."""
    insert_at = 0
    paren_depth = 0
    for i, line in enumerate(lines):
        if line[:1].isspace() and not line.strip().startswith("#"):
            continue
        stripped = line.strip()
        if stripped.startswith(("from ", "import ")) or paren_depth > 0:
            paren_depth += line.count("(") - line.count(")")
            insert_at = i + 1
    return insert_at


def _ensure_openapi_import(source: str) -> str:
    if "from api.openapi_responses import" in source:
        return source
    lines = source.splitlines(keepends=True)
    insert_at = _find_import_insert_index(lines)
    lines[insert_at:insert_at] = [ln + "\n" for ln in IMPORT_LINES] + ["\n"]
    return "".join(lines)


def _router_decorator(node: ast.AST) -> ast.AST | None:
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None
    for deco in node.decorator_list:
        if _is_router_decorator(deco):
            return deco
    return None


def _apply_responses_to_route(lines: list[str], node: ast.AST) -> bool:
    router_deco = _router_decorator(node)
    if router_deco is None:
        return False
    codes = _collect_status_codes(node)
    if not codes:
        return False
    merge_expr = _merge_arg(codes)
    deco_line_idx = router_deco.lineno - 1
    old = lines[deco_line_idx]
    new = _patch_decorator_line(old, merge_expr)
    if new == old:
        return False
    lines[deco_line_idx] = new
    return True


def _resolve_target_path(root: Path, rel: str) -> Path:
    routes_dir = (root / "api" / "routes").resolve()
    rel_path = Path(rel)
    if rel_path.is_absolute() or rel_path.drive:
        raise SystemExit(f"absolute paths not allowed: {rel}")
    if ".." in rel_path.parts:
        raise SystemExit(f"path traversal not allowed: {rel}")
    candidate = routes_dir / rel_path.name
    if not candidate.is_file():
        raise SystemExit(f"not a route module under api/routes: {rel}")
    try:
        candidate.resolve().relative_to(routes_dir)
    except ValueError as exc:
        raise SystemExit(f"path escapes api/routes: {rel}") from exc
    return candidate


def _collect_route_targets(root: Path, argv: list[str]) -> list[Path]:
    routes_dir = root / "api" / "routes"
    if not argv[1:]:
        return sorted(routes_dir.glob("*.py"))
    targets: list[Path] = []
    for rel in argv[1:]:
        targets.append(_resolve_target_path(root, rel))
    return targets


def patch_file(path: Path) -> bool:
    source = _ensure_openapi_import(path.read_text(encoding="utf-8"))
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    changed = False
    for node in tree.body:
        if _apply_responses_to_route(lines, node):
            changed = True
    if changed:
        path.write_text("".join(lines), encoding="utf-8")
    return changed


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parents[1]
    targets = _collect_route_targets(root, argv)
    any_changed = False
    for path in targets:
        if patch_file(path):
            print(f"patched {path}")
            any_changed = True
    return 0 if any_changed or not argv[1:] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
