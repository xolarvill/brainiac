# 本地产品知识库

这是一个可直接复制的 Brainiac 产品知识库模板。它把产品资料分成三层：

1. `raw/`：原始证据，保留供应商文件、网页、评论、客服记录和媒体资料。
2. `product.yaml`、`variants.yaml`、Markdown：经过判断后的正式知识。
3. `indexes/`、`exports/`：可以重建的搜索索引和下游上下文。

## 从零开始

在本目录执行：

```bash
uv sync --extra dev
uv run python scripts/new_product.py my-product --name "My Product"
uv run python scripts/ingest_sources.py my-product /path/to/materials
uv run python scripts/validate.py
uv run python scripts/check_conflicts.py
uv run python scripts/build_index.py
uv run python scripts/check_quality.py my-product
uv run python scripts/export_support_context.py
```

确认验证通过后启动 API：

```bash
uv run uvicorn api.main:app --reload --port 8710
```

启动后打开 [审核工作台](http://127.0.0.1:8710/review/)。它会显示质量状态、待处理项、来源证据、声明边界、SKU 矩阵，并支持持久化审核状态、查看定位和生成需确认的结构化 YAML 修改提案。停止 API：按 `Ctrl-C`。

如果只想检查模板代码：

```bash
uv run pytest
```

## 导入资料

```bash
uv run python scripts/ingest_sources.py <product-id> /path/to/file-or-folder
```

命令会复制资料到 `products/<product-id>/raw/imported/`，更新 `sources.yaml` 并重建 SQLite 索引。手动放入 `raw/` 后，不带第二个参数再运行一次即可重新登记。

文本、表格、JSON/YAML 和 HTML 会被全文检索；PDF、图片、视频等二进制资料会被保留并计算哈希，但不会自动抽取进上下文。大文件先保留路径和来源，按需读取相关页即可。

检查来源状态：

```bash
curl -s http://127.0.0.1:8710/products/<product-id>/sources
```

`status` 为 `current`、`stale` 或 `missing`。资料发生变化后重新运行 `ingest_sources.py`。

交给 Agent 前查看产品质量：

```bash
uv run python scripts/check_quality.py <product-id>
uv run python scripts/check_quality.py <product-id> --json
```

`ready` 表示当前没有已知提醒；`needs_review` 表示可以使用但还有缺口；`blocked` 表示验证错误，必须先修复。需要把提醒也作为失败时使用 `--strict`。

## 产品和 SKU 怎么写

共同事实写入 `products/<product-id>/product.yaml`；型号、SKU 和规格组合写入 `variants.yaml`：

```yaml
variant_axes:
  - key: resolution_mp
    label: Resolution
    value_type: number
    unit: MP
  - key: focal_length_mm
    label: Focal Length
    value_type: number
    unit: mm

variants:
  - sku_id: FAC-20-12
    model_number: FAC-20-12
    options:
      resolution_mp: 20
      focal_length_mm: 12
    source_refs: []
    media_refs: []
```

推荐用命令新增：

```bash
uv run python scripts/new_variant.py <product-id> <sku-id> \
  --model-number <model-number> \
  --option resolution_mp=20 \
  --option focal_length_mm=12 \
  --source-ref src_123456789abc \
  --evidence options=src_123456789abc
```

多个规格组合必须各自成为一个明确的 variant。不要让 Agent 根据相邻 SKU 自己补齐缺失规格。

验证器会拒绝缺少规格轴或重复规格组合的变体。

## 来源证据和声明

```yaml
source_refs:
  - src_123456789abc
evidence:
  common_facts.material:
    - src_123456789abc
```

`source_refs` 和 `evidence` 中的来源 ID 必须存在于 `sources.yaml`，否则验证失败。声明边界在 `product.yaml` 中维护：

- `claims_allowed`：允许使用的表达。
- `claims_need_evidence`：有来源后才允许使用。
- `claims_forbidden`：任何导出和 Agent 回答都不能使用。

## Agent 消费方式

先阅读 [`ACCESS.md`](ACCESS.md)。常用 API：

```text
GET  /products/{product_id}/sources
GET  /products/{product_id}/quality
GET  /search?q=...&product_id=...
POST /products/{product_id}/variants/resolve
POST /context/customer-support
POST /context/listing
POST /context/ad-copy
POST /context/seo
```

解析接口也接受 `query`，例如 `{"query":"Please show the 20 MP 12 mm model"}`。它只做可解释的型号、单位和选项匹配；仍然有多个组合时返回 `ambiguous`，不会替用户选择。

变体解析结果：

- `matched`：使用 `selected_variant`。
- `ambiguous`：读取 `selection_options`，追问缺失规格。
- `not_found`：报告没有匹配组合。
- `not_selected`：请求没有提供足够的变体信息。

`/search` 返回 `source_id`、`path`、命中片段、`score`（数值越高越相关）和 `source_status`；只有 `current` 或 `curated` 的结果适合直接引用。`/context/listing` 和 `/context/customer-support` 会同时返回父产品事实、变体事实、可用选项、声明边界和证据。

## 每次更新后的检查

```bash
uv run python scripts/validate.py
uv run python scripts/check_conflicts.py
uv run pytest
uv run python scripts/build_index.py
uv run python scripts/check_quality.py <product-id>
uv run python scripts/export_support_context.py
uv run python scripts/export_shopify.py
```

不要直接修改 `indexes/` 或 `exports/`；先修改产品源文件，通过验证后再重建。
