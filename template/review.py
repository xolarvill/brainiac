from __future__ import annotations

import copy
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode

from kb import load_product, load_sources, load_variants, product_dir, source_inventory
from scripts.build_index import build_index
from scripts.check_quality import quality_report
from scripts.validate import validate_product


REVIEW_FILE = "review.yaml"
ALLOWED_PROPOSAL_FILES = {"product.yaml", "variants.yaml"}
REVIEW_STATUSES = {"open", "viewed", "deferred", "resolved"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def review_path(product_id: str, root: Path) -> Path:
    return product_dir(product_id, root) / REVIEW_FILE


def empty_review() -> dict[str, Any]:
    return {"version": 1, "items": {}, "proposals": []}


def load_review(product_id: str, root: Path) -> dict[str, Any]:
    path = review_path(product_id, root)
    if not path.exists():
        return empty_review()
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return {
        "version": data.get("version", 1),
        "items": data.get("items", {}) if isinstance(data.get("items", {}), dict) else {},
        "proposals": data.get("proposals", []) if isinstance(data.get("proposals", []), list) else [],
    }


def save_review(product_id: str, data: dict[str, Any], root: Path) -> None:
    path = review_path(product_id, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True)


def issue_id(severity: str, message: str) -> str:
    digest = hashlib.sha256(f"{severity}:{message}".encode("utf-8")).hexdigest()[:12]
    return f"issue_{digest}"


def yaml_key_line(path: Path, key: str) -> int | None:
    if not path.exists():
        return None
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if re.match(rf"^{re.escape(key)}:", line):
            return number
    return None


def text_line(path: Path, needle: str) -> int | None:
    if not path.exists() or not needle:
        return None
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if needle in line:
            return number
    return None


def location(
    product_id: str,
    relative_path: str,
    *,
    field: str | None = None,
    line: int | None = None,
    label: str | None = None,
    source_id: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {"path": f"products/{product_id}/{relative_path}"}
    if field:
        item["field"] = field
    if line:
        item["line"] = line
    if label:
        item["label"] = label
    if source_id:
        item["source_id"] = source_id
    return item


def issue_locations(product_id: str, message: str, root: Path) -> list[dict[str, Any]]:
    folder = product_dir(product_id, root)
    sources_path = folder / "sources.yaml"
    product_path = folder / "product.yaml"
    variants_path = folder / "variants.yaml"

    if "No raw sources are registered" in message:
        return [location(product_id, "sources.yaml", field="sources", line=1, label="来源清单为空")]
    if "Evidence-required claims" in message:
        return [
            location(
                product_id,
                "product.yaml",
                field="claims_need_evidence",
                line=yaml_key_line(product_path, "claims_need_evidence"),
                label="需要证据的声明",
            )
        ]
    if "source file(s) need" in message or "not text-searchable" in message:
        return [
            location(
                product_id,
                "sources.yaml",
                field="sources",
                line=1,
                label="来源状态",
            )
        ]
    if "Family product has no variants" in message or "without declared variant_axes" in message:
        return [
            location(
                product_id,
                "variants.yaml",
                field="variants" if "no variants" in message else "variant_axes",
                line=yaml_key_line(variants_path, "variants" if "no variants" in message else "variant_axes"),
                label="规格与 SKU 定义",
            )
        ]
    if "No golden QA" in message:
        return [location(product_id, "golden-qa.yaml", field="golden_qa", line=1, label="Golden QA")]
    if "Search index is missing" in message:
        return [location(product_id, "../indexes/product_kb.sqlite", label="派生检索索引")]

    relative_file = None
    for candidate in ("product.yaml", "variants.yaml", "sources.yaml", "media/media.yaml", "golden-qa.yaml"):
        if candidate in message:
            relative_file = candidate
            break
    if "source changed since ingest" in message or "missing source file" in message:
        relative = message.rsplit(": ", 1)[-1]
        return [
            location(product_id, "sources.yaml", field="sources", line=text_line(sources_path, relative), label="来源清单"),
            location(product_id, relative, label="原始资料"),
        ]
    if relative_file:
        path = folder / relative_file
        return [location(product_id, relative_file, line=1, label="校验错误")]
    return [location(product_id, "product.yaml", line=1, label="产品知识")]


def issue_title(message: str, severity: str) -> str:
    if "source" in message.lower() or "sources" in message.lower():
        return "来源需要检查"
    if "evidence" in message.lower():
        return "声明缺少证据"
    if "variant" in message.lower() or "sku" in message.lower():
        return "规格或 SKU 需要检查"
    if "golden" in message.lower():
        return "缺少 Golden QA"
    if "index" in message.lower():
        return "检索索引需要重建"
    return "结构或一致性错误" if severity == "error" else "需要补充或确认"


def suggested_action(message: str) -> str:
    if "No raw sources" in message:
        return "导入原始资料并重新登记来源清单。"
    if "Evidence-required claims" in message:
        return "为声明添加字段级 source_refs/evidence，或移除未经证实的声明。"
    if "source file(s) need" in message or "source changed" in message:
        return "重新运行 ingest_sources.py，确认来源版本和哈希。"
    if "golden" in message.lower():
        return "补充至少一个可回归的问答案例。"
    if "index" in message.lower():
        return "运行 scripts/build_index.py 重建索引。"
    return "查看定位内容，修复后重新运行质量检查。"


def build_review_items(product_id: str, quality: dict[str, Any], root: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for severity, messages in (("error", quality.get("errors", [])), ("warning", quality.get("warnings", []))):
        for message in messages:
            item_id = issue_id(severity, message)
            items.append(
                {
                    "id": item_id,
                    "severity": severity,
                    "title": issue_title(message, severity),
                    "message": message,
                    "status": "open",
                    "note": "",
                    "reviewer": None,
                    "updated_at": None,
                    "locations": issue_locations(product_id, message, root),
                    "suggested_action": suggested_action(message),
                }
            )
    return items


def review_items(product_id: str, root: Path) -> list[dict[str, Any]]:
    quality = quality_report(product_id, root)
    saved = load_review(product_id, root).get("items", {})
    items = build_review_items(product_id, quality, root)
    for item in items:
        stored = saved.get(item["id"], {})
        if isinstance(stored, dict):
            item.update({key: stored.get(key, item[key]) for key in ("status", "note", "updated_at", "reviewer")})
    return items


def evidence_report(product_id: str, root: Path) -> dict[str, Any]:
    folder = product_dir(product_id, root)
    product = load_product(product_id, root)
    variants = load_variants(product_id, root)
    inventory = source_inventory(product_id, root)
    records = {str(item.get("source_id")): item for item in inventory}
    fields: list[dict[str, Any]] = []

    def add_scope(scope: str, data: dict[str, Any], relative_path: str, identifier: str | None = None) -> None:
        refs_by_field = data.get("evidence", {}) if isinstance(data.get("evidence", {}), dict) else {}
        for field, source_ids in refs_by_field.items():
            refs = [str(source_id) for source_id in source_ids]
            fields.append(
                {
                    "scope": scope,
                    "identifier": identifier,
                    "field": str(field),
                    "path": f"products/{product_id}/{relative_path}",
                    "line": yaml_key_line(folder / relative_path, "evidence"),
                    "sources": [records.get(source_id, {"source_id": source_id, "status": "missing"}) for source_id in refs],
                }
            )
        if data.get("source_refs"):
            refs = [str(source_id) for source_id in data.get("source_refs", [])]
            fields.append(
                {
                    "scope": scope,
                    "identifier": identifier,
                    "field": "source_refs",
                    "path": f"products/{product_id}/{relative_path}",
                    "line": yaml_key_line(folder / relative_path, "source_refs"),
                    "sources": [records.get(source_id, {"source_id": source_id, "status": "missing"}) for source_id in refs],
                }
            )

    add_scope("product", product, "product.yaml")
    for variant in variants:
        add_scope("variant", variant, "variants.yaml", str(variant.get("sku_id", "")))

    evidence_map = product.get("evidence", {}) if isinstance(product.get("evidence", {}), dict) else {}
    unlinked_claims = [
        {
            "claim": claim,
            "field": "claims_need_evidence",
            "path": f"products/{product_id}/product.yaml",
            "line": yaml_key_line(folder / "product.yaml", "claims_need_evidence"),
            "source_ids": evidence_map.get(claim, []),
        }
        for claim in product.get("claims_need_evidence", [])
        if not evidence_map.get(claim)
    ]
    return {
        "product_id": product_id,
        "sources": inventory,
        "fields": fields,
        "unlinked_claims": unlinked_claims,
    }


def review_report(product_id: str, root: Path) -> dict[str, Any]:
    quality = quality_report(product_id, root)
    items = review_items(product_id, root)
    review = load_review(product_id, root)
    counts = {status: sum(item["status"] == status for item in items) for status in REVIEW_STATUSES}
    return {
        "product_id": product_id,
        "quality_status": quality["status"],
        "quality_summary": quality["summary"],
        "items": items,
        "summary": {"total": len(items), **counts},
        "proposals": review.get("proposals", []),
    }


def update_review_item(
    product_id: str,
    item_id: str,
    status: str,
    note: str,
    reviewer: str | None,
    root: Path,
) -> dict[str, Any]:
    if status not in REVIEW_STATUSES:
        raise ValueError(f"Unsupported review status: {status}")
    items = {item["id"] for item in review_items(product_id, root)}
    if item_id not in items:
        raise KeyError(f"Review item not found: {item_id}")
    data = load_review(product_id, root)
    data["items"][item_id] = {
        "status": status,
        "note": note.strip(),
        "reviewer": reviewer.strip() if reviewer else None,
        "updated_at": now_iso(),
    }
    save_review(product_id, data, root)
    return next(item for item in review_items(product_id, root) if item["id"] == item_id)


def pointer_tokens(path: str) -> list[str]:
    if not path.startswith("/") or path == "/":
        raise ValueError("Patch path must be a non-root JSON pointer")
    tokens = [token.replace("~1", "/").replace("~0", "~") for token in path[1:].split("/")]
    if any(not token or token in {".", ".."} for token in tokens):
        raise ValueError("Patch path contains an empty or unsafe segment")
    return tokens


def pointer_get(document: Any, tokens: list[str]) -> tuple[bool, Any]:
    current = document
    for token in tokens:
        if isinstance(current, dict) and token in current:
            current = current[token]
        elif isinstance(current, list) and token.isdigit() and int(token) < len(current):
            current = current[int(token)]
        else:
            return False, None
    return True, copy.deepcopy(current)


def pointer_set(document: Any, tokens: list[str], value: Any, *, add: bool = False) -> None:
    parent = document
    for token in tokens[:-1]:
        if isinstance(parent, dict) and token in parent:
            parent = parent[token]
        elif isinstance(parent, list) and token.isdigit() and int(token) < len(parent):
            parent = parent[int(token)]
        else:
            raise ValueError("Patch parent does not exist")
    token = tokens[-1]
    if isinstance(parent, dict):
        if not add and token not in parent:
            raise ValueError("Replace path does not exist")
        parent[token] = copy.deepcopy(value)
        return
    if isinstance(parent, list):
        if add and token == "-":
            parent.append(copy.deepcopy(value))
        elif token.isdigit() and int(token) < len(parent):
            parent[int(token)] = copy.deepcopy(value)
        else:
            raise ValueError("List patch index does not exist")
        return
    raise ValueError("Patch parent is not writable")


def pointer_remove(document: Any, tokens: list[str]) -> Any:
    parent = document
    for token in tokens[:-1]:
        exists, parent = pointer_get(parent, [token])
        if not exists:
            raise ValueError("Remove parent does not exist")
    token = tokens[-1]
    if isinstance(parent, dict) and token in parent:
        return parent.pop(token)
    if isinstance(parent, list) and token.isdigit() and int(token) < len(parent):
        return parent.pop(int(token))
    raise ValueError("Remove path does not exist")


def load_editable_documents(product_id: str, root: Path) -> dict[str, Any]:
    folder = product_dir(product_id, root)
    documents: dict[str, Any] = {}
    for file_name in ALLOWED_PROPOSAL_FILES:
        path = folder / file_name
        if not path.is_file():
            raise FileNotFoundError(f"Editable file not found: {file_name}")
        with path.open("r", encoding="utf-8") as handle:
            documents[file_name] = yaml.safe_load(handle) or {}
    return documents


def proposal_from_operations(product_id: str, reason: str, operations: list[dict[str, Any]], root: Path) -> dict[str, Any]:
    if not reason.strip():
        raise ValueError("Proposal reason is required")
    if not operations or len(operations) > 20:
        raise ValueError("A proposal must contain between 1 and 20 operations")
    documents = load_editable_documents(product_id, root)
    working = copy.deepcopy(documents)
    normalized: list[dict[str, Any]] = []
    for operation in operations:
        file_name = str(operation.get("file", ""))
        if file_name not in ALLOWED_PROPOSAL_FILES:
            raise ValueError(f"Only product.yaml and variants.yaml can be edited: {file_name}")
        action = str(operation.get("op", "replace"))
        if action not in {"replace", "add", "remove"}:
            raise ValueError(f"Unsupported patch operation: {action}")
        path = str(operation.get("path", ""))
        tokens = pointer_tokens(path)
        exists, before = pointer_get(working[file_name], tokens)
        if action == "replace" and not exists:
            raise ValueError(f"Replace path does not exist: {file_name}{path}")
        if action == "add":
            pointer_set(working[file_name], tokens, operation.get("value"), add=True)
            after = copy.deepcopy(operation.get("value"))
        elif action == "remove":
            pointer_remove(working[file_name], tokens)
            after = None
        else:
            pointer_set(working[file_name], tokens, operation.get("value"))
            after = copy.deepcopy(operation.get("value"))
        normalized.append({"op": action, "file": file_name, "path": path, "before": before if exists else None, "after": after})

    payload = json.dumps(normalized, ensure_ascii=False, sort_keys=True, default=str)
    proposal_id = f"prop_{hashlib.sha256(f'{now_iso()}:{payload}'.encode()).hexdigest()[:12]}"
    proposal = {
        "proposal_id": proposal_id,
        "status": "draft",
        "reason": reason.strip(),
        "created_at": now_iso(),
        "operations": normalized,
    }
    data = load_review(product_id, root)
    data["proposals"].append(proposal)
    save_review(product_id, data, root)
    return proposal


def atomic_write_text(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(text)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def yaml_node_at(node: Any, tokens: list[str]) -> Any | None:
    current = node
    for token in tokens:
        if isinstance(current, MappingNode):
            match = next((value for key, value in current.value if key.value == token), None)
            if match is None:
                return None
            current = match
        elif isinstance(current, SequenceNode) and token.isdigit() and int(token) < len(current.value):
            current = current.value[int(token)]
        else:
            return None
    return current


def yaml_scalar_text(value: Any) -> str | None:
    if isinstance(value, (dict, list)):
        return None
    rendered = yaml.safe_dump(value, default_flow_style=True, allow_unicode=True).strip()
    if "\n" in rendered:
        rendered = rendered.split("\n...", 1)[0]
    if "\n" in rendered:
        return None
    return rendered


def preserve_yaml_replacements(text: str, operations: list[dict[str, Any]]) -> str | None:
    current = text
    for operation in operations:
        if operation["op"] != "replace":
            return None
        replacement = yaml_scalar_text(operation.get("after"))
        if replacement is None:
            return None
        try:
            node = yaml_node_at(yaml.compose(current), pointer_tokens(operation["path"]))
        except yaml.YAMLError:
            return None
        if not isinstance(node, ScalarNode) or node.start_mark.line != node.end_mark.line:
            return None
        current = current[: node.start_mark.index] + replacement + current[node.end_mark.index :]
    return current


def apply_proposal(product_id: str, proposal_id: str, root: Path) -> dict[str, Any]:
    review = load_review(product_id, root)
    proposal = next((item for item in review["proposals"] if item.get("proposal_id") == proposal_id), None)
    if proposal is None:
        raise KeyError(f"Proposal not found: {proposal_id}")
    if proposal.get("status") == "applied":
        return proposal

    original = load_editable_documents(product_id, root)
    working = copy.deepcopy(original)
    folder = product_dir(product_id, root)
    original_texts = {
        file_name: (folder / file_name).read_text(encoding="utf-8")
        for file_name in ALLOWED_PROPOSAL_FILES
    }
    for operation in proposal.get("operations", []):
        file_name = operation["file"]
        tokens = pointer_tokens(operation["path"])
        exists, current = pointer_get(working[file_name], tokens)
        if (current if exists else None) != operation.get("before"):
            raise ValueError(f"Proposal is stale at {file_name}{operation['path']}; create a new proposal")
        if operation["op"] == "remove":
            pointer_remove(working[file_name], tokens)
        else:
            pointer_set(working[file_name], tokens, operation.get("after"), add=operation["op"] == "add")

    operations_by_file: dict[str, list[dict[str, Any]]] = {}
    for operation in proposal.get("operations", []):
        operations_by_file.setdefault(operation["file"], []).append(operation)
    try:
        for file_name, operations in operations_by_file.items():
            preserved = preserve_yaml_replacements(original_texts[file_name], operations)
            text = preserved if preserved is not None else yaml.safe_dump(working[file_name], sort_keys=False, allow_unicode=True)
            atomic_write_text(folder / file_name, text)
        errors = validate_product(folder)
        if errors:
            raise ValueError("Validation failed: " + " | ".join(errors))
        build_index(root)
    except Exception:
        for file_name in operations_by_file:
            atomic_write_text(folder / file_name, original_texts[file_name])
        raise

    proposal["status"] = "applied"
    proposal["applied_at"] = now_iso()
    save_review(product_id, review, root)
    return proposal
