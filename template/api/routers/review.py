from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from kb import product_dir
from review import (
    apply_proposal,
    evidence_report,
    proposal_from_operations,
    review_report,
    update_review_item,
)


router = APIRouter()


class ReviewItemUpdate(BaseModel):
    status: Literal["open", "viewed", "deferred", "resolved"]
    note: str = ""
    reviewer: str | None = None


class ProposalOperation(BaseModel):
    op: Literal["replace", "add", "remove"] = "replace"
    file: Literal["product.yaml", "variants.yaml"]
    path: str = Field(min_length=2)
    value: Any = None


class ProposalCreate(BaseModel):
    reason: str = Field(min_length=1)
    operations: list[ProposalOperation] = Field(min_length=1, max_length=20)


def ensure_product(product_id: str) -> None:
    if not product_dir(product_id).is_dir():
        raise HTTPException(status_code=404, detail="Product not found")


@router.get("/products/{product_id}/review")
def get_review(product_id: str) -> dict[str, Any]:
    ensure_product(product_id)
    return review_report(product_id, product_dir(product_id).parents[1])


@router.patch("/products/{product_id}/review/items/{item_id}")
def patch_review_item(product_id: str, item_id: str, request: ReviewItemUpdate) -> dict[str, Any]:
    ensure_product(product_id)
    try:
        return update_review_item(
            product_id,
            item_id,
            request.status,
            request.note,
            request.reviewer,
            product_dir(product_id).parents[1],
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/products/{product_id}/evidence")
def get_evidence(product_id: str) -> dict[str, Any]:
    ensure_product(product_id)
    return evidence_report(product_id, product_dir(product_id).parents[1])


@router.post("/products/{product_id}/proposals")
def create_proposal(product_id: str, request: ProposalCreate) -> dict[str, Any]:
    ensure_product(product_id)
    try:
        return proposal_from_operations(
            product_id,
            request.reason,
            [operation.model_dump() for operation in request.operations],
            product_dir(product_id).parents[1],
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/products/{product_id}/proposals/{proposal_id}/apply")
def apply_product_proposal(product_id: str, proposal_id: str) -> dict[str, Any]:
    ensure_product(product_id)
    try:
        return apply_proposal(product_id, proposal_id, product_dir(product_id).parents[1])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
