"""Query decomposition and gap-driven follow-up planning for agentic retrieval.

Supports an LLM-driven planner when an LLM provider is configured, and a
high-precision $0 deterministic structural decomposer fallback for comparative,
conjunctive, causal, section-reference, and multi-hop questions.
"""

from __future__ import annotations

import json
import re
from typing import Any, Sequence

from local_rag.index.types import SearchResult
from local_rag.retrieval.agentic.schemas import PlannedSubQuery, PlannerMode

_MAX_ALLOWED_SUB_QUERIES = 5
_MIN_PART_CHARS = 8

_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "between",
    "both", "by", "can", "compare", "comparing", "comparison", "contrast",
    "could", "did", "differ", "difference", "differences", "do", "does",
    "each", "for", "from", "had", "has", "have", "how", "i", "if", "in",
    "into", "is", "it", "its", "many", "may", "more", "most", "much", "of",
    "on", "or", "our", "out", "over", "per", "please", "same", "should",
    "show", "so", "some", "such", "tell", "than", "that", "the", "their",
    "them", "then", "there", "these", "they", "this", "those", "through",
    "to", "under", "up", "us", "versus", "vs", "was", "we", "were", "what",
    "when", "where", "which", "while", "who", "why", "will", "with", "would",
})

_COMPARE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:compare|contrast|difference(?:s)?\s+between|how\s+does|how\s+do)\s+"
        r"(?:the\s+)?(?P<topic_pre>[a-z0-9_\-\s]{2,40}?\s+(?:of|for|in)\s+)?"
        r"(?P<a>[A-Za-z0-9][A-Za-z0-9_\-\s\.]{1,48}?)\s+"
        r"(?:and|vs\.?|versus|with|to|from)\s+"
        r"(?P<b>[A-Za-z0-9][A-Za-z0-9_\-\s\.]{1,48}?)"
        r"(?:\s+(?:on|regarding|for|in\s+terms\s+of|across|about)\s+(?P<topic_post>[^?.;]{2,80}))?"
        r"(?:[?.;,]|\s+(?:and\s+(?:also|what|how|which|check|explain|list))|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?P<a>[A-Za-z0-9][A-Za-z0-9_\-\s\.]{1,40}?)\s+(?:vs\.?|versus)\s+"
        r"(?P<b>[A-Za-z0-9][A-Za-z0-9_\-\s\.]{1,40}?)"
        r"(?:\s+(?:for|on|in|regarding)\s+(?P<topic_post>[^?.;]{2,80}))?(?:[?.;]|$)",
        re.IGNORECASE,
    ),
)

_SECTION_REF_RE = re.compile(
    r"\b(?:section|sec\.|appendix|table|figure|chapter|page|p\.)\s+"
    r"(?P<ref>[A-Za-z0-9][A-Za-z0-9.\-]{0,16})\b",
    re.IGNORECASE,
)
_DOC_NAME_RE = re.compile(
    r"\b([A-Za-z0-9][A-Za-z0-9_\-.]{1,80}\.(?:pdf|md|txt|docx|xlsx|csv|html))\b",
    re.IGNORECASE,
)
_CROSS_REF_IN_TEXT_RE = re.compile(
    r"\b(?:see|refer\s+to|detailed\s+in|described\s+in|listed\s+in|per)\s+"
    r"(?P<ref>(?:section|sec\.?|appendix|table|page)\s+[A-Za-z0-9][A-Za-z0-9.\-]{0,16})",
    re.IGNORECASE,
)
_CAUSAL_SPLIT_RE = re.compile(
    r"\b(?:and\s+how\s+does|and\s+what|and\s+which|and\s+where|and\s+when|"
    r"and\s+also|as\s+well\s+as|additionally|furthermore|plus\s+what)\b",
    re.IGNORECASE,
)
_CONJUNCTIVE_SPLIT_RE = re.compile(r"\s*(?:;|\?\s+|\s+and\s+)\s*", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_\-.]*", re.IGNORECASE)
_ENTITY_RE = re.compile(r"\b(?:[A-Z][a-z0-9]+(?:\s+[A-Z][a-z0-9]+){0,2}|[A-Z]{2,6}(?:-[0-9A-Za-z]+)?)\b")


def extract_key_terms(text: str) -> list[str]:
    """Return deduplicated lowercase content tokens in appearance order."""
    seen: set[str] = set()
    terms: list[str] = []
    for tok in _TOKEN_RE.findall((text or "").lower()):
        cleaned = tok.strip("._-")
        if len(cleaned) < 2 or cleaned in _STOPWORDS:
            continue
        if cleaned not in seen:
            seen.add(cleaned)
            terms.append(cleaned)
    return terms


def _clean_entity(raw: str) -> str:
    text = re.sub(r"^(?:the|a|an)\s+", "", (raw or "").strip(" ?.,;:'\""), flags=re.IGNORECASE)
    text = re.sub(r"\s+(?:differ|differs|compare|compares)$", "", text, flags=re.IGNORECASE)
    return " ".join(text.split())


def _extract_topic_from_pre(topic_pre: str | None) -> str:
    if not topic_pre:
        return ""
    cleaned = re.sub(r"\s+(?:of|for|in)\s*$", "", topic_pre.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"^(?:the|a|an)\s+", "", cleaned, flags=re.IGNORECASE)
    return " ".join(cleaned.split())


def _plan_deterministic(question: str, *, max_sub_queries: int) -> list[PlannedSubQuery]:
    text = " ".join((question or "").split()).strip()
    if not text:
        return []

    limit = max(1, min(int(max_sub_queries), _MAX_ALLOWED_SUB_QUERIES))
    plan: list[PlannedSubQuery] = []
    seen_keys: set[str] = set()

    def _add(item: PlannedSubQuery) -> None:
        key = f"{item.tool_name}:{item.query.lower()}:{json.dumps(item.params, sort_keys=True)}"
        if key in seen_keys or len(plan) >= limit:
            return
        seen_keys.add(key)
        plan.append(item)

    # 1. Explicit document + section/page reference drill-down
    doc_match = _DOC_NAME_RE.search(text)
    sec_match = _SECTION_REF_RE.search(text)
    if sec_match is not None:
        ref_label = sec_match.group(0).strip()
        doc_name = doc_match.group(1) if doc_match else ""
        _add(
            PlannedSubQuery(
                query=f"{doc_name} {ref_label}".strip(),
                tool_name="fetch_document_section",
                params={"doc_name": doc_name, "section_heading_or_page": ref_label},
                rationale=f"Targeted section/page drill-down for '{ref_label}'.",
            )
        )

    # 2. Comparative questions ("compare X and Y", "X vs Y", "difference between X and Y")
    for pattern in _COMPARE_PATTERNS:
        m = pattern.search(text)
        if not m:
            continue
        entity_a = _clean_entity(m.group("a"))
        entity_b = _clean_entity(m.group("b"))
        topic = (
            _extract_topic_from_pre(m.groupdict().get("topic_pre"))
            or _clean_entity(m.groupdict().get("topic_post") or "")
        )
        if entity_a and entity_b and entity_a.lower() != entity_b.lower():
            _add(
                PlannedSubQuery(
                    query=f"Compare {entity_a} and {entity_b}" + (f" ({topic})" if topic else ""),
                    tool_name="compare_entities",
                    params={"entity_a": entity_a, "entity_b": entity_b, "topic": topic},
                    rationale=f"Parallel dual-entity retrieval for '{entity_a}' vs '{entity_b}'.",
                )
            )
            break

    # 3. Causal / follow-up / conjunctive multi-part decomposition
    causal_parts = [p.strip(" ?.,;") for p in _CAUSAL_SPLIT_RE.split(text) if len(p.strip(" ?.,;")) >= _MIN_PART_CHARS]
    if len(causal_parts) >= 2:
        for idx, part in enumerate(causal_parts):
            _add(
                PlannedSubQuery(
                    query=part,
                    tool_name="search_passages",
                    params={"query": part},
                    rationale=f"Multi-hop clause {idx + 1} from compound question.",
                    depends_on=[idx - 1] if idx > 0 else [],
                )
            )
    else:
        conj_parts = [p.strip(" ?.,;") for p in _CONJUNCTIVE_SPLIT_RE.split(text) if len(p.strip(" ?.,;")) >= _MIN_PART_CHARS]
        if len(conj_parts) >= 2 and not any(item.tool_name == "compare_entities" for item in plan):
            for idx, part in enumerate(conj_parts):
                _add(
                    PlannedSubQuery(
                        query=part,
                        tool_name="search_passages",
                        params={"query": part},
                        rationale=f"Decomposed sub-query {idx + 1} from conjunctive question.",
                    )
                )

    # 4. Always ensure the full question is searched if no search_passages/compare exists yet
    if not plan or (len(plan) == 1 and plan[0].tool_name == "fetch_document_section"):
        _add(
            PlannedSubQuery(
                query=text,
                tool_name="search_passages",
                params={"query": text},
                rationale="Primary semantic/lexical retrieval for full question.",
            )
        )

    return plan[:limit]


def _try_llm_plan(
    question: str,
    *,
    max_sub_queries: int,
    org_id: str | None = None,
) -> list[PlannedSubQuery] | None:
    """Attempt LLM-driven JSON query decomposition when a provider is configured."""
    try:
        from local_rag import llm
        from local_rag.generation.config import load_generation_config
        from local_rag.generation.runtime import generation_llm_env
    except Exception:
        return None

    try:
        gen_cfg = load_generation_config({}, org_id=org_id)
    except Exception:
        return None
    if not getattr(gen_cfg, "enabled", False):
        return None

    limit = max(1, min(int(max_sub_queries), _MAX_ALLOWED_SUB_QUERIES))
    prompt = (
        "Decompose the user question into at most "
        f"{limit} retrieval sub-queries as a JSON array. "
        "Each item must have keys: tool_name ('search_passages', 'compare_entities', or 'fetch_document_section'), "
        "query (string), params (object), rationale (string). Return JSON only.\n"
        f"Question: {question}"
    )
    try:
        with generation_llm_env(gen_cfg, org_id=org_id):
            raw = llm.generate(prompt, "")
    except Exception:
        return None

    if not raw or not isinstance(raw, str):
        return None
    match = re.search(r"\[.*\]", raw, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except Exception:
        return None
    if not isinstance(parsed, list) or not parsed:
        return None

    allowed_tools = {"search_passages", "fetch_document_section", "compare_entities"}
    items: list[PlannedSubQuery] = []
    for entry in parsed[:limit]:
        if not isinstance(entry, dict):
            continue
        tool = str(entry.get("tool_name") or "search_passages").strip()
        if tool not in allowed_tools:
            tool = "search_passages"
        q = str(entry.get("query") or "").strip()
        params = entry.get("params") if isinstance(entry.get("params"), dict) else {}
        if not q:
            continue
        items.append(
            PlannedSubQuery(
                query=q[:500],
                tool_name=tool,  # type: ignore[arg-type]
                params=params,
                rationale=str(entry.get("rationale") or "LLM-planned retrieval hop.")[:240],
            )
        )
    return items or None


def plan_agentic_queries(
    question: str,
    *,
    max_sub_queries: int = 5,
    use_llm: bool = True,
    org_id: str | None = None,
) -> tuple[list[PlannedSubQuery], PlannerMode]:
    """Plan bounded retrieval steps using LLM planner if configured, else deterministic."""
    limit = max(1, min(int(max_sub_queries), _MAX_ALLOWED_SUB_QUERIES))
    if use_llm:
        llm_plan = _try_llm_plan(question, max_sub_queries=limit, org_id=org_id)
        if llm_plan:
            return llm_plan[:limit], "llm_planner"
    return _plan_deterministic(question, max_sub_queries=limit), "deterministic_planner"


def extract_gap_followup_query(
    question: str,
    current_results: Sequence[SearchResult],
    *,
    previous_queries: set[str],
    unsupported_claims: Sequence[str] | None = None,
) -> tuple[str | None, str, dict[str, Any], str]:
    """Derive a targeted follow-up retrieval action from missing evidence gaps.

    Returns (query_text, tool_name, params, rationale).
    """
    corpus_text = " ".join((r.document or "") + " " + (r.section_heading or "") for r in current_results)
    corpus_lower = corpus_text.lower()

    # 1. Check if retrieved passages explicitly cross-reference another section/table/appendix
    for hit in current_results[:4]:
        ref_match = _CROSS_REF_IN_TEXT_RE.search(hit.document or "")
        if ref_match:
            ref = ref_match.group("ref").strip()
            candidate = f"{hit.source} {ref}".strip()
            if candidate.lower() not in previous_queries:
                return (
                    candidate,
                    "fetch_document_section",
                    {"doc_name": hit.source, "section_heading_or_page": ref},
                    f"Following cross-reference '{ref}' cited in {hit.source}.",
                )

    # 2. Extract missing named entities and key terms from question + unsupported claims
    combined_need = question
    if unsupported_claims:
        combined_need = f"{question} " + " ".join(unsupported_claims[:2])

    missing_entities = [
        ent for ent in _ENTITY_RE.findall(combined_need)
        if ent.lower() not in _STOPWORDS and ent.lower() not in corpus_lower
    ]
    missing_terms = [
        tok for tok in extract_key_terms(combined_need)
        if tok not in corpus_lower
    ]

    focus_tokens: list[str] = []
    seen: set[str] = set()
    for token in [*missing_entities, *missing_terms]:
        low = token.lower()
        if low not in seen:
            seen.add(low)
            focus_tokens.append(token)
        if len(focus_tokens) >= 6:
            break

    if not focus_tokens:
        # Broaden using top content terms from question if we haven't tried a keyword-only query
        q_terms = extract_key_terms(question)[:6]
        if not q_terms:
            return None, "search_passages", {}, ""
        keyword_query = " ".join(q_terms)
        if keyword_query.lower() in previous_queries:
            return None, "search_passages", {}, ""
        return (
            keyword_query,
            "search_passages",
            {"query": keyword_query},
            "Broadening search with core question keywords to improve evidence coverage.",
        )

    # Anchor with 1-2 core topic terms from question so the follow-up stays on-topic
    anchors = [t for t in extract_key_terms(question) if t.lower() not in seen][:2]
    followup = " ".join([*focus_tokens, *anchors]).strip()
    if not followup or followup.lower() in previous_queries:
        return None, "search_passages", {}, ""
    return (
        followup,
        "search_passages",
        {"query": followup},
        f"Self-correction targeting missing evidence terms: {', '.join(focus_tokens[:4])}.",
    )
