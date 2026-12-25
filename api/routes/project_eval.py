"""Per-project Golden Dataset Evaluation & Regression Suite endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.deps.org_scope import (
    ProjectOrgScope,
    require_project_org_scope_for_member,
    require_project_org_scope_for_reader,
)
from api.openapi_responses import RESPONSE_400, RESPONSE_404, RESPONSE_503, merge_responses
from local_rag.security.request_principal import get_request_principal
from local_rag.eval import golden_store
from local_rag.eval.golden_runner import run_golden_evaluation
from local_rag.workspace.access import AccessDeniedError, assert_project_read_access

router = APIRouter(prefix="/api/projects", tags=["evaluations"])


class GoldenItemInput(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    expected_answer: str = Field(default="", max_length=8000)
    expected_sources: list[str] = Field(default_factory=list)
    expected_doc_names: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class CreateGoldenDatasetRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    items: list[GoldenItemInput] = Field(default_factory=list)


class AddGoldenItemsRequest(BaseModel):
    items: list[GoldenItemInput] = Field(..., min_length=1, max_length=500)


class TriggerEvalRunRequest(BaseModel):
    top_k: int = Field(default=5, ge=1, le=20)
    synthesize_answers: bool = True
    min_recall: float = Field(default=0.5, ge=0.0, le=1.0)
    min_faithfulness: float = Field(default=0.6, ge=0.0, le=1.0)


def _caller_identity() -> str:
    user = get_request_principal()
    if user is None:
        return ""
    return str(getattr(user, "email", None) or getattr(user, "user_id", "") or "")


def _assert_workspace_read(project_id: str) -> None:
    try:
        assert_project_read_access(project_id)
    except AccessDeniedError as exc:
        from api.safe_errors import ACCESS_DENIED_DETAIL

        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL) from exc


def _item_input_to_dict(item: GoldenItemInput) -> dict[str, Any]:
    sources = item.expected_sources or item.expected_doc_names
    return {
        "question": item.question,
        "expected_answer": item.expected_answer,
        "expected_sources": sources,
        "tags": item.tags,
    }


@router.post(
    "/{project_id}/eval/datasets",
    status_code=201,
    responses=merge_responses(RESPONSE_400, RESPONSE_404),
)
def create_eval_dataset(
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
    req: CreateGoldenDatasetRequest,
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    try:
        return golden_store.create_dataset(
            org_id=scope.org_id,
            project_id=scope.project_id,
            name=req.name,
            description=req.description,
            created_by=_caller_identity(),
            initial_items=[_item_input_to_dict(it) for it in req.items],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get(
    "/{project_id}/eval/datasets",
    responses=RESPONSE_404,
)
def list_eval_datasets(
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_reader)],
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    datasets = golden_store.list_datasets(org_id=scope.org_id, project_id=scope.project_id)
    return {"datasets": datasets, "total": len(datasets)}


@router.get(
    "/{project_id}/eval/datasets/{dataset_id}",
    responses=RESPONSE_404,
)
def get_eval_dataset(
    dataset_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_reader)],
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    dataset = golden_store.get_dataset(
        org_id=scope.org_id,
        project_id=scope.project_id,
        dataset_id=dataset_id,
    )
    if dataset is None:
        raise HTTPException(status_code=404, detail="Golden dataset not found.")
    return dataset


@router.delete(
    "/{project_id}/eval/datasets/{dataset_id}",
    responses=RESPONSE_404,
)
def delete_eval_dataset(
    dataset_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    deleted = golden_store.delete_dataset(
        org_id=scope.org_id,
        project_id=scope.project_id,
        dataset_id=dataset_id,
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Golden dataset not found.")
    return {"deleted": True, "dataset_id": dataset_id}


@router.post(
    "/{project_id}/eval/datasets/{dataset_id}/items",
    status_code=201,
    responses=merge_responses(RESPONSE_400, RESPONSE_404),
)
def add_eval_dataset_items(
    dataset_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
    req: AddGoldenItemsRequest,
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    try:
        created = golden_store.add_items(
            org_id=scope.org_id,
            project_id=scope.project_id,
            dataset_id=dataset_id,
            items=[_item_input_to_dict(it) for it in req.items],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if created is None:
        raise HTTPException(status_code=404, detail="Golden dataset not found.")
    return {"dataset_id": dataset_id, "items": created, "added": len(created)}


@router.delete(
    "/{project_id}/eval/datasets/{dataset_id}/items/{item_id}",
    responses=RESPONSE_404,
)
def delete_eval_dataset_item(
    dataset_id: str,
    item_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    deleted = golden_store.delete_item(
        org_id=scope.org_id,
        project_id=scope.project_id,
        dataset_id=dataset_id,
        item_id=item_id,
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Golden item not found.")
    return {"deleted": True, "dataset_id": dataset_id, "item_id": item_id}


@router.post(
    "/{project_id}/eval/datasets/{dataset_id}/runs",
    status_code=201,
    responses=merge_responses(RESPONSE_400, RESPONSE_404, RESPONSE_503),
)
def trigger_eval_run(
    dataset_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_reader)],
    req: TriggerEvalRunRequest | None = None,
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    body = req or TriggerEvalRunRequest()
    try:
        return run_golden_evaluation(
            org_id=scope.org_id,
            project_id=scope.project_id,
            dataset_id=dataset_id,
            top_k=body.top_k,
            synthesize_answers=body.synthesize_answers,
            min_recall=body.min_recall,
            min_faithfulness=body.min_faithfulness,
            created_by=_caller_identity(),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get(
    "/{project_id}/eval/runs",
    responses=RESPONSE_404,
)
def list_eval_runs(
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_reader)],
    dataset_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    runs = golden_store.list_runs(
        org_id=scope.org_id,
        project_id=scope.project_id,
        dataset_id=dataset_id,
        limit=limit,
    )
    return {"runs": runs, "total": len(runs)}


@router.get(
    "/{project_id}/eval/runs/{run_id}",
    responses=RESPONSE_404,
)
def get_eval_run(
    run_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_reader)],
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    run = golden_store.get_run(
        org_id=scope.org_id,
        project_id=scope.project_id,
        run_id=run_id,
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Evaluation run not found.")
    return run
