from __future__ import annotations

from fastapi import APIRouter, HTTPException

from kb import product_dir, source_inventory

router = APIRouter()


@router.get("/products/{product_id}/sources")
def get_sources(product_id: str) -> list[dict]:
    if not product_dir(product_id).exists():
        raise HTTPException(status_code=404, detail="Product not found")
    return source_inventory(product_id)
