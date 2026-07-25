from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent
PRODUCTS_DIR = ROOT / "products"
REQUIRED_PRODUCT_FILES = [
    "product.yaml",
    "variants.yaml",
    "faq.md",
    "objections.md",
    "care-guide.md",
    "compliance.md",
    "comparison.md",
    "source-notes.md",
    "sources.yaml",
    "golden-qa.yaml",
    "media/media.yaml",
]
RAW_SOURCE_DIRS = [
    "raw/supplier-docs",
    "raw/competitor-pages",
    "raw/customer-reviews",
    "raw/customer-support",
    "raw/interview-notes",
    "raw/media-inbox",
]
MARKDOWN_MODULES = [
    "faq.md",
    "objections.md",
    "care-guide.md",
    "compliance.md",
    "comparison.md",
    "source-notes.md",
]
CONFLICT_SCAN_FILES = [
    "faq.md",
    "objections.md",
    "care-guide.md",
    "comparison.md",
]


def load_yaml(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    return {} if data is None else data


def write_yaml(path: Path, data: Any) -> None:
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def product_dirs(root: Path = ROOT) -> list[Path]:
    products = root / "products"
    return sorted(path for path in products.iterdir() if path.is_dir() and path.name != "_template")


def product_dir(product_id: str, root: Path = ROOT) -> Path:
    return root / "products" / product_id


def load_product(product_id: str, root: Path = ROOT) -> dict[str, Any]:
    return load_yaml(product_dir(product_id, root) / "product.yaml")


def load_variant_data(product_id: str, root: Path = ROOT) -> dict[str, Any]:
    return load_yaml(product_dir(product_id, root) / "variants.yaml")


def load_variants(product_id: str, root: Path = ROOT) -> list[dict[str, Any]]:
    data = load_variant_data(product_id, root)
    return data.get("variants", [])


def load_variant_axes(product_id: str, root: Path = ROOT) -> list[dict[str, Any]]:
    return load_variant_data(product_id, root).get("variant_axes", [])


def normalize_identifier(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())


def normalize_option_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value).lower()).strip("_")


def normalize_option_value(value: Any) -> str:
    return re.sub(r"\s+", "", str(value).lower())


def option_values_match(stored: Any, requested: Any, axis: dict[str, Any] | None = None) -> bool:
    stored_value = normalize_option_value(stored)
    requested_value = normalize_option_value(requested)
    if stored_value == requested_value:
        return True
    unit = normalize_option_value((axis or {}).get("unit", ""))
    return bool(unit) and (
        stored_value + unit == requested_value or requested_value + unit == stored_value
    )


def variant_options(variant: dict[str, Any], axes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    options = dict(variant.get("options", {}))
    for axis in axes or []:
        key = axis.get("key")
        if key and key not in options and key in variant:
            options[key] = variant[key]
    return options


def variant_identifier_values(variant: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for key in ["variant_id", "sku_id", "model_number"]:
        if variant.get(key):
            values.append(str(variant[key]))
    aliases = variant.get("aliases", [])
    values.extend(str(value) for value in aliases if value)
    for value in variant.get("identifiers", {}).values():
        if isinstance(value, list):
            values.extend(str(item) for item in value if item)
        elif value:
            values.append(str(value))
    return values


def resolve_variant(
    product_id: str,
    identifier: str | None = None,
    options: dict[str, Any] | None = None,
    root: Path = ROOT,
) -> dict[str, Any]:
    variants = load_variants(product_id, root)
    axes = load_variant_axes(product_id, root)
    candidates = variants
    axes_by_key = {normalize_option_key(axis.get("key")): axis for axis in axes if axis.get("key")}

    if identifier:
        needle = normalize_identifier(identifier)
        candidates = [
            variant
            for variant in variants
            if needle and any(normalize_identifier(value) == needle for value in variant_identifier_values(variant))
        ]

    axis_aliases: dict[str, str] = {}
    for axis in axes:
        canonical_key = normalize_option_key(axis.get("key"))
        axis_aliases[canonical_key] = canonical_key
        axis_aliases.update({normalize_option_key(alias): canonical_key for alias in axis.get("aliases", [])})
    requested_options = {
        axis_aliases.get(normalize_option_key(key), normalize_option_key(key)): value
        for key, value in (options or {}).items()
    }
    if requested_options:
        candidates = [
            variant
            for variant in candidates
            if all(
                option_values_match(variant_options(variant, axes).get(key), value, axes_by_key.get(key))
                for key, value in requested_options.items()
            )
        ]

    if not identifier and not requested_options:
        status = "matched" if len(variants) == 1 else ("not_selected" if variants else "not_found")
    elif len(candidates) == 1:
        status = "matched"
    elif candidates:
        status = "ambiguous"
    else:
        status = "not_found"

    selection_options: dict[str, list[Any]] = {}
    for axis in axes:
        key = normalize_option_key(axis.get("key"))
        if not key or key in requested_options:
            continue
        values: list[Any] = []
        markers: set[str] = set()
        for variant in candidates:
            value = variant_options(variant, axes).get(key)
            marker = json.dumps(value, ensure_ascii=False, sort_keys=True)
            if value is not None and marker not in markers:
                markers.add(marker)
                values.append(value)
        if values:
            selection_options[key] = values

    return {
        "status": status,
        "selected_variant": candidates[0] if status == "matched" else None,
        "matches": candidates,
        "variant_axes": axes,
        "requested_identifier": identifier,
        "requested_options": requested_options,
        "selection_options": selection_options,
    }


def infer_variant_request(product_id: str, query: str, root: Path = ROOT) -> dict[str, Any]:
    variants = load_variants(product_id, root)
    axes = load_variant_axes(product_id, root)
    normalized_query = normalize_identifier(query)
    identifier_matches = [
        variant
        for variant in variants
        if any(normalize_identifier(value) in normalized_query for value in variant_identifier_values(variant))
    ]
    identifier = identifier_matches[0].get("sku_id") if len(identifier_matches) == 1 else None

    query_tokens = search_tokens(query)
    options: dict[str, Any] = {}
    for axis in axes:
        key = normalize_option_key(axis.get("key"))
        unit = normalize_option_value(axis.get("unit", ""))
        matches: dict[str, Any] = {}
        for variant in variants:
            value = variant_options(variant, axes).get(key)
            if value is None:
                continue
            if unit:
                found = normalize_option_value(value) + unit in normalize_option_value(query)
            else:
                value_tokens = search_tokens(str(value))
                found = any(
                    query_tokens[index : index + len(value_tokens)] == value_tokens
                    for index in range(len(query_tokens) - len(value_tokens) + 1)
                ) if value_tokens else False
            if found:
                matches[json.dumps(value, ensure_ascii=False, sort_keys=True)] = value
        if len(matches) == 1:
            options[key] = next(iter(matches.values()))
    return {"identifier": identifier, "options": options}


def load_media(product_id: str, root: Path = ROOT) -> dict[str, Any]:
    return load_yaml(product_dir(product_id, root) / "media" / "media.yaml")


def load_sources(product_id: str, root: Path = ROOT) -> list[dict[str, Any]]:
    data = load_yaml(product_dir(product_id, root) / "sources.yaml")
    return data.get("sources", [])


def source_inventory(product_id: str, root: Path = ROOT) -> list[dict[str, Any]]:
    inventory: list[dict[str, Any]] = []
    folder = product_dir(product_id, root)
    for record in load_sources(product_id, root):
        item = dict(record)
        path = folder / str(record.get("path", ""))
        if not path.is_file():
            item["status"] = "missing"
        else:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            item["status"] = "current" if digest == record.get("sha256") else "stale"
        inventory.append(item)
    return inventory


def source_status_for_id(product_id: str, source_id: str, root: Path = ROOT) -> str:
    # ponytail: scan the local manifest per result; cache only when large catalogs make search slow.
    if source_id.startswith("kb_"):
        return "curated"
    for record in source_inventory(product_id, root):
        if record.get("source_id") == source_id:
            return str(record.get("status", "unknown"))
    return "untracked"


def referenced_source_ids(data: dict[str, Any]) -> list[str]:
    refs = [str(value) for value in data.get("source_refs", []) if value]
    for values in data.get("evidence", {}).values():
        if isinstance(values, list):
            refs.extend(str(value) for value in values if value)
    return refs


def source_evidence(
    product_id: str,
    variant: dict[str, Any] | None = None,
    root: Path = ROOT,
) -> list[dict[str, Any]]:
    records = {record.get("source_id"): record for record in source_inventory(product_id, root)}
    product = load_product(product_id, root)
    scopes = [("product", product)]
    if variant:
        scopes.append((f"variant:{variant.get('sku_id', 'unknown')}", variant))

    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str | None, str]] = set()
    for scope, data in scopes:
        for source_id in data.get("source_refs", []):
            key = (scope, None, str(source_id))
            if key not in seen:
                seen.add(key)
                result.append(_source_evidence_record(scope, None, str(source_id), records))
        for field, source_ids in data.get("evidence", {}).items():
            for source_id in source_ids:
                key = (scope, str(field), str(source_id))
                if key not in seen:
                    seen.add(key)
                    result.append(_source_evidence_record(scope, str(field), str(source_id), records))
    return result


def _source_evidence_record(
    scope: str,
    field: str | None,
    source_id: str,
    records: dict[str | None, dict[str, Any]],
) -> dict[str, Any]:
    record = records.get(source_id)
    evidence: dict[str, Any] = {"source_id": source_id, "scope": scope}
    if field:
        evidence["field"] = field
    if record:
        evidence.update(
            {
                "path": record.get("path"),
                "kind": record.get("kind"),
                "mime_type": record.get("mime_type"),
                "sha256": record.get("sha256"),
                "status": record.get("status", "unknown"),
            }
        )
    else:
        evidence["status"] = "missing"
    return evidence


def inherited_variant_facts(
    product: dict[str, Any],
    variant: dict[str, Any] | None,
    axes: list[dict[str, Any]],
) -> dict[str, Any]:
    variant = variant or {}
    return {
        "common_facts": product.get("common_facts", {}),
        "product_attributes": product.get("attributes", {}),
        "variant_options": variant_options(variant, axes),
        "variant_attributes": variant.get("attributes", {}),
    }


def available_variant_options(product_id: str, root: Path = ROOT) -> dict[str, list[Any]]:
    axes = load_variant_axes(product_id, root)
    values: dict[str, list[Any]] = {axis.get("key"): [] for axis in axes if axis.get("key")}
    markers: dict[str, set[str]] = {key: set() for key in values}
    for variant in load_variants(product_id, root):
        for key, value in variant_options(variant, axes).items():
            if key not in values or value is None:
                continue
            marker = json.dumps(value, ensure_ascii=False, sort_keys=True)
            if marker not in markers[key]:
                markers[key].add(marker)
                values[key].append(value)
    return values


def source_id_for_path(path: Path, root: Path = ROOT) -> str:
    product_root = root / "products" / path.relative_to(root / "products").parts[0]
    relative_path = path.relative_to(product_root).as_posix().encode("utf-8")
    return f"src_{hashlib.sha256(relative_path).hexdigest()[:12]}"


def source_kind_for_path(path: Path) -> str:
    return {
        ".csv": "table",
        ".html": "webpage",
        ".htm": "webpage",
        ".json": "structured-data",
        ".md": "text",
        ".rst": "text",
        ".txt": "text",
        ".tsv": "table",
        ".yaml": "structured-data",
        ".yml": "structured-data",
    }.get(path.suffix.lower(), path.suffix.lower().lstrip(".") or "file")


def readable_source(path: Path) -> bool:
    return path.suffix.lower() in {".csv", ".html", ".htm", ".json", ".md", ".rst", ".txt", ".tsv", ".yaml", ".yml"}


def read_source_text(path: Path) -> str | None:
    if not readable_source(path):
        return None
    try:
        return read_text(path)
    except UnicodeDecodeError:
        return None


def load_golden_qa(product_id: str, root: Path = ROOT) -> list[dict[str, Any]]:
    data = load_yaml(product_dir(product_id, root) / "golden-qa.yaml")
    return data if isinstance(data, list) else []


def find_variant(product_id: str, sku_id: str | None, root: Path = ROOT) -> dict[str, Any]:
    if not sku_id:
        return {}
    for variant in load_variants(product_id, root):
        if variant.get("sku_id") == sku_id:
            return variant
    return {}


def markdown_bundle(product_id: str, root: Path = ROOT) -> dict[str, str]:
    folder = product_dir(product_id, root)
    return {name: read_text(folder / name) for name in MARKDOWN_MODULES}


def build_customer_support_context(
    product_id: str,
    sku_id: str | None = None,
    root: Path = ROOT,
    customer_question: str | None = None,
) -> dict[str, Any]:
    product = load_product(product_id, root)
    variant = find_variant(product_id, sku_id, root)
    axes = load_variant_axes(product_id, root)
    resolution = resolve_variant(product_id, sku_id, root=root)
    return {
        "product_id": product_id,
        "parent_product_id": product_id,
        "sku_id": sku_id,
        "relevant_facts": [
            {"product_name": product.get("product_name")},
            {"common_facts": product.get("common_facts", {})},
            {"attributes": product.get("attributes", {})},
        ],
        "variant_facts": variant,
        "variant_options": variant_options(variant, axes),
        "inherited_facts": inherited_variant_facts(product, variant, axes),
        "resolution": resolution,
        "evidence": source_evidence(product_id, variant or None, root),
        "care_instructions": read_text(product_dir(product_id, root) / "care-guide.md").splitlines(),
        "claim_boundaries": {
            "allowed": product.get("claims_allowed", []),
            "need_evidence": product.get("claims_need_evidence", []),
            "forbidden": product.get("claims_forbidden", []),
        },
        "suggested_answer_style": product.get("answer_style", "clear, source-backed, cautious"),
        "must_not_say": product.get("claims_forbidden", []),
        "golden_qa": load_golden_qa(product_id, root),
        "retrieved_evidence": index_search(customer_question, root, product_id) if customer_question else [],
        "source_files": [
            f"products/{product_id}/product.yaml",
            f"products/{product_id}/variants.yaml",
            f"products/{product_id}/faq.md",
            f"products/{product_id}/care-guide.md",
            f"products/{product_id}/compliance.md",
            f"products/{product_id}/golden-qa.yaml",
            f"products/{product_id}/sources.yaml",
        ],
    }


def search_tokens(query: str) -> list[str]:
    tokens = re.findall(r"[^\W_]+", query.casefold(), flags=re.UNICODE)
    compact_units = [
        re.sub(r"\s+", "", value.casefold())
        for value in re.findall(r"\d+(?:\.\d+)?\s*[a-zA-Z]+", query)
    ]
    return list(dict.fromkeys(tokens + compact_units))


def search_snippet(text: str, query: str, size: int = 300) -> str:
    lowered = text.casefold()
    positions = [lowered.find(token.casefold()) for token in search_tokens(query)]
    positions = [position for position in positions if position >= 0]
    start = max(0, min(positions, default=0) - 80)
    return text[start : start + size]


def raw_search(query: str, root: Path = ROOT, product_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    tokens = search_tokens(query)
    if not tokens:
        return []
    results: list[dict[str, Any]] = []
    for folder in product_dirs(root):
        if product_id and folder.name != product_id:
            continue
        for path in list(folder.glob("*.md")) + list(folder.glob("*.yaml")) + list((folder / "media").glob("*.yaml")):
            text = read_text(path)
            if any(token in text.casefold() for token in tokens):
                source_id = f"kb_{hashlib.sha256(path.relative_to(root).as_posix().encode()).hexdigest()[:12]}"
                results.append(
                    {
                        "product_id": folder.name,
                        "source_id": source_id,
                        "path": str(path.relative_to(root)),
                        "kind": "knowledge",
                        "snippet": search_snippet(text, query),
                        "score": None,
                        "source_status": source_status_for_id(folder.name, source_id, root),
                    }
                )
        for path in sorted(folder.joinpath("raw").rglob("*")):
            if not path.is_file():
                continue
            text = read_source_text(path)
            if text is None:
                continue
            if any(token in text.casefold() for token in tokens):
                source_id = source_id_for_path(path, root)
                results.append(
                    {
                        "product_id": folder.name,
                        "source_id": source_id,
                        "path": str(path.relative_to(root)),
                        "kind": source_kind_for_path(path),
                        "snippet": search_snippet(text, query),
                        "score": None,
                        "source_status": source_status_for_id(folder.name, source_id, root),
                    }
                )
        if len(results) >= limit:
            return results[:limit]
    return results[:limit]


def index_search(query: str | None, root: Path = ROOT, product_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    if not query or not query.strip():
        return []
    db_path = root / "indexes" / "product_kb.sqlite"
    if not db_path.exists():
        return raw_search(query, root, product_id, limit)
    tokens = search_tokens(query)
    if not tokens:
        return []
    fts_query = " OR ".join(f'"{token.replace(chr(34), "")}"' for token in tokens)
    with sqlite3.connect(db_path) as db:
        try:
            rows = db.execute(
                "select product_id, source_id, path, kind, "
                "snippet(docs_fts, 4, '[', ']', '...', 16), bm25(docs_fts) "
                "from docs_fts where docs_fts match ? "
                + ("and product_id = ? " if product_id else "")
                + "order by bm25(docs_fts) "
                + "limit ?",
                (fts_query, product_id, limit) if product_id else (fts_query, limit),
            ).fetchall()
            return [
                {
                    "product_id": product,
                    "source_id": source,
                    "path": path,
                    "kind": kind,
                    "snippet": snippet,
                    "score": round(-float(score), 6),
                    "source_status": source_status_for_id(product, source, root),
                }
                for product, source, path, kind, snippet, score in rows
            ]
        except sqlite3.Error:
            try:
                rows = db.execute(
                    "select product_id, source_id, path, kind, content from docs where lower(content) like ? "
                    + ("and product_id = ? " if product_id else "")
                    + "limit ?",
                    (f"%{query.lower()}%", product_id, limit) if product_id else (f"%{query.lower()}%", limit),
                ).fetchall()
                return [
                    {
                        "product_id": product,
                        "source_id": source,
                        "path": path,
                        "kind": kind,
                        "snippet": search_snippet(content, query),
                        "score": None,
                        "source_status": source_status_for_id(product, source, root),
                    }
                    for product, source, path, kind, content in rows
                ]
            except sqlite3.Error:
                return raw_search(query, root, product_id, limit)
