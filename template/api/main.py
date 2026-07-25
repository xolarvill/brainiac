from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from api.routers import context, health, media, products, review, search, sources, variants

app = FastAPI(title="Product KB API", version="0.1.0")
app.include_router(health.router)
app.include_router(products.router)
app.include_router(variants.router)
app.include_router(media.router)
app.include_router(context.router)
app.include_router(search.router)
app.include_router(sources.router)
app.include_router(review.router)

UI_DIR = Path(__file__).resolve().parent.parent / "ui"
app.mount("/review", StaticFiles(directory=UI_DIR, html=True), name="review-ui")
