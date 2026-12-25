"""Calibrated claim-level faithfulness and hallucination scoring engine.

Decomposes a generated answer into atomic claims and verifies each claim against
retrieved context passages using either:
- an optional local NLI CrossEncoder (nli_cross_encoder), or
- a high-precision calibrated $0 default verifier (calibrated_claim_verifier)
  with strict numeric, named-entity, negation/polarity, and n-gram span checks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal, Sequence

from local_rag.eval.nli_backend import is_nli_backend_available, score_claim_passage_nli

Verdict = Literal["supported", "partially_supported", "unsupported"]
HallucinationRisk = Literal["low", "medium", "high"]

_ABSTENTION_PATTERNS = (
    "information not found in knowledge base",
    "not found in the knowledge base",
    "cannot answer from the provided",
    "not mentioned in the provided",
    "no relevant information found",
    "insufficient information",
    "retrieved documents do not contain",
    "do not contain information answering",
)

_BOILERPLATE_PREFIXES = (
    "based on the provided",
    "according to the provided",
    "from the retrieved",
    "here is a summary",
    "here are the",
    "in summary",
    "to summarize",
    "note:",
    "sources:",
    "references:",
)

_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "can",
    "could", "did", "do", "does", "for", "from", "had", "has", "have", "he",
    "her", "hers", "him", "his", "how", "i", "if", "in", "into", "is", "it",
    "its", "may", "might", "more", "most", "must", "of", "on", "or", "our",
    "ours", "out", "over", "per", "shall", "she", "should", "so", "some",
    "such", "than", "that", "the", "their", "theirs", "them", "then", "there",
    "these", "they", "this", "those", "through", "to", "too", "under", "up",
    "us", "very", "was", "we", "were", "what", "when", "where", "which",
    "while", "who", "whom", "why", "will", "with", "would", "you", "your",
})

_NEGATION_TOKENS = frozenset({
    "no", "not", "never", "none", "nobody", "nothing", "neither", "nor",
    "cannot", "cant", "can't", "wont", "won't", "dont", "don't", "doesnt",
    "doesn't", "didnt", "didn't", "isnt", "isn't", "arent", "aren't",
    "wasnt", "wasn't", "werent", "weren't", "hasnt", "hasn't", "havent",
    "haven't", "without", "lacks", "lacking", "prohibited", "forbidden",
    "disallowed", "disabled", "unavailable", "unsupported", "excluded",
    "excludes", "unable", "zero", "false",
})

_ANTONYM_PAIRS: tuple[tuple[str, str], ...] = (
    ("allow", "prohibit"), ("allows", "prohibits"), ("allowed", "prohibited"),
    ("enable", "disable"), ("enabled", "disabled"), ("enables", "disables"),
    ("support", "unsupport"), ("supported", "unsupported"),
    ("encrypt", "unencrypt"), ("encrypted", "unencrypted"),
    ("required", "optional"), ("mandatory", "optional"),
    ("always", "never"), ("public", "private"),
    ("increase", "decrease"), ("increased", "decreased"), ("increases", "decreases"),
    ("higher", "lower"), ("above", "below"), ("before", "after"),
    ("include", "exclude"), ("includes", "excludes"), ("included", "excluded"),
    ("pass", "fail"), ("passed", "failed"), ("valid", "invalid"),
    ("active", "inactive"), ("true", "false"), ("yes", "no"),
    ("grant", "deny"), ("granted", "denied"), ("open", "closed"),
)

_ANTONYM_MAP: dict[str, set[str]] = {}
for _a, _b in _ANTONYM_PAIRS:
    _ANTONYM_MAP.setdefault(_a, set()).add(_b)
    _ANTONYM_MAP.setdefault(_b, set()).add(_a)

_ABBREV_RE = re.compile(r"\b(?:Dr|Mr|Mrs|Ms|Prof|Inc|Ltd|Corp|vs|etc|e\.g|i\.e|U\.S|U\.K)\.$", re.IGNORECASE)
_NUMBER_RE = re.compile(
    r"(?:[$€£¥]\s*)?\b\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:%|percent|k|m|b|bn|million|billion|thousand|ms|s|sec|seconds|min|minutes|hr|hrs|hours|days|weeks|months|years|gb|mb|tb|kb))?\b",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9'_-]*")
_ENTITY_RE = re.compile(r"\b(?:[A-Z]{2,}[0-9]*|[A-Z][a-z]+(?:\s+[A-Z][a-z0-9]+)*|[A-Z][a-z]*\d+[A-Za-z0-9-]*)\b")
_COMMON_SENTENCE_STARTERS = frozenset({
    "The", "This", "That", "These", "Those", "There", "Here", "When", "Where",
    "While", "Although", "However", "Additionally", "Furthermore", "Moreover",
    "Therefore", "Thus", "Because", "Since", "After", "Before", "During",
    "Under", "Over", "Within", "Without", "All", "Some", "Many", "Most",
    "Each", "Every", "Both", "Either", "Neither", "No", "Not", "Yes", "Only",
    "Also", "Still", "Even", "Just", "In", "On", "At", "By", "For", "From",
    "With", "To", "Of", "As", "If", "It", "Its", "We", "Our", "You", "Your",
    "They", "Their", "Users", "Customers", "Clients", "Teams", "Systems",
    "Documents", "Data", "Files", "Services", "Support", "Access", "Security",
})


@dataclass(frozen=True, slots=True)
class PassageRecord:
    chunk_id: str | None
    source: str | None
    text: str


@dataclass(frozen=True, slots=True)
class ClaimVerdict:
    text: str
    verdict: Verdict
    support_score: float
    evidence_chunk_id: str | None = None
    evidence_source: str | None = None
    evidence_quote: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "verdict": self.verdict,
            "support_score": round(self.support_score, 4),
            "evidence_chunk_id": self.evidence_chunk_id,
            "evidence_source": self.evidence_source,
            "evidence_quote": self.evidence_quote,
        }


@dataclass(frozen=True, slots=True)
class FaithfulnessReport:
    score: float
    hallucination_risk: HallucinationRisk
    abstention_recommended: bool
    backend: str
    claims: list[ClaimVerdict] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": round(self.score, 4),
            "hallucination_risk": self.hallucination_risk,
            "abstention_recommended": self.abstention_recommended,
            "backend": self.backend,
            "claims": [c.to_dict() for c in self.claims],
        }


def _normalize_passage(item: Any, idx: int) -> PassageRecord | None:
    if isinstance(item, dict):
        text = str(item.get("document") or item.get("text") or item.get("snippet") or "").strip()
        source = str(item.get("source") or "").strip() or None
        chunk_id = str(item.get("id") or item.get("chunk_id") or f"chunk-{idx + 1}")
    else:
        text = str(getattr(item, "document", "") or getattr(item, "text", "") or "").strip()
        source = str(getattr(item, "source", "") or "").strip() or None
        chunk_id = str(getattr(item, "id", None) or getattr(item, "chunk_id", None) or f"chunk-{idx + 1}")
    if not text:
        return None
    return PassageRecord(chunk_id=chunk_id, source=source, text=text)


def _split_sentences(text: str) -> list[str]:
    """Split text into sentences while preserving decimals and abbreviations."""
    cleaned = re.sub(r"\s+", " ", text.strip())
    if not cleaned:
        return []
    sentences: list[str] = []
    start = 0
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if ch in ".!?":
            next_ch = cleaned[i + 1] if i + 1 < n else ""
            prev_ch = cleaned[i - 1] if i > 0 else ""
            if ch == "." and prev_ch.isdigit() and next_ch.isdigit():
                i += 1
                continue
            segment = cleaned[start : i + 1].strip()
            if ch == "." and _ABBREV_RE.search(segment):
                i += 1
                continue
            if not next_ch or next_ch.isspace() or next_ch in {chr(34), chr(39), ")", "]", "}"}:
                if segment:
                    sentences.append(segment)
                start = i + 1
        i += 1
    tail = cleaned[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


def decompose_claims(answer: str) -> list[str]:
    """Decompose an answer into atomic verifiable claims, skipping headings/boilerplate."""
    if not answer or not answer.strip():
        return []
    claims: list[str] = []
    for raw_line in answer.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#") or set(line) <= {"-", "=", "*", "_"}:
            continue
        line = re.sub(r"^(?:[-*•>]+|\d+[.)])\s+", "", line).strip()
        line = re.sub(r"\[(?:\d+|Source:[^\]]+|[^\]]+\.(?:pdf|md|txt|docx?|xlsx?|csv|html?|pptx?)(?:[^\]]*)?)\]", "", line, flags=re.IGNORECASE).strip()
        if not line or line.endswith(":"):
            continue
        for sent in _split_sentences(line):
            norm = sent.strip()
            low = norm.lower()
            if len(norm) < 8:
                continue
            if any(low.startswith(prefix) and len(norm.split()) <= 10 for prefix in _BOILERPLATE_PREFIXES):
                continue
            if any(pat in low for pat in _ABSTENTION_PATTERNS):
                continue
            content = _content_tokens(norm)
            if len(content) < 2:
                continue
            claims.append(norm)
    return claims


def _tokenize(text: str) -> list[str]:
    return [m.group(0).lower() for m in _WORD_RE.finditer(text)]


def _stem(token: str) -> str:
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    if len(token) > 4 and token.endswith("es"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _content_tokens(text: str) -> list[str]:
    return [
        t for t in _tokenize(text)
        if t not in _STOPWORDS and len(t) > 1
    ]


def _extract_numbers(text: str) -> set[str]:
    found: set[str] = set()
    for match in _NUMBER_RE.finditer(text):
        raw = match.group(0).strip().lower()
        canonical = re.sub(r"[,\s]+", "", raw)
        canonical = canonical.replace("percent", "%")
        num_core = re.search(r"\d+(?:\.\d+)?", canonical)
        if num_core:
            val_str = num_core.group(0)
            if "." in val_str:
                val_str = val_str.rstrip("0").rstrip(".")
            suffix = canonical[num_core.end():]
            prefix = canonical[:num_core.start()]
            found.add(f"{prefix}{val_str}{suffix}")
    return found


def _extract_entities(text: str) -> set[str]:
    entities: set[str] = set()
    for match in _ENTITY_RE.finditer(text):
        ent = match.group(0).strip()
        if not ent or len(ent) < 2:
            continue
        if match.start() == 0 and ent in _COMMON_SENTENCE_STARTERS:
            continue
        if ent in _COMMON_SENTENCE_STARTERS and len(ent.split()) == 1:
            continue
        entities.add(ent.lower())
    return entities


def _has_negation(tokens: Sequence[str]) -> bool:
    return any(t in _NEGATION_TOKENS for t in tokens)


def _has_antonym_conflict(claim_tokens: set[str], evidence_tokens: set[str]) -> bool:
    for tok in claim_tokens:
        opposites = _ANTONYM_MAP.get(tok)
        if opposites and (opposites & evidence_tokens) and tok not in evidence_tokens:
            return True
    return False


def _bigrams(tokens: Sequence[str]) -> set[tuple[str, str]]:
    if len(tokens) < 2:
        return set()
    return {(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)}


def _best_evidence_window(claim: str, passage_text: str) -> tuple[str, float]:
    """Select the most relevant 1-2 sentence span in a passage for a claim."""
    sents = _split_sentences(passage_text)
    if not sents:
        return passage_text[:240], 0.0
    claim_stems = {_stem(t) for t in _content_tokens(claim)}
    if not claim_stems:
        return sents[0][:240], 0.0

    best_span = sents[0]
    best_overlap = -1.0
    windows = list(sents)
    for i in range(len(sents) - 1):
        windows.append(f"{sents[i]} {sents[i + 1]}")
    for span in windows:
        span_stems = {_stem(t) for t in _content_tokens(span)}
        overlap = len(claim_stems & span_stems) / len(claim_stems)
        if overlap > best_overlap:
            best_overlap = overlap
            best_span = span
    quote = best_span.strip()
    if len(quote) > 240:
        quote = quote[:237].rstrip() + "..."
    return quote, max(0.0, best_overlap)


def _calibrated_claim_score(claim: str, passage_text: str) -> tuple[float, bool, str]:
    """Score claim against passage. Returns (support_score, contradicted, evidence_quote)."""
    quote, _ = _best_evidence_window(claim, passage_text)
    evidence_target = quote if len(quote) >= 20 else passage_text

    claim_all = _tokenize(claim)
    ev_all = _tokenize(evidence_target)
    passage_all = _tokenize(passage_text)

    claim_content = _content_tokens(claim)
    if not claim_content:
        return 0.0, False, quote

    claim_stems = [_stem(t) for t in claim_content]
    passage_stems = {_stem(t) for t in _content_tokens(passage_text)}
    ev_stems = {_stem(t) for t in _content_tokens(evidence_target)}

    total_weight = sum(1.0 + min(len(t), 10) * 0.08 for t in claim_stems)
    matched_weight = sum(
        1.0 + min(len(t), 10) * 0.08
        for t in claim_stems
        if t in passage_stems
    )
    token_recall = matched_weight / total_weight if total_weight > 0 else 0.0

    claim_bi = _bigrams(claim_stems)
    passage_bi = _bigrams([_stem(t) for t in _content_tokens(passage_text)])
    bigram_recall = (len(claim_bi & passage_bi) / len(claim_bi)) if claim_bi else token_recall

    score = 0.72 * token_recall + 0.28 * bigram_recall
    contradicted = False

    claim_nums = _extract_numbers(claim)
    passage_nums = _extract_numbers(passage_text)
    if claim_nums:
        passage_cores = {
            m.group(0)
            for n in passage_nums
            if (m := re.search(r"\d+(?:\.\d+)?", n)) is not None
        }
        matched_nums = 0
        for cn in claim_nums:
            c_core_m = re.search(r"\d+(?:\.\d+)?", cn)
            c_core = c_core_m.group(0) if c_core_m else cn
            if cn in passage_nums or c_core in passage_cores:
                matched_nums += 1
        num_ratio = matched_nums / len(claim_nums)
        if num_ratio < 1.0:
            contradicted = True
            score = min(score * 0.35, 0.22 + 0.12 * num_ratio)
        else:
            score = min(1.0, score + 0.08)

    claim_entities = _extract_entities(claim)
    if claim_entities:
        passage_low = passage_text.lower()
        matched_ents = sum(1 for ent in claim_entities if ent in passage_low)
        ent_ratio = matched_ents / len(claim_entities)
        if ent_ratio < 1.0:
            missing_ratio = 1.0 - ent_ratio
            if missing_ratio >= 0.5:
                contradicted = True
            score = min(score * (0.45 + 0.45 * ent_ratio), 0.36 if missing_ratio >= 0.5 else 0.58)
        else:
            score = min(1.0, score + 0.06)

    core_claim = {t for t in claim_stems if t not in _NEGATION_TOKENS}
    core_ev = {t for t in ev_stems if t not in _NEGATION_TOKENS}
    core_overlap = (len(core_claim & core_ev) / len(core_claim)) if core_claim else 0.0

    claim_neg = _has_negation(claim_all)
    ev_neg = _has_negation(ev_all)
    if core_overlap >= 0.45 and claim_neg != ev_neg:
        contradicted = True
        score = min(score * 0.2, 0.14)
    elif core_overlap >= 0.35 and _has_antonym_conflict(set(claim_all), set(ev_all)):
        contradicted = True
        score = min(score * 0.25, 0.18)

    if not contradicted and core_overlap >= 0.55 and claim_neg and not _has_negation(passage_all):
        contradicted = True
        score = min(score * 0.2, 0.14)

    return max(0.0, min(1.0, score)), contradicted, quote


def _verdict_for_score(score: float, contradicted: bool) -> Verdict:
    if contradicted or score < 0.42:
        return "unsupported"
    if score >= 0.72:
        return "supported"
    return "partially_supported"


def evaluate_faithfulness(
    answer: str | None,
    passages: Sequence[Any],
    *,
    backend: str | None = None,
) -> FaithfulnessReport:
    """Evaluate claim-level faithfulness of answer against retrieved passages."""
    use_nli = is_nli_backend_available(backend)
    backend_name = "nli_cross_encoder" if use_nli else "calibrated_claim_verifier"

    safe_answer = (answer or "").strip()
    if not safe_answer:
        return FaithfulnessReport(
            score=0.0,
            hallucination_risk="high",
            abstention_recommended=True,
            backend=backend_name,
            claims=[],
        )

    low_answer = safe_answer.lower()
    if any(pat in low_answer for pat in _ABSTENTION_PATTERNS):
        return FaithfulnessReport(
            score=1.0,
            hallucination_risk="low",
            abstention_recommended=False,
            backend=backend_name,
            claims=[],
        )

    records = [
        rec
        for idx, item in enumerate(passages)
        if (rec := _normalize_passage(item, idx)) is not None
    ]
    claims_text = decompose_claims(safe_answer)
    if not claims_text:
        claims_text = [safe_answer]

    if not records:
        unsupported_claims = [
            ClaimVerdict(text=c, verdict="unsupported", support_score=0.0)
            for c in claims_text
        ]
        return FaithfulnessReport(
            score=0.0,
            hallucination_risk="high",
            abstention_recommended=True,
            backend=backend_name,
            claims=unsupported_claims,
        )

    verdicts: list[ClaimVerdict] = []
    any_contradicted = False

    for claim in claims_text:
        best_score = -1.0
        best_contradicted = False
        best_rec: PassageRecord | None = None
        best_quote: str | None = None

        for rec in records:
            cal_score, cal_contra, quote = _calibrated_claim_score(claim, rec.text)
            if use_nli:
                nli = score_claim_passage_nli(claim, rec.text, explicit_backend=backend)
                if nli is not None:
                    nli_contra = nli.contradiction >= 0.55
                    combined = 0.65 * nli.entailment + 0.35 * cal_score
                    if cal_contra or nli_contra:
                        combined = min(combined, 0.2)
                    cand_score = combined
                    cand_contra = cal_contra or nli_contra
                else:
                    cand_score, cand_contra = cal_score, cal_contra
            else:
                cand_score, cand_contra = cal_score, cal_contra

            if cand_score > best_score:
                best_score = cand_score
                best_contradicted = cand_contra
                best_rec = rec
                best_quote = quote

        final_score = max(0.0, best_score)
        if best_contradicted:
            any_contradicted = True
        verdict = _verdict_for_score(final_score, best_contradicted)
        verdicts.append(
            ClaimVerdict(
                text=claim,
                verdict=verdict,
                support_score=final_score,
                evidence_chunk_id=best_rec.chunk_id if best_rec else None,
                evidence_source=best_rec.source if best_rec else None,
                evidence_quote=best_quote,
            )
        )

    mean_score = sum(v.support_score for v in verdicts) / len(verdicts)
    unsupported_count = sum(1 for v in verdicts if v.verdict == "unsupported")
    if unsupported_count > 0:
        unsupported_frac = unsupported_count / len(verdicts)
        mean_score = max(0.0, mean_score * (1.0 - 0.25 * unsupported_frac))

    if mean_score >= 0.75 and not any_contradicted and unsupported_count == 0:
        risk: HallucinationRisk = "low"
    elif mean_score >= 0.45 and unsupported_count / len(verdicts) < 0.5:
        risk = "medium"
    else:
        risk = "high"

    abstention_recommended = risk == "high"
    return FaithfulnessReport(
        score=mean_score,
        hallucination_risk=risk,
        abstention_recommended=abstention_recommended,
        backend=backend_name,
        claims=verdicts,
    )
