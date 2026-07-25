# Brainiac

把本地产品资料整理成一个**可追溯、可按 SKU 调取、能被下游 Agent 使用**的知识库。

Brainiac 适合个人或小团队先在本地建立产品知识资产：供应商 PDF、规格表、网页、评论、客服记录和媒体资料留在磁盘上；Agent 从结构化事实、来源证据和检索结果中生成客服、商品页、SEO 或广告内容。

## 你现在能用它做什么

| 目标 | 入口 |
| --- | --- |
| 新建一个产品知识库 | `template/scripts/new_product.py` |
| 导入本地资料并记录哈希 | `template/scripts/ingest_sources.py` |
| 新增型号、SKU 和规格组合 | `template/scripts/new_variant.py` |
| 检查来源、变体和声明边界 | `validate.py`、`check_conflicts.py` |
| 判断产品是否适合交给 Agent | `check_quality.py` 或 `/products/{id}/quality` |
| 给下游 Agent 提供上下文 | `api/`、`exports/`、`ACCESS.md` |

## 5 分钟开始

要求：macOS/Linux、Python 3.11+，以及已安装的 [`uv`](https://docs.astral.sh/uv/)。

```bash
cd template
uv sync --extra dev

# 1. 创建产品文件夹
uv run python scripts/new_product.py fixed-aperture-camera --name "Fixed Aperture Camera"

# 2. 导入一个文件或一个资料文件夹
uv run python scripts/ingest_sources.py fixed-aperture-camera /path/to/materials

# 3. 验证并生成搜索索引、Agent 导出
uv run python scripts/validate.py
uv run python scripts/check_conflicts.py
uv run python scripts/build_index.py
uv run python scripts/check_quality.py fixed-aperture-camera
uv run python scripts/export_support_context.py

# 4. 启动本地 API
uv run uvicorn api.main:app --reload --port 8710
```

看到 `Validation passed`、`Conflict check passed` 后，在浏览器打开审核工作台：<http://127.0.0.1:8710/review/>。它会读取质量状态、待处理项、来源状态、声明边界和 SKU 矩阵，并支持持久化审核状态、定位证据、生成需确认的结构化 YAML 修改提案；停止服务：回到运行 API 的终端按 `Ctrl-C`。

如果只是想确认模板是否正常：

```bash
cd template
uv run pytest
```

## 文件是怎么分层的

```text
products/<product_id>/
├── raw/                 # 原始资料：证据，不是最终事实
├── sources.yaml         # 原始资料的路径、类型、大小、哈希和状态
├── product.yaml         # 父产品/SPU 的共同事实和声明边界
├── variants.yaml        # 型号、SKU、规格轴、组合和变体事实
├── source-notes.md      # 未解决问题、证据缺口和人工判断
├── faq.md ...           # 给人和 Agent 阅读的知识模块
└── media/media.yaml     # 图片、视频、转录稿的元数据

indexes/                 # SQLite 搜索索引，可随时重建
exports/                 # 下游渠道上下文，可随时重建
api/                    # 可选的本地 FastAPI 服务
```

源事实只写入 `products/<product_id>/`。不要手工修改 `indexes/` 或 `exports/`；它们是派生物。

## 导入资料的正确方式

最简单的方式是直接把文件或文件夹交给命令：

```bash
uv run python scripts/ingest_sources.py <product-id> /path/to/file-or-folder
```

命令会把资料复制到 `raw/imported/`，写入 `sources.yaml`，并重建索引。也可以手动把资料放进 `raw/` 后运行：

```bash
uv run python scripts/ingest_sources.py <product-id>
```

当前行为：

- Markdown、TXT、CSV、TSV、JSON、YAML、HTML 会进入全文检索。
- PDF、图片、视频等二进制资料会被保留、计算 SHA-256 并登记，但不会被强行塞进上下文窗口。
- 大 PDF 可以先作为证据文件保存；需要抽取时，让 Agent 按路径读取相关页，而不是把 200MB 文件整体放进对话。
- 资料被修改后，`validate.py` 会报 `source changed since ingest`；重新运行导入命令即可更新清单。

## 多 SKU 和父产品

父产品的共同事实放在 `product.yaml`，规格轴和具体组合放在 `variants.yaml`。例如固定光圈相机可以这样表达：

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
    media_refs: []
  - sku_id: FAC-40-28
    model_number: FAC-40-28
    options:
      resolution_mp: 40
      focal_length_mm: 28
    media_refs: []
```

新增 SKU 时优先使用：

```bash
uv run python scripts/new_variant.py fixed-aperture-camera FAC-20-12 \
  --model-number FAC-20-12 \
  --option resolution_mp=20 \
  --option focal_length_mm=12 \
  --source-ref src_123456789abc \
  --evidence options=src_123456789abc
```

### 解析变体时不要猜

```bash
curl -s http://127.0.0.1:8710/products/fixed-aperture-camera/variants/resolve \
  -H 'Content-Type: application/json' \
  -d '{"options":{"resolution_mp":"20MP","focal_length_mm":"12mm"}}'
```

结果：

- `matched`：可以使用 `selected_variant`。
- `ambiguous`：不要自行挑选；读取 `selection_options`，向用户追问缺少的规格。
- `not_found`：保留原问题并报告没有匹配组合。
- `not_selected`：产品有多个变体，但请求没有提供足够信息。

## 给下游 Agent 的三种用法

### 1. 搜索证据

```bash
curl -s 'http://127.0.0.1:8710/search?q=20MP%2012mm&product_id=fixed-aperture-camera&limit=5'
```

每条结果包含 `source_id`、`path`、`kind`、命中片段、`score`（数值越高越相关）和 `source_status`。只有 `current` 或 `curated` 的结果适合直接引用；看到 `stale` 或 `untracked` 时先重新登记或人工确认。

### 2. 生成商品页上下文

```bash
curl -s http://127.0.0.1:8710/context/listing \
  -H 'Content-Type: application/json' \
  -d '{
    "product_id":"fixed-aperture-camera",
    "page_mode":"variant",
    "variant_query":"Please show the 20 MP 12 mm model",
    "variant_options":{"resolution_mp":"20MP","focal_length_mm":"12mm"}
  }'
```

上下文会同时提供：父产品共同事实、全部变体、当前选中变体、可用选项、声明边界和来源证据。

### 3. 生成客服上下文

```bash
curl -s http://127.0.0.1:8710/context/customer-support \
  -H 'Content-Type: application/json' \
  -d '{
    "product_id":"fixed-aperture-camera",
    "variant_identifier":"FAC-20-12",
    "customer_question":"Which lens option is this?",
    "channel":"support"
  }'
```

Agent 应遵守返回的 `claim_boundaries`、`must_not_say`、`resolution` 和 `evidence`，缺证据时说明未知，不把推测写成产品事实。

验证器会同时检查每个变体是否包含全部声明轴，以及是否存在重复的规格组合；重复组合必须先合并或澄清。

## 证据和声明边界

官方事实可以在 `product.yaml` 或 `variants.yaml` 中声明来源：

```yaml
source_refs:
  - src_123456789abc
evidence:
  common_facts.use_cases:
    - src_123456789abc
```

`validate.py` 会确认这些 ID 存在于 `sources.yaml`。来源文件被修改或删除时，会显示为 `stale` 或 `missing`，不能继续当作已验证证据。

## 交给 Agent 前先看质量状态

```bash
uv run python scripts/check_quality.py fixed-aperture-camera
uv run python scripts/check_quality.py fixed-aperture-camera --json
```

状态含义：

- `ready`：验证通过，当前没有已知提醒。
- `needs_review`：可以使用，但还有来源、变体、声明证据或 QA 覆盖缺口。
- `blocked`：存在验证错误，先修复再交给下游 Agent。

如果要在 CI 或发布脚本中把提醒也当成失败：

```bash
uv run python scripts/check_quality.py fixed-aperture-camera --strict
```

同时维护：

- `claims_allowed`：已有依据、允许表达的声明。
- `claims_need_evidence`：必须找到来源才能表达的声明。
- `claims_forbidden`：禁止出现在 FAQ、商品文案、导出物和 Agent 回答中的表达。
- `source-notes.md`：记录证据不足，不要用猜测填空。

## 常用维护流程

```bash
# 资料新增或替换
uv run python scripts/ingest_sources.py <product-id> /path/to/materials

# 修改 YAML/Markdown 后
uv run python scripts/validate.py
uv run python scripts/check_conflicts.py
uv run python scripts/build_index.py
uv run python scripts/check_quality.py <product-id>
uv run python scripts/export_support_context.py
uv run python scripts/export_shopify.py
```

Agent 操作知识库前先读 [`template/AGENT.md`](template/AGENT.md) 和 [`template/ACCESS.md`](template/ACCESS.md)。前者规定如何维护，后者规定下游如何消费。

## 通过 Codex 使用

如果已经安装 Brainiac 插件，可以让 Codex 操作独立的知识库目录：

```text
$product-kb-init initialize this folder as a Brainiac product knowledge repo
$product-kb-accumulate ingest products/<product-id>/raw into products/<product-id>
$product-kb-update update FAC-20-12 using products/<product-id>/raw/supplier-docs/spec.pdf
```

聊天只传任务和文件路径；原始资料留在磁盘，知识库文件才是可复查、可提交、可被下游 Agent 重复使用的资产。

## 当前边界

Brainiac 当前专注于本地单仓库工作流：来源登记、结构化产品/SKU 知识、可解释全文检索、变体解析、证据引用和导出。它暂不默认提供登录、多租户、云端同步或自动 OCR；这些能力可以在确认实际资料量和使用者后再加入。
