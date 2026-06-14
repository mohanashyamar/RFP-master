"""Resolve library pipeline block order from canvas topology."""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from local_rag.compatibility.types import CompatibilityIssue
from local_rag.design.schema import LibraryDesign

DEFAULT_PIPELINE_BLOCKS = ("ingest", "chunk", "retrieve", "generator", "connect")

OPTIONAL_PIPELINE_BLOCKS = frozenset(
    {"enrich", "semantic_chunk", "multi_hop", "s3_connector", "query_router", "elastic_sparse"},
)

KNOWN_PIPELINE_BLOCKS = frozenset(DEFAULT_PIPELINE_BLOCKS) | OPTIONAL_PIPELINE_BLOCKS

DEFAULT_PIPELINE_EDGES: tuple[tuple[str, str], ...] = (
    ("ingest", "chunk"),
    ("chunk", "retrieve"),
    ("retrieve", "generator"),
    ("generator", "connect"),
)


def _edges_from_design(design: LibraryDesign) -> list[tuple[str, str]]:
    raw_edges = design.canvas_edges
    if not raw_edges:
        return list(DEFAULT_PIPELINE_EDGES)
    pairs: list[tuple[str, str]] = []
    for edge in raw_edges:
        source = str(edge.source).strip()
        target = str(edge.target).strip()
        if source and target:
            pairs.append((source, target))
    return pairs or list(DEFAULT_PIPELINE_EDGES)


def _known_blocks(edges: list[tuple[str, str]]) -> set[str]:
    blocks = set(DEFAULT_PIPELINE_BLOCKS)
    for source, target in edges:
        blocks.add(source)
        blocks.add(target)
    return blocks


def _topological_order(
    nodes: set[str],
    edges: list[tuple[str, str]],
) -> tuple[list[str] | None, bool]:
    indegree: dict[str, int] = dict.fromkeys(nodes, 0)
    outgoing: dict[str, list[str]] = defaultdict(list)
    for source, target in edges:
        if source not in nodes or target not in nodes:
            continue
        outgoing[source].append(target)
        indegree[target] += 1
    queue = deque(sorted(node for node in nodes if indegree[node] == 0))
    ordered: list[str] = []
    while queue:
        node = queue.popleft()
        ordered.append(node)
        for target in sorted(outgoing.get(node, [])):
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    has_cycle = len(ordered) != len(nodes)
    if has_cycle:
        return None, True
    return ordered, False


def resolve_pipeline_execution_order(design: LibraryDesign) -> list[str]:
    """Return block ids in execution order; falls back to default linear pipeline."""
    edges = _edges_from_design(design)
    nodes = _known_blocks(edges)
    ordered, has_cycle = _topological_order(nodes, edges)
    if has_cycle or not ordered:
        return list(DEFAULT_PIPELINE_BLOCKS)
    sequence = ordered
    if "ingest" in ordered:
        start = ordered.index("ingest")
        sequence = ordered[start:] + ordered[:start]
    known = [block for block in DEFAULT_PIPELINE_BLOCKS if block in sequence]
    extras = [block for block in sequence if block not in DEFAULT_PIPELINE_BLOCKS]
    return known + extras


def _reachable_from(start: str, edges: list[tuple[str, str]], nodes: set[str]) -> set[str]:
    if start not in nodes:
        return set()
    reachable: set[str] = set()
    queue = deque([start])
    while queue:
        node = queue.popleft()
        if node in reachable:
            continue
        reachable.add(node)
        for source, target in edges:
            if source == node:
                queue.append(target)
    return reachable


def _pipeline_cycle_issue() -> CompatibilityIssue:
    return CompatibilityIssue(
        code="PIPELINE_CYCLE",
        severity="block",
        message="Pipeline canvas has a cycle. Remove loops before saving.",
        remediation="Connect blocks in a forward path from Sources to Connect.",
    )


def _unknown_block_issues(nodes: set[str]) -> list[CompatibilityIssue]:
    unknown = [node for node in nodes if node not in KNOWN_PIPELINE_BLOCKS]
    if not unknown:
        return []
    return [
        CompatibilityIssue(
            code="PIPELINE_UNKNOWN_BLOCK",
            severity="warn",
            message=f"Unknown pipeline blocks on canvas: {', '.join(sorted(unknown))}.",
            remediation="Use the standard Sources → Chunking → Search → Generator → Connect blocks.",
        ),
    ]


def _disconnected_block_issues(nodes: set[str], reachable: set[str]) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    for block in DEFAULT_PIPELINE_BLOCKS:
        if block in nodes and block not in reachable:
            issues.append(
                CompatibilityIssue(
                    code="PIPELINE_DISCONNECTED_BLOCK",
                    severity="warn",
                    message=f"Pipeline block '{block}' is not connected to Sources.",
                    remediation="Draw a connection from Sources through each active block.",
                ),
            )
    return issues


def _generator_bypass_issue(design: LibraryDesign, reachable: set[str]) -> CompatibilityIssue | None:
    generator_enabled = bool((design.blocks or {}).get("generator", {}).get("enabled"))
    if not generator_enabled or "generator" in reachable:
        return None
    return CompatibilityIssue(
        code="PIPELINE_GENERATOR_BYPASSED",
        severity="block",
        message=(
            "Answer generation is enabled but Generator is not wired on the canvas. "
            "Connect Search → Generator → Connect, or turn off Enable answer generation."
        ),
        remediation="Wire the Generator block on the pipeline canvas before enabling generation.",
    )


def _back_edge_issues(edges: list[tuple[str, str]]) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    for source, target in edges:
        if source not in DEFAULT_PIPELINE_BLOCKS or target not in DEFAULT_PIPELINE_BLOCKS:
            continue
        source_index = DEFAULT_PIPELINE_BLOCKS.index(source)
        target_index = DEFAULT_PIPELINE_BLOCKS.index(target)
        if target_index <= source_index:
            issues.append(
                CompatibilityIssue(
                    code="PIPELINE_BACK_EDGE",
                    severity="warn",
                    message=f"Non-linear edge {source} → {target} may not match runtime execution order.",
                    remediation="Use forward connections or keep the default linear pipeline.",
                ),
            )
    return issues


def validate_pipeline_topology(design: LibraryDesign) -> list[CompatibilityIssue]:
    edges = _edges_from_design(design)
    nodes = _known_blocks(edges)
    ordered, has_cycle = _topological_order(nodes, edges)
    if has_cycle:
        return [_pipeline_cycle_issue()]
    issues = _unknown_block_issues(nodes)
    if ordered:
        reachable = _reachable_from("ingest", edges, nodes)
        issues.extend(_disconnected_block_issues(nodes, reachable))
        bypass = _generator_bypass_issue(design, reachable)
        if bypass is not None:
            issues.append(bypass)
    issues.extend(_back_edge_issues(edges))
    return issues


def execution_order_payload(design: LibraryDesign) -> dict[str, Any]:
    return {
        "order": resolve_pipeline_execution_order(design),
        "active_blocks": sorted(resolve_active_pipeline_blocks(design)),
        "default_order": list(DEFAULT_PIPELINE_BLOCKS),
    }


def resolve_active_pipeline_blocks(design: LibraryDesign) -> frozenset[str]:
    """Blocks reachable from Sources following canvas edges."""
    edges = _edges_from_design(design)
    nodes = _known_blocks(edges)
    if "ingest" not in nodes:
        return frozenset(DEFAULT_PIPELINE_BLOCKS)
    return frozenset(_reachable_from("ingest", edges, nodes))
