"""
api/routes/rfp.py
-----------------
POST /api/rfp/fill (JSON) - search chunks for a list of pre-extracted questions
POST /api/rfp/upload      - upload an RFP file and return parsed text

Both endpoints return retrieval or parsing results.
Answer synthesis is left to the caller's LLM of choice.
"""

from local_rag.logger import log, log_context
import asyncio
import time
import tempfile
from pathlib import Path
from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_413,
    RESPONSE_415,
    RESPONSE_422,
    RESPONSE_500,
    RESPONSE_502,
    RESPONSE_503,
)


from typing import Annotated

from fastapi import APIRouter, HTTPException, UploadFile, File
from markitdown import MarkItDown

from local_rag import vectorstore
from local_rag.formatters import compile_xml_context
from local_rag.retrieval import execute_retrieval_strict
from local_rag.retrieval.errors import EmptyKBError, KBNotReadyError
from api.models import (
    RFPFillRequest, RFPFillResponse, QuestionAnswer, ChunkResult,
)

router = APIRouter(prefix="/api/rfp", tags=["rfp"])
_md = MarkItDown()

def _confidence_threshold() -> float:
    from local_rag.core.config_builder import get_active_rag_config
    try:
        return float(get_active_rag_config().retrieval.confidence_threshold)
    except Exception:
        return 0.45


def _results_to_chunks(ranked: list) -> list[ChunkResult]:
    return [ChunkResult.from_search_result(r) for r in ranked]


def _question_answer(
    question: str,
    *,
    max_results: int,
    status_totals: dict[str, int],
) -> tuple[QuestionAnswer, bool]:
    """Return QA row and whether the answer needs human review."""
    try:
        outcome = execute_retrieval_strict(query=question, max_results=max_results)
    except KBNotReadyError:
        raise HTTPException(
            status_code=503,
            detail="Knowledge base is not ready. Run ingest first.",
        ) from None
    except EmptyKBError:
        raise HTTPException(
            status_code=503,
            detail="Knowledge base is empty. Upload documents first.",
        ) from None
    ranked = outcome.results
    chunks = _results_to_chunks(ranked)
    top_score = ranked[0].rerank_score if ranked else 0.0
    top_source = ranked[0].source if ranked else None
    needs_review = (outcome.status != "ok") or (top_score < _confidence_threshold())
    if outcome.status in status_totals:
        status_totals[outcome.status] += 1
    return (
        QuestionAnswer(
            question=question,
            top_source=top_source,
            top_confidence=round(top_score, 4),
            status=outcome.status,
            compiled_context=compile_xml_context(chunks),
        ),
        needs_review,
    )


def _parse_uploaded_file(content: bytes, suffix: str) -> str:
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = tmp.name
    try:
        result = _md.convert(tmp_path)
        return (result.text_content or "").strip()
    finally:
        Path(tmp_path).unlink(missing_ok=True)


@router.post("/fill", response_model=RFPFillResponse, summary="Fill RFP from question list", responses=RESPONSE_503)
async def fill_from_questions(req: RFPFillRequest):
    """
    Given a list of RFP questions, search the knowledge base for
    relevant passages for each one.

    Returns ranked chunks per question. The caller's LLM synthesizes answers.
    """
    if not vectorstore.is_ready():
        raise HTTPException(
            status_code=503,
            detail="Knowledge base not ready. Run ingest.bat first.",
        )

    t_start = time.perf_counter()

    with log_context(phase="rfp"):
        log.info("RFP: processing %d questions", len(req.questions))
        qa_list: list[QuestionAnswer] = []
        answered_cnt = 0
        review_cnt = 0
        status_totals = {"ok": 0, "no_match": 0, "retrieval_error": 0}
        for question in req.questions:
            qa, needs_review = _question_answer(
                question,
                max_results=req.max_results_per_question,
                status_totals=status_totals,
            )
            if needs_review:
                review_cnt += 1
            else:
                answered_cnt += 1
            qa_list.append(qa)
        elapsed = time.perf_counter() - t_start
        log.info(
            "RFP: completed %d/%d questions in %.1fs",
            answered_cnt,
            len(req.questions),
            elapsed,
        )
        return RFPFillResponse(
            status="ok" if answered_cnt > 0 else "no_match",
            message="RFP fill completed.",
            total_questions=len(req.questions),
            answered=answered_cnt,
            needs_review=review_cnt,
            results=qa_list,
            metadata={
                "question_count": len(req.questions),
                "answered_count": answered_cnt,
                "needs_review_count": review_cnt,
                "status_totals": status_totals,
                "elapsed_ms": round(elapsed * 1000, 2),
            },
        )


@router.post("/upload", summary="Upload RFP file and return parsed text", responses=merge_responses(RESPONSE_415, RESPONSE_422, RESPONSE_503))
async def upload_and_fill(
    file: Annotated[
        UploadFile,
        File(..., description="RFP document: PDF, DOCX, XLSX, PPTX, TXT"),
    ],
    max_results_per_question: int = 5,
):
    """
    Upload an RFP file. The server parses the document with MarkItDown and
    returns the extracted text.

    Full question extraction requires an LLM. Pass the returned text to the
    caller's LLM, extract questions there, then call POST /api/rfp/fill.
    """
    if not vectorstore.is_ready():
        raise HTTPException(
            status_code=503,
            detail="Knowledge base not ready. Run ingest.bat first.",
        )

    allowed = {
        ".pdf", ".docx", ".doc", ".xlsx", ".xls",
        ".pptx", ".ppt", ".txt", ".csv", ".md",
    }
    suffix = Path(file.filename).suffix.lower()
    if suffix not in allowed:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type: {suffix}. Allowed: {', '.join(sorted(allowed))}",
        )

    log.info(f"RFP UPLOAD | file='{file.filename}'")

    try:
        text = await asyncio.to_thread(_parse_uploaded_file, await file.read(), suffix)
    except Exception as e:
        log.error(f"RFP UPLOAD parse error: {e}")
        raise HTTPException(status_code=422, detail=f"Failed to parse file: {e}") from e

    if not text:
        raise HTTPException(status_code=422, detail="No text could be extracted from the file.")

    log.info(f"RFP UPLOAD | parsed {len(text)} chars from '{file.filename}'")

    return {
        "filename": file.filename,
        "parsed_text": text,
        "char_count": len(text),
        "instructions": (
            "Pass 'parsed_text' to your LLM to extract questions, "
            "then call POST /api/rfp/fill with the question list."
        ),
    }
