"""Grounded extractive answer synthesis when no external LLM provider is configured."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from typing import Any

NO_MATCH_ANSWER = "Information not found in knowledge base."
NOT_IN_RETRIEVED_ANSWER = (
    "The retrieved documents do not contain information answering this question."
)

_STOPWORDS = frozenset(
    {
        "a", "about", "an", "and", "any", "are", "as", "at", "be", "been", "being",
        "by", "can", "could", "did", "do", "does", "for", "from", "had", "has",
        "have", "how", "i", "if", "in", "into", "is", "it", "its", "may", "might",
        "must", "of", "on", "or", "our", "should", "so", "tell", "that", "the",
        "their", "them", "there", "these", "they", "this", "to", "us", "was", "we",
        "were", "what", "when", "where", "which", "who", "whom", "why", "will",
        "with", "would", "you", "your",
    }
)

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_MD_HEADING_RE = re.compile(r"^#{1,6}\s+")
_MD_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_MD_INLINE_RE = re.compile(r"[*_\x60]+")
_NUMERIC_QUESTION_RE = re.compile(
    r"\b(?:how\s+(?:long|many|much|often|old)|when|what\s+(?:time|date|year|month))\b",
    re.IGNORECASE,
)
_HAS_DIGIT_RE = re.compile(r"\d")

# Sentences that describe the documents, the demo, or the sample data themselves
# (disclaimers, provenance notes, usage notes about the corpus) rather than the
# subject a visitor is asking about. They are excluded from answer selection
# unless the question is itself about the demo, the sample data, or the documents.
_BOILERPLATE_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        # "This file is synthetic sample content ...", "These documents are demo data"
        r"\b(?:this|these|the)\s+(?:file|files|document|documents|content|dataset|data|page|pages)\s+"
        r"(?:is|are|was|were|contains?|includes?)\s+(?:\w+\s+){0,2}?(?:synthetic|sample|demo|dummy|placeholder|fictional|illustrative|mock)\b",
        # "Sample documents in this demo workspace are stored only for product evaluation."
        r"\b(?:sample|demo|dummy|placeholder|example|test)\s+(?:documents?|files?|content|data|records?|dataset)\b"
        r".*\b(?:demo|demonstration|evaluation|testing|illustration|sample|stored|provided|included|workspace)\b",
        # "It is not a client document."
        r"\bnot\s+(?:a|an|any)\s+(?:real\s+|actual\s+)?(?:client|customer|production|confidential)\s+(?:document|documents|data|records?)\b",
        # "stored only for product evaluation", "for demonstration purposes only"
        r"\b(?:stored|kept|provided|included|intended|used|available)\s+(?:only\s+)?for\s+"
        r"(?:(?:product|internal|testing|demo|demonstration|evaluation|illustration)\s+){1,3}(?:purposes?\s+)?(?:only\b)?",
        r"\bfor\s+(?:demonstration|evaluation|testing|illustration|demo)\s+purposes\s+only\b",
        # "The demo does not contain customer proposals ..."
        r"\b(?:the|this)\s+(?:demo|demonstration|sample|sample\s+workspace|demo\s+workspace)\s+"
        r"(?:does\s+not|doesn't|do\s+not)\s+(?:contain|include|have)\b",
        # Notes about how the product itself should behave: "A cited answer should point back ..."
        r"\b(?:cited|generated)\s+(?:answer|answers|response|responses)\s+(?:should|must|will|shall)\b",
        r"\b(?:all\s+rights\s+reserved|terms\s+of\s+(?:use|service)|privacy\s+policy)\b",
    )
)

_CORPUS_META_QUESTION_RE = re.compile(
    r"\b(?:demo|demonstration|sample|samples|synthetic|dummy|placeholder|evaluation|documents?|"
    r"files?|dataset|workspace|stored|storage|disclaimer|purpose)\b",
    re.IGNORECASE,
)


def _is_boilerplate_sentence(sentence: str) -> bool:
    return any(pattern.search(sentence) for pattern in _BOILERPLATE_PATTERNS)


def _question_asks_about_corpus(question: str) -> bool:
    return bool(_CORPUS_META_QUESTION_RE.search(question or ""))


def _normalize_tokens(text: str) -> set[str]:
    return {
        tok.lower()
        for tok in _TOKEN_RE.findall(text or "")
        if tok.lower() not in _STOPWORDS
    }


def _clean_line(line: str) -> str:
    cleaned = _MD_HEADING_RE.sub("", line.strip())
    cleaned = _MD_BULLET_RE.sub("", cleaned)
    cleaned = _MD_INLINE_RE.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _extract_hit_fields(hit: Any) -> tuple[str, str, float]:
    if isinstance(hit, dict):
        doc = str(hit.get("document") or hit.get("text") or hit.get("content") or "")
        meta = hit.get("metadata") if isinstance(hit.get("metadata"), dict) else {}
        source = str(hit.get("source") or meta.get("source") or "document")
        try:
            score = float(hit.get("score") or 0.0)
        except (TypeError, ValueError):
            score = 0.0
        return doc, source, score
    doc = str(getattr(hit, "document", None) or getattr(hit, "text", None) or "")
    meta = getattr(hit, "metadata", None)
    source = str(
        getattr(hit, "source", None)
        or (meta.get("source") if isinstance(meta, dict) else None)
        or "document"
    )
    try:
        raw_score = getattr(hit, "rerank_score", None)
        if raw_score is None:
            raw_score = getattr(hit, "score", None)
        if raw_score is None:
            raw_score = getattr(hit, "vector_score", 0.0)
        score = float(raw_score or 0.0)
    except (TypeError, ValueError):
        score = 0.0
    return doc, source, score


def _extract_heading_and_sentences(document: str) -> tuple[set[str], list[str]]:
    raw_parts = _SENTENCE_SPLIT_RE.split(document or "")
    heading_tokens: set[str] = set()
    body_sentences: list[str] = []
    short_titles: list[str] = []

    for raw in raw_parts:
        stripped = raw.strip()
        if not stripped:
            continue
        is_heading = bool(_MD_HEADING_RE.match(stripped))
        cleaned = _clean_line(stripped)
        if not cleaned:
            continue
        if is_heading:
            heading_tokens.update(_normalize_tokens(cleaned))
            if len(cleaned.split()) <= 8 and not cleaned.endswith((".", "!", "?")):
                continue
        if len(cleaned) < 12:
            continue
        # Treat standalone short title-like lines (no terminal punctuation, <= 5 words)
        # as headings if the document has real body sentences.
        if not cleaned.endswith((".", "!", "?")) and len(cleaned.split()) <= 5 and not any(ch.isdigit() for ch in cleaned):
            heading_tokens.update(_normalize_tokens(cleaned))
            short_titles.append(f"{cleaned}.")
            continue
        if cleaned[-1] not in ".!?":
            cleaned = f"{cleaned}."
        body_sentences.append(cleaned)

    if not body_sentences and short_titles:
        body_sentences = short_titles
    return heading_tokens, body_sentences


def _token_match_strength(qt: str, tokens: set[str]) -> float:
    if not tokens:
        return 0.0
    if qt in tokens:
        return 1.0
    if len(qt) < 4:
        return 0.0
    best = 0.0
    for st in tokens:
        if len(st) < 4:
            continue
        if st.startswith(qt) or qt.startswith(st):
            best = max(best, 0.85)
        else:
            min_len = min(len(qt), len(st))
            if abs(len(qt) - len(st)) <= 4:
                prefix_len = max(4, min_len - 2)
                if qt[:prefix_len] == st[:prefix_len]:
                    best = max(best, 0.75)
    return best


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def synthesize_extractive_answer(
    question: str,
    results: Sequence[Any],
    *,
    max_sentences: int = 3,
    max_chars: int = 700,
) -> str:
    """Build a concise, cited extractive answer directly from retrieved passages.

    Prefers sentences that directly match the question's specific terms. When the
    retrieved passages do not contain information answering the question, returns
    a plain statement rather than listing unrelated sentences.
    """
    if not results:
        return NO_MATCH_ANSWER

    q_tokens = _normalize_tokens(question)

    # Extract all candidate sentences with their hit metadata and heading context.
    candidates: list[tuple[int, int, str, str, float, set[str], set[str]]] = []
    for rank, hit in enumerate(results):
        doc, source, hit_score = _extract_hit_fields(hit)
        heading_tokens, sentences = _extract_heading_and_sentences(doc)
        if not sentences and doc.strip():
            fallback = _clean_line(doc)[:240]
            if fallback:
                sentences = [fallback if fallback[-1] in ".!?" else f"{fallback}."]
        for s_idx, sentence in enumerate(sentences):
            s_tokens = _normalize_tokens(sentence)
            candidates.append((rank, s_idx, sentence, source, hit_score, s_tokens, heading_tokens))

    if not candidates:
        return NO_MATCH_ANSWER

    # Disclaimer/boilerplate sentences about the demo or sample data are never
    # selected as answer sentences unless the question asks about them. They stay
    # in the candidate pool for term statistics so relevance and decline
    # decisions are unchanged.
    skip_boilerplate = not _question_asks_about_corpus(question)

    if not q_tokens:
        _, _, top_sentence, top_source, _, _, _ = candidates[0]
        return f"{top_sentence} [{top_source}]"

    # Compute IDF-like specificity across candidate sentences so rare/topic terms
    # outweigh generic entity/brand terms that appear in every document.
    num_sentences = max(len(candidates), 1)
    sentence_freq: dict[str, int] = {}
    for qt in q_tokens:
        sentence_freq[qt] = sum(
            1 for cand in candidates if _token_match_strength(qt, cand[5]) > 0.0
        )

    idf: dict[str, float] = {
        qt: (math.log((num_sentences + 1.0) / (sentence_freq[qt] + 1.0)) + 1.0) ** 2
        for qt in q_tokens
    }
    total_q_weight = sum(idf.values())

    covered_in_body = {qt for qt in q_tokens if sentence_freq[qt] > 0}
    if not covered_in_body:
        return NOT_IN_RETRIEVED_ANSWER

    # If the question has 3+ content terms and the majority of its weighted terms
    # never appear in any retrieved sentence, the passages do not answer it.
    if len(q_tokens) >= 3:
        missing_weight = sum(idf[qt] for qt in q_tokens if qt not in covered_in_body)
        if missing_weight / total_q_weight >= 0.55:
            return NOT_IN_RETRIEVED_ANSWER

    wants_numeric = bool(_NUMERIC_QUESTION_RE.search(question or ""))
    scored: list[tuple[float, float, int, int, str, str, set[str], set[str]]] = []
    for rank, s_idx, sentence, source, hit_score, s_tokens, heading_tokens in candidates:
        if skip_boilerplate and _is_boilerplate_sentence(sentence):
            continue
        direct_matches = {
            qt: _token_match_strength(qt, s_tokens) for qt in q_tokens
        }
        matched_tokens = {qt for qt, strength in direct_matches.items() if strength > 0.0}
        if not matched_tokens:
            # Never select sentences with zero lexical overlap with the question.
            continue

        direct_weight = sum(idf[qt] * direct_matches[qt] for qt in matched_tokens)
        heading_weight = 0.5 * sum(
            idf[qt] * _token_match_strength(qt, heading_tokens)
            for qt in q_tokens
            if qt not in matched_tokens
        )
        weighted_coverage = (direct_weight + heading_weight) / total_q_weight

        rank_prior = 1.0 / (1.0 + 0.35 * rank)
        pos_prior = 1.0 / (1.0 + 0.1 * s_idx)
        score_bonus = max(min(hit_score, 1.0), 0.0) * 0.25
        numeric_bonus = 0.9 if (wants_numeric and _HAS_DIGIT_RE.search(sentence)) else 0.0
        total = (
            weighted_coverage * 4.5
            + numeric_bonus
            + rank_prior * 0.5
            + pos_prior * 0.15
            + score_bonus
        )
        scored.append(
            (total, weighted_coverage, rank, s_idx, sentence, source, s_tokens, matched_tokens)
        )

    if not scored:
        return NOT_IN_RETRIEVED_ANSWER

    scored.sort(key=lambda item: (-item[0], item[2], item[3]))

    # Greedily select sentences that answer the question or cover uncovered terms.
    selected: list[tuple[str, str]] = []
    selected_tokens: list[set[str]] = []
    covered_tokens: set[str] = set()
    total_chars = 0

    for _score, coverage, _rank, _s_idx, sentence, source, s_tokens, matched_tokens in scored:
        if any(_jaccard(s_tokens, prev) >= 0.72 for prev in selected_tokens):
            continue
        if total_chars + len(sentence) > max_chars and selected:
            continue
        new_tokens = matched_tokens - covered_tokens
        if selected and coverage < 0.35 and not new_tokens:
            continue
        selected.append((sentence, source))
        selected_tokens.append(s_tokens)
        covered_tokens.update(matched_tokens)
        total_chars += len(sentence)
        if len(selected) >= max_sentences:
            break

    if not selected:
        return NOT_IN_RETRIEVED_ANSWER

    combined_weight = sum(idf[qt] for qt in covered_tokens) / total_q_weight
    top_coverage = scored[0][1]
    if top_coverage < 0.28 and combined_weight < 0.45:
        return NOT_IN_RETRIEVED_ANSWER

    if len(selected) == 1:
        sentence, source = selected[0]
        return f"{sentence} [{source}]"

    bullets = "\n".join(f"- {sentence} [{source}]" for sentence, source in selected)
    return f"Based on the retrieved documents:\n\n{bullets}"
