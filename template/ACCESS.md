# Agent Access Manual

This repository is the source of truth for product knowledge. Consuming agents can read it directly or through the optional local API.

## Rules For All Agents

- Treat YAML, Markdown, `golden-qa.yaml`, and `media/media.yaml` as source truth.
- Treat `indexes/` and `exports/` as derived artifacts.
- Treat `products/<product_id>/raw/` as evidence only, not official product knowledge.
- Treat `products/<product_id>/sources.yaml` as the machine-readable inventory of raw evidence.
- Treat `source_refs` and field-level `evidence` maps as the only accepted links from official facts to raw evidence.
- Do not make claims listed in `claims_forbidden`.
- Do not present `claims_need_evidence` as proven unless a source file supports it.
- Prefer media transcripts and metadata over raw video files.

## Direct File Access

Read these files for a product:

```text
products/<product_id>/product.yaml
products/<product_id>/variants.yaml
products/<product_id>/faq.md
products/<product_id>/objections.md
products/<product_id>/care-guide.md
products/<product_id>/compliance.md
products/<product_id>/comparison.md
products/<product_id>/golden-qa.yaml
products/<product_id>/media/media.yaml
products/<product_id>/sources.yaml
```

Use `source-notes.md` for evidence gaps, unresolved questions, and human judgment.

## API Access

Start the local API:

```bash
uv run uvicorn api.main:app --reload --port 8710
```

For human review, open `http://127.0.0.1:8710/review/`. The review UI surfaces quality warnings, source freshness, claim boundaries, variant combinations, and a small retrieval test. Review status and notes are persisted in `products/<product_id>/review.yaml`; structured proposals can only edit `product.yaml` or `variants.yaml`, and writeback re-checks the current value plus validation.

Useful endpoints:

```text
GET  /health
GET  /products
GET  /products/{product_id}
GET  /products/{product_id}/variants
POST /products/{product_id}/variants/resolve
GET  /products/{product_id}/media
GET  /products/{product_id}/sources
GET  /products/{product_id}/quality
POST /context/customer-support
POST /context/listing
POST /context/ad-copy
POST /context/seo
GET  /search?q=...&product_id=...
```

Context request shape:

```json
{
  "product_id": "<product-id>",
  "variant_identifier": "<model-or-sku>",
  "variant_query": "A natural-language model or specification request",
  "variant_options": {"option_name": "value"},
  "customer_question": "What should I know about this product?",
  "language": "en",
  "channel": "support"
}
```

## Which Access Mode To Use

- Use direct files when an agent can work inside the repo and needs full traceability.
- Use FastAPI when another local tool or agent needs a stable interface.
- Use exports when the consumer only needs a reproducible context bundle.
- Use `/search` when the consumer needs source-backed snippets; preserve each result's `source_id` and `path` in the generated answer.
- Use `/products/{product_id}/sources` to check whether evidence is `current`, `stale`, or `missing` before relying on it.
- Use `/products/{product_id}/review` for structured review items, `/products/{product_id}/evidence` for field-level evidence links, and `PATCH /products/{product_id}/review/items/{item_id}` to persist review status.
- Create proposals with `POST /products/{product_id}/proposals`; apply only after human confirmation with `POST /products/{product_id}/proposals/{proposal_id}/apply`.
- Use `/products/{product_id}/quality` or `scripts/check_quality.py` before a broad downstream generation run; do not proceed when its status is `blocked`.
- Search results include a relevance `score`; preserve the result's `source_id` and `path` in the generated answer.
- Resolve a model/SKU or option combination before generating a variant page. Treat `ambiguous` as a selection request, and use `selection_options` to ask for the missing specification.
- Context responses include `inherited_facts`, `available_options`, and `evidence`; use parent facts together with the selected variant facts.
- Evidence records include the source path and SHA-256 when a fact has a valid source reference. Do not treat missing evidence as proof.
