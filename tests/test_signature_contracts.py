"""Static AST + runtime inspect.signature contract verifier.

Scans every Python module in api/ and src/local_rag/ for calls to imported
(and intra-module) internal functions and validates positional argument
counts and keyword argument names against the real runtime inspect.signature.

This catches signature-drift TypeError bugs (such as passing the wrong number
of arguments or a renamed keyword argument) that slip past unit tests when
internal functions are mocked without autospec=True.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCAN_ROOTS: tuple[tuple[Path, str], ...] = (
    (REPO_ROOT / "api", "api"),
    (REPO_ROOT / "src" / "local_rag", "local_rag"),
)
INTERNAL_PREFIXES = ("api", "local_rag")


@dataclass(frozen=True)
class CallMismatch:
    file: str
    line: int
    callee: str
    target: str
    reason: str

    def format(self) -> str:
        return f"{self.file}:{self.line} -> {self.callee} ({self.target}): {self.reason}"


@dataclass(frozen=True)
class ScanSummary:
    modules_scanned: int
    calls_checked: int
    mismatches: list[CallMismatch]


def _module_name_for(path: Path, root: Path, prefix: str) -> str:
    rel = path.relative_to(root).with_suffix("")
    parts = [p for p in rel.parts if p != "__init__"]
    return ".".join([prefix, *parts]) if parts else prefix


def _is_internal_module(mod_name: str | None) -> bool:
    if not mod_name:
        return False
    return mod_name in INTERNAL_PREFIXES or mod_name.startswith(("api.", "local_rag."))


def _resolve_relative_module(current_mod: str, node: ast.ImportFrom, is_pkg: bool) -> str | None:
    if node.level == 0:
        return node.module
    parts = current_mod.split(".")
    base = parts if is_pkg else parts[:-1]
    drop = node.level - 1
    if drop > len(base):
        return None
    prefix = base[: len(base) - drop]
    if node.module:
        prefix.extend(node.module.split("."))
    return ".".join(prefix)


class _ImportCollector(ast.NodeVisitor):
    """Collects top-level internal imports for a module."""

    def __init__(self, current_mod: str, is_pkg: bool) -> None:
        self.current_mod = current_mod
        self.is_pkg = is_pkg
        self.symbols: dict[str, tuple[str, str | None]] = {}
        self.local_defs: set[str] = set()
        self.type_checking_depth = 0

    def visit_If(self, node: ast.If) -> None:
        is_tc = (
            (isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING")
            or (isinstance(node.test, ast.Attribute) and node.test.attr == "TYPE_CHECKING")
        )
        if is_tc:
            self.type_checking_depth += 1
            for stmt in node.body:
                self.visit(stmt)
            self.type_checking_depth -= 1
            for stmt in node.orelse:
                self.visit(stmt)
            return
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.local_defs.add(node.name)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.local_defs.add(node.name)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.local_defs.add(node.name)

    def visit_Import(self, node: ast.Import) -> None:
        if self.type_checking_depth:
            return
        for alias in node.names:
            if _is_internal_module(alias.name):
                local = alias.asname or alias.name.split(".")[0]
                target = alias.name if alias.asname else local
                self.symbols[local] = (target, None)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if self.type_checking_depth:
            return
        mod = _resolve_relative_module(self.current_mod, node, self.is_pkg)
        if not _is_internal_module(mod) or not mod:
            return
        for alias in node.names:
            if alias.name == "*":
                continue
            local = alias.asname or alias.name
            self.symbols[local] = (mod, alias.name)


_MOD_CACHE: dict[str, Any] = {}


def _safe_import(mod_name: str) -> Any | None:
    if mod_name in _MOD_CACHE:
        return _MOD_CACHE[mod_name]
    try:
        mod = importlib.import_module(mod_name)
    except Exception:
        mod = None
    _MOD_CACHE[mod_name] = mod
    return mod


def _get_callable_signature(obj: Any) -> inspect.Signature | None:
    if inspect.isfunction(obj) or inspect.ismethod(obj):
        try:
            return inspect.signature(obj)
        except (TypeError, ValueError):
            return None
    return None


def _check_call_against_signature(node: ast.Call, sig: inspect.Signature) -> str | None:
    has_star_args = any(isinstance(a, ast.Starred) for a in node.args)
    has_star_kwargs = any(kw.arg is None for kw in node.keywords)
    pos_count = sum(1 for a in node.args if not isinstance(a, ast.Starred))
    kw_names = [kw.arg for kw in node.keywords if kw.arg is not None]

    if not has_star_args and not has_star_kwargs:
        dummy_args = [object()] * pos_count
        dummy_kwargs = {k: object() for k in kw_names}
        try:
            sig.bind(*dummy_args, **dummy_kwargs)
        except TypeError as exc:
            return str(exc)
        return None

    params = list(sig.parameters.values())
    has_var_pos = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params)

    if not has_var_kw:
        valid_kw = {
            p.name
            for p in params
            if p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
        }
        unknown = [k for k in kw_names if k not in valid_kw]
        if unknown:
            return f"unexpected keyword argument(s): {', '.join(unknown)}"

    if not has_var_pos:
        max_pos = sum(
            1
            for p in params
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        )
        if pos_count > max_pos:
            return f"takes at most {max_pos} positional argument(s) but {pos_count} given"

    return None


def _collect_bound_names_in_scope(func_node: ast.AST) -> set[str]:
    bound: set[str] = set()
    if isinstance(func_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        args = func_node.args
        for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
            bound.add(a.arg)
        if args.vararg:
            bound.add(args.vararg.arg)
        if args.kwarg:
            bound.add(args.kwarg.arg)
    for child in ast.walk(func_node):
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
            bound.add(child.id)
        elif isinstance(child, (ast.Import, ast.ImportFrom)):
            for alias in child.names:
                if alias.name != "*":
                    bound.add(alias.asname or alias.name.split(".")[0])
    return bound


def _resolve_dotted_attr(node: ast.Attribute) -> list[str] | None:
    parts: list[str] = [node.attr]
    cur = node.value
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        parts.reverse()
        return parts
    return None


def _scan_module(path: Path, root: Path, prefix: str) -> tuple[int, list[CallMismatch]]:
    rel_file = str(path.relative_to(REPO_ROOT))
    mod_name = _module_name_for(path, root, prefix)
    is_pkg = path.name == "__init__.py"
    try:
        source = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(source, filename=rel_file)
    except SyntaxError:
        return 0, []

    collector = _ImportCollector(mod_name, is_pkg)
    for stmt in tree.body:
        collector.visit(stmt)

    current_runtime_mod = _safe_import(mod_name)
    mismatches: list[CallMismatch] = []
    calls_checked = 0

    def resolve_call_target(
        call: ast.Call,
        shadowed: set[str],
        local_imports: dict[str, tuple[str, str | None]],
    ) -> tuple[str, str, Any] | None:
        fn = call.func
        if isinstance(fn, ast.Name):
            name = fn.id
            if name in local_imports:
                target_mod, target_attr = local_imports[name]
                if target_attr:
                    m = _safe_import(target_mod)
                    if m is not None and hasattr(m, target_attr):
                        return name, f"{target_mod}.{target_attr}", getattr(m, target_attr)
                return None
            if name in shadowed:
                return None
            if name in collector.symbols:
                target_mod, target_attr = collector.symbols[name]
                if target_attr:
                    m = _safe_import(target_mod)
                    if m is not None and hasattr(m, target_attr):
                        return name, f"{target_mod}.{target_attr}", getattr(m, target_attr)
            elif name in collector.local_defs and current_runtime_mod is not None:
                if hasattr(current_runtime_mod, name):
                    return name, f"{mod_name}.{name}", getattr(current_runtime_mod, name)
        elif isinstance(fn, ast.Attribute):
            parts = _resolve_dotted_attr(fn)
            if not parts:
                return None
            base = parts[0]
            lookup = local_imports.get(base) or (None if base in shadowed else collector.symbols.get(base))
            if lookup is None:
                return None
            target_mod, target_attr = lookup
            obj: Any = _safe_import(target_mod)
            if obj is None:
                return None
            fqn_parts = [target_mod]
            if target_attr:
                if not hasattr(obj, target_attr):
                    return None
                obj = getattr(obj, target_attr)
                fqn_parts.append(target_attr)
            # Only traverse through module objects so we do not confuse instance methods.
            for attr in parts[1:-1]:
                if not isinstance(obj, types.ModuleType) or not hasattr(obj, attr):
                    return None
                obj = getattr(obj, attr)
                fqn_parts.append(attr)
            final_attr = parts[-1]
            if isinstance(obj, types.ModuleType) and hasattr(obj, final_attr):
                fqn_parts.append(final_attr)
                return ".".join(parts), ".".join(fqn_parts), getattr(obj, final_attr)
        return None

    def extract_local_imports(scope_node: ast.AST) -> dict[str, tuple[str, str | None]]:
        local_imp: dict[str, tuple[str, str | None]] = {}
        for child in ast.walk(scope_node):
            if isinstance(child, ast.ImportFrom):
                m = _resolve_relative_module(mod_name, child, is_pkg)
                if _is_internal_module(m) and m:
                    for alias in child.names:
                        if alias.name != "*":
                            local_imp[alias.asname or alias.name] = (m, alias.name)
            elif isinstance(child, ast.Import):
                for alias in child.names:
                    if _is_internal_module(alias.name):
                        local = alias.asname or alias.name.split(".")[0]
                        target = alias.name if alias.asname else local
                        local_imp[local] = (target, None)
        return local_imp

    def visit_node(
        node: ast.AST,
        shadowed: set[str],
        local_imports: dict[str, tuple[str, str | None]],
    ) -> None:
        nonlocal calls_checked
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            inner_shadowed = shadowed | _collect_bound_names_in_scope(node)
            inner_imports = {**local_imports, **extract_local_imports(node)}
            for stmt in node.body:
                visit_node(stmt, inner_shadowed, inner_imports)
            return

        if isinstance(node, ast.Call):
            resolved = resolve_call_target(node, shadowed, local_imports)
            if resolved is not None:
                callee, target_fqn, obj = resolved
                sig = _get_callable_signature(obj)
                if sig is not None:
                    calls_checked += 1
                    err = _check_call_against_signature(node, sig)
                    if err is not None:
                        mismatches.append(
                            CallMismatch(
                                file=rel_file,
                                line=node.lineno,
                                callee=callee,
                                target=target_fqn,
                                reason=err,
                            )
                        )

        for child in ast.iter_child_nodes(node):
            visit_node(child, shadowed, local_imports)

    for stmt in tree.body:
        visit_node(stmt, set(), {})

    return calls_checked, mismatches


def scan_all_internal_call_signatures() -> ScanSummary:
    """Scan every internal Python file and return a summary with all mismatches."""
    mismatches: list[CallMismatch] = []
    modules_scanned = 0
    calls_checked = 0
    for root, prefix in SCAN_ROOTS:
        if not root.exists():
            continue
        for py_file in sorted(root.rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            modules_scanned += 1
            checked, file_mismatches = _scan_module(py_file, root, prefix)
            calls_checked += checked
            mismatches.extend(file_mismatches)
    return ScanSummary(
        modules_scanned=modules_scanned,
        calls_checked=calls_checked,
        mismatches=mismatches,
    )


def test_signature_verifier_catches_real_drift() -> None:
    """Self-test: prove the verifier catches positional and keyword drift."""
    def sample_target(*, client_ip: str, email: str) -> str:
        return f"{client_ip}:{email}"

    sig = inspect.signature(sample_target)
    bad_pos = ast.parse("sample_target('only_one_arg')").body[0].value
    assert isinstance(bad_pos, ast.Call)
    assert _check_call_against_signature(bad_pos, sig) is not None

    bad_kw = ast.parse("sample_target(client_ip='1.2.3.4', wrong_kw='x')").body[0].value
    assert isinstance(bad_kw, ast.Call)
    assert _check_call_against_signature(bad_kw, sig) is not None

    good_call = ast.parse("sample_target(client_ip='1.2.3.4', email='a@b.com')").body[0].value
    assert isinstance(good_call, ast.Call)
    assert _check_call_against_signature(good_call, sig) is None


def test_all_internal_call_sites_match_runtime_signatures() -> None:
    """Every direct call to an internal function must match its real signature."""
    summary = scan_all_internal_call_signatures()
    assert summary.modules_scanned >= 500, f"Too few modules scanned: {summary.modules_scanned}"
    assert summary.calls_checked >= 5000, f"Too few call sites checked: {summary.calls_checked}"
    assert not summary.mismatches, (
        f"Found {len(summary.mismatches)} internal call-site signature mismatch(es) "
        f"across {summary.modules_scanned} modules ({summary.calls_checked} call sites):\n"
        + "\n".join(f"  - {m.format()}" for m in summary.mismatches)
    )
