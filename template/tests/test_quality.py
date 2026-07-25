from __future__ import annotations

import shutil
from pathlib import Path

from scripts.check_quality import quality_report
from scripts.ingest_sources import ingest_product_sources


ROOT = Path(__file__).resolve().parents[1]


def test_quality_report_marks_changed_sources_blocked(tmp_path: Path) -> None:
    product_id = "quality-product"
    product_folder = tmp_path / "products" / product_id
    shutil.copytree(ROOT / "products" / "_template", product_folder)
    source_file = product_folder / "raw" / "supplier-docs" / "spec.txt"
    source_file.write_text("Initial specification.", encoding="utf-8")
    ingest_product_sources(product_id, tmp_path)
    source_file.write_text("Changed specification.", encoding="utf-8")

    report = quality_report(product_id, tmp_path)

    assert report["status"] == "blocked"
    assert any("source changed since ingest" in error for error in report["errors"])
