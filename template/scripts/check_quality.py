from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kb import (
    load_golden_qa,
    load_product,
    load_variant_axes,
    load_variants,
    product_dir,
    source_inventory,
)
from scripts.validate import validate_product


def quality_report(product_id: str, root: Path = ROOT) -> dict[str, Any]:
    folder = product_dir(product_id, root)
    if not folder.is_dir():
        raise FileNotFoundError(f"Product not found: {product_id}")

    product = load_product(product_id, root)
    variants = load_variants(product_id, root)
    sources = source_inventory(product_id, root)
    errors = validate_product(folder)
    warnings: list[str] = []

    if not sources:
        warnings.append("No raw sources are registered yet.")
    stale_sources = [item for item in sources if item.get("status") in {"stale", "missing"}]
    if stale_sources:
        warnings.append(f"{len(stale_sources)} source file(s) need to be re-ingested or restored.")
    if sources and not any(item.get("readable") for item in sources):
        warnings.append("Registered sources are not text-searchable; inspect binary files on demand.")
    if product.get("product_level") == "family" and not variants:
        warnings.append("Family product has no variants yet.")
    if variants and not load_variant_axes(product_id, root):
        warnings.append("Variants exist without declared variant_axes.")
    if product.get("claims_need_evidence") and not product.get("evidence"):
        warnings.append("Evidence-required claims have no product-level field links yet.")
    if not load_golden_qa(product_id, root):
        warnings.append("No golden QA cases are registered yet.")
    if not (root / "indexes" / "product_kb.sqlite").exists():
        warnings.append("Search index is missing; run scripts/build_index.py.")

    checks = [
        {
            "name": "schema_and_consistency",
            "status": "pass" if not errors else "fail",
            "issues": errors,
        },
        {
            "name": "sources",
            "status": "pass" if sources and not stale_sources else "warn",
            "counts": {
                "total": len(sources),
                "current": sum(item.get("status") == "current" for item in sources),
                "stale": sum(item.get("status") == "stale" for item in sources),
                "missing": sum(item.get("status") == "missing" for item in sources),
            },
        },
        {
            "name": "variants",
            "status": "pass" if variants else "warn",
            "count": len(variants),
        },
        {
            "name": "golden_qa",
            "status": "pass" if load_golden_qa(product_id, root) else "warn",
            "count": len(load_golden_qa(product_id, root)),
        },
        {
            "name": "claim_evidence",
            "status": (
                "pass"
                if product.get("claims_need_evidence") and product.get("evidence")
                else ("warn" if product.get("claims_need_evidence") else "pass")
            ),
            "count": len(product.get("claims_need_evidence", [])),
        },
        {
            "name": "search_index",
            "status": "pass" if (root / "indexes" / "product_kb.sqlite").exists() else "warn",
        },
    ]
    status = "blocked" if errors else ("needs_review" if warnings else "ready")
    return {
        "product_id": product_id,
        "status": status,
        "summary": {
            "ready": "Ready for downstream Agent use.",
            "needs_review": "Usable, but review the listed gaps before relying on it broadly.",
            "blocked": "Fix validation errors before downstream Agent use.",
        }[status],
        "counts": {
            "sources": len(sources),
            "variants": len(variants),
            "golden_qa": len(load_golden_qa(product_id, root)),
            "claims_needing_evidence": len(product.get("claims_need_evidence", [])),
        },
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Report whether product knowledge is ready for downstream agents.")
    parser.add_argument("product_id", nargs="?", help="Product to inspect; omit to inspect all products.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    parser.add_argument("--strict", action="store_true", help="Return non-zero when review warnings exist.")
    args = parser.parse_args()

    product_ids = [args.product_id] if args.product_id else [path.name for path in sorted((ROOT / "products").iterdir()) if path.is_dir() and path.name != "_template"]
    reports = [quality_report(product_id) for product_id in product_ids]
    if args.json:
        print(json.dumps(reports[0] if args.product_id else reports, indent=2, ensure_ascii=False))
    else:
        for report in reports:
            print(f"{report['product_id']}: {report['status']} — {report['summary']}")
            for issue in report["errors"]:
                print(f"  ERROR: {issue}")
            for warning in report["warnings"]:
                print(f"  WARN: {warning}")
    return 1 if any(report["status"] == "blocked" or (args.strict and report["status"] == "needs_review") for report in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
