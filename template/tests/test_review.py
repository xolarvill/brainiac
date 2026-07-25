from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from kb import load_product
from review import (
    apply_proposal,
    evidence_report,
    proposal_from_operations,
    review_report,
    update_review_item,
)


ROOT = Path(__file__).resolve().parents[1]


def copy_example(tmp_path: Path) -> tuple[str, Path]:
    product_id = "review-product"
    product_folder = tmp_path / "products" / product_id
    shutil.copytree(ROOT / "products" / "example-orthopedic-dog-bed", product_folder)
    return product_id, product_folder


def test_review_report_exposes_locations_and_persists_status(tmp_path: Path) -> None:
    product_id, _ = copy_example(tmp_path)

    report = review_report(product_id, tmp_path)
    assert report["summary"]["open"] >= 2
    assert report["items"][0]["locations"][0]["path"].endswith("sources.yaml")

    updated = update_review_item(product_id, report["items"][0]["id"], "viewed", "已检查来源目录", "Victor", tmp_path)

    assert updated["status"] == "viewed"
    assert updated["note"] == "已检查来源目录"
    assert review_report(product_id, tmp_path)["summary"]["viewed"] == 1


def test_evidence_report_lists_unlinked_claims(tmp_path: Path) -> None:
    product_id, _ = copy_example(tmp_path)

    evidence = evidence_report(product_id, tmp_path)

    assert len(evidence["unlinked_claims"]) == 3
    assert evidence["unlinked_claims"][0]["path"].endswith("product.yaml")


def test_proposal_requires_current_value_and_applies_after_validation(tmp_path: Path) -> None:
    product_id, _ = copy_example(tmp_path)
    product_path = tmp_path / "products" / product_id / "product.yaml"
    variants_path = tmp_path / "products" / product_id / "variants.yaml"
    product_before = product_path.read_text(encoding="utf-8")
    variants_before = variants_path.read_text(encoding="utf-8")
    warranty_line = next(line for line in product_before.splitlines(keepends=True) if line.startswith("warranty:"))

    proposal = proposal_from_operations(
        product_id,
        "修正文案",
        [{"op": "replace", "file": "product.yaml", "path": "/warranty", "value": "Updated return policy."}],
        tmp_path,
    )
    assert proposal["operations"][0]["before"].startswith("30-day")
    applied = apply_proposal(product_id, proposal["proposal_id"], tmp_path)

    assert applied["status"] == "applied"
    assert load_product(product_id, tmp_path)["warranty"] == "Updated return policy."
    assert variants_path.read_text(encoding="utf-8") == variants_before
    assert product_path.read_text(encoding="utf-8") == product_before.replace(warranty_line, "warranty: Updated return policy.\n")


def test_stale_proposal_is_rejected_without_overwriting_newer_value(tmp_path: Path) -> None:
    product_id, _ = copy_example(tmp_path)
    first = proposal_from_operations(product_id, "第一次修改", [{"file": "product.yaml", "path": "/warranty", "value": "First."}], tmp_path)
    second = proposal_from_operations(product_id, "过期修改", [{"file": "product.yaml", "path": "/warranty", "value": "Second."}], tmp_path)
    apply_proposal(product_id, first["proposal_id"], tmp_path)

    with pytest.raises(ValueError, match="stale"):
        apply_proposal(product_id, second["proposal_id"], tmp_path)
    assert load_product(product_id, tmp_path)["warranty"] == "First."


def test_proposal_rejects_files_outside_edit_allowlist(tmp_path: Path) -> None:
    product_id, _ = copy_example(tmp_path)

    with pytest.raises(ValueError, match="Only product.yaml and variants.yaml"):
        proposal_from_operations(product_id, "不应写入 Markdown", [{"file": "faq.md", "path": "/0", "value": "bad"}], tmp_path)
