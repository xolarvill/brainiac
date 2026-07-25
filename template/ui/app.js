const state = {
  products: [], productId: "", product: null, quality: null, sources: [], variants: [],
  review: null, evidence: null, issueFilter: "all", reviewStatusFilter: "all", sourceFilter: "all", selectedVariant: null, selectedIssueId: null,
};

const $ = (selector) => document.querySelector(selector);
const escapeHTML = (value) => String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[char]));

async function getJSON(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
  return response.json();
}

function statusLabel(status) {
  return { ready: "可以使用", needs_review: "需要关注", blocked: "已阻断" }[status] || status;
}

function statusColor(status) {
  return status === "ready" ? "green" : status === "blocked" ? "red" : "amber";
}

function displayName(productId) {
  return state.products.find((item) => item.id === productId)?.name || productId;
}

function humanCheckName(name) {
  return {
    schema_and_consistency: "结构与一致性", sources: "来源文件", variants: "规格与 SKU",
    golden_qa: "Golden QA", claim_evidence: "声明证据", search_index: "检索索引",
  }[name] || name;
}

function formatValue(value) {
  if (value == null || value === "") return "—";
  if (Array.isArray(value)) return value.join("、");
  if (typeof value === "object") return Object.entries(value).map(([key, item]) => `${key}: ${formatValue(item)}`).join("；");
  return String(value);
}

function setText(selector, value) { $(selector).textContent = value; }

function renderProductList() {
  const list = $("#productList");
  list.innerHTML = state.products.length ? state.products.map((product) => `<button class="product-item ${product.id === state.productId ? "active" : ""}" data-product-id="${escapeHTML(product.id)}" type="button"><span class="product-bullet"></span><span class="product-item-name">${escapeHTML(product.name)}</span></button>`).join("") : `<div class="empty-state">还没有产品</div>`;
  list.querySelectorAll("[data-product-id]").forEach((button) => button.addEventListener("click", () => loadProduct(button.dataset.productId)));
}

function renderProductSelect() {
  $("#productSelect").innerHTML = state.products.map((product) => `<option value="${escapeHTML(product.id)}">${escapeHTML(product.name)}</option>`).join("");
  $("#productSelect").value = state.productId;
}

function renderHero() {
  const product = state.product;
  const quality = state.quality;
  setText("#breadcrumbProduct", product.product_name || state.productId);
  setText("#productName", product.product_name || state.productId);
  setText("#productId", product.product_id || state.productId);
  setText("#productCategory", product.category || "未分类");
  setText("#productLevel", product.product_level === "family" ? "父产品 / 产品族" : "单一产品");
  setText("#qualitySummary", quality.summary);
  $("#heroStatus").innerHTML = `<div class="status-label">审核状态</div><div class="status-value ${escapeHTML(quality.status)}"><span class="status-dot ${statusColor(quality.status)}"></span>${statusLabel(quality.status)}</div>`;
  setText("#lastSync", `读取于 ${new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })}`);
}

function renderMetrics() {
  const counts = state.quality.counts;
  const current = state.quality.checks.find((item) => item.name === "sources")?.counts?.current || 0;
  setText("#sourceMetric", counts.sources);
  setText("#sourceMetricNote", counts.sources ? `${current} 个当前版本` : "尚未登记原始资料");
  setText("#variantMetric", counts.variants);
  setText("#variantMetricNote", counts.variants ? "已声明规格组合" : "还没有规格组合");
  setText("#qaMetric", counts.golden_qa);
  setText("#claimMetric", counts.claims_needing_evidence);
  setText("#claimMetricNote", counts.claims_needing_evidence ? "发布前需要逐项核实" : "无额外证据要求");
  const actionable = state.review.summary.open + state.review.summary.viewed + state.review.summary.deferred;
  setText("#navIssueCount", actionable);
  setText("#issueCount", actionable);
  setText("#issueNote", actionable ? `${actionable} 项需要检查` : "当前没有待处理项");
}

function renderIssues() {
  const issues = state.review.items.filter((issue) => (state.issueFilter === "all" || issue.severity === state.issueFilter) && (state.reviewStatusFilter === "all" || issue.status === state.reviewStatusFilter));
  $("#issueList").innerHTML = issues.length ? issues.map((issue) => `<div class="issue-row ${state.selectedIssueId === issue.id ? "selected" : ""}" data-issue-id="${escapeHTML(issue.id)}" role="button" tabindex="0"><span class="issue-icon ${issue.severity}">${issue.severity === "error" ? "×" : "!"}</span><span class="issue-title">${escapeHTML(issue.title)}</span><span class="issue-detail">${escapeHTML(issue.message)}</span><span class="issue-severity ${issue.severity}">${reviewStatusLabel(issue.status)}</span></div>`).join("") : `<div class="empty-state"><strong>${state.quality.status === "ready" ? "知识库已通过审核" : "这个筛选下没有项目"}</strong><span>${state.quality.status === "ready" ? "可以提供给下游 Agent 使用。" : "切换筛选查看其他审核项。"}</span></div>`;
  $("#issueList").querySelectorAll("[data-issue-id]").forEach((row) => {
    row.addEventListener("click", () => { state.selectedIssueId = row.dataset.issueId; renderIssues(); renderIssueDetail(); });
    row.addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); state.selectedIssueId = row.dataset.issueId; renderIssues(); renderIssueDetail(); } });
  });
  $("#issueFilters").querySelectorAll(".filter-tab").forEach((button) => button.classList.toggle("active", button.dataset.filter === state.issueFilter));
  $("#reviewStatusFilter").value = state.reviewStatusFilter;
}

function reviewStatusLabel(status) { return { open: "待处理", viewed: "已查看", deferred: "已延后", resolved: "已解决" }[status] || status; }

function renderProposalCard(proposal) {
  const changes = (proposal.operations || []).map((operation) => `<div class="diff-row"><span>${escapeHTML(operation.file)}${escapeHTML(operation.path)}</span><span class="diff-before">${escapeHTML(formatValue(operation.before))}</span><span class="diff-after">${escapeHTML(formatValue(operation.after))}</span></div>`).join("");
  return `<div class="proposal-card"><div class="proposal-card-header"><span>${escapeHTML(proposal.reason)}</span><span class="proposal-status ${proposal.status}">${proposal.status === "applied" ? "已写回" : "待确认"}</span></div><div class="proposal-card-meta">${escapeHTML(proposal.proposal_id)} · ${escapeHTML(proposal.created_at || "")}</div><div class="proposal-diff">${changes}</div>${proposal.status === "applied" ? "" : `<button class="button button-primary apply-proposal" data-proposal-id="${escapeHTML(proposal.proposal_id)}" type="button">确认并写回</button>`}</div>`;
}

function renderIssueDetail() {
  const detail = $("#issueDetail");
  const issue = state.review.items.find((item) => item.id === state.selectedIssueId);
  if (!issue) { detail.hidden = true; return; }
  detail.hidden = false;
  const locations = (issue.locations || []).map((item) => `<div class="location-item"><span class="location-icon">⌖</span><div><strong>${escapeHTML(item.label || "相关位置")}</strong><span>${escapeHTML(item.path)}${item.line ? ` · 第 ${item.line} 行` : ""}${item.field ? ` · ${escapeHTML(item.field)}` : ""}</span></div></div>`).join("");
  const missing = (state.evidence?.unlinked_claims || []).filter((item) => issue.message.includes("Evidence-required") && item.claim).map((item) => `<div class="missing-evidence-item"><span class="issue-icon warning">!</span><div><strong>${escapeHTML(item.claim)}</strong><span>${escapeHTML(item.path)}${item.line ? ` · 第 ${item.line} 行` : ""} · 尚未绑定来源</span></div></div>`).join("");
  detail.innerHTML = `<div class="detail-header"><div><h3>${escapeHTML(issue.title)}</h3><div class="detail-meta">${escapeHTML(issue.id)} · ${escapeHTML(issue.severity === "error" ? "阻断项" : "质量提醒")}</div></div><button class="button button-quiet" id="closeIssueDetail" type="button">收起</button></div><p class="detail-message">${escapeHTML(issue.message)}</p><div class="detail-section"><div class="detail-section-title"><span>定位</span><span>${(issue.locations || []).length} 处</span></div><div class="location-list">${locations || `<div class="claim-empty">没有额外定位</div>`}</div></div>${missing ? `<div class="detail-section"><div class="detail-section-title"><span>缺失的证据绑定</span><span>${(state.evidence?.unlinked_claims || []).length}</span></div><div class="missing-evidence-list">${missing}</div></div>` : ""}<div class="detail-section"><div class="detail-section-title"><span>建议动作</span></div><p class="detail-message">${escapeHTML(issue.suggested_action || "查看定位内容，修复后重新运行质量检查。")}</p></div><div class="detail-section"><div class="detail-section-title"><span>审核记录</span><span>不改变质量结论</span></div><div class="review-form"><select class="field-select" id="issueStatusSelect" aria-label="审核状态"><option value="open">待处理</option><option value="viewed">已查看</option><option value="deferred">已延后</option><option value="resolved">已解决</option></select><input class="field-input" id="reviewerInput" placeholder="审核人（可选）" value="${escapeHTML(issue.reviewer || "")}" /><button class="button button-dark" id="saveReviewButton" type="button">保存审核记录</button><textarea class="field-textarea" id="issueNoteInput" placeholder="备注：为什么延后、已核对哪份资料…">${escapeHTML(issue.note || "")}</textarea></div></div><div class="detail-section"><div class="detail-section-title"><span>生成安全修改提案</span><span>确认前不会写文件</span></div><form class="proposal-form" id="proposalForm"><select class="field-select" id="proposalFile" aria-label="提案文件"><option value="product.yaml">product.yaml</option><option value="variants.yaml">variants.yaml</option></select><input class="field-input" id="proposalPath" placeholder="JSON 路径，例如 /warranty 或 /variants/0/options/size" required /><textarea class="field-textarea" id="proposalValue" placeholder="新值：字符串直接填写；数组/对象使用 JSON"></textarea><input class="field-input proposal-reason" id="proposalReason" value="修复：${escapeHTML(issue.title)}" aria-label="提案原因" required /><span class="proposal-hint">提案仅允许修改两个结构化 YAML 文件；应用前会检查当前值是否仍与提案一致，并重新运行验证。</span><button class="button button-primary proposal-submit" type="submit">生成 diff 提案</button></form></div>`;
  $("#issueStatusSelect").value = issue.status;
  $("#closeIssueDetail").addEventListener("click", () => { state.selectedIssueId = null; renderIssues(); renderIssueDetail(); });
  $("#saveReviewButton").addEventListener("click", saveReviewItem);
  $("#proposalForm").addEventListener("submit", createProposal);
}

async function saveReviewItem() {
  const issue = state.review.items.find((item) => item.id === state.selectedIssueId);
  if (!issue) return;
  try {
    const updated = await sendJSON(`/products/${encodeURIComponent(state.productId)}/review/items/${encodeURIComponent(issue.id)}`, "PATCH", { status: $("#issueStatusSelect").value, note: $("#issueNoteInput").value, reviewer: $("#reviewerInput").value });
    Object.assign(issue, updated);
    renderMetrics(); renderIssues(); renderIssueDetail();
  } catch (error) { showActionError(error); }
}

function parseProposalValue(value) {
  const trimmed = value.trim();
  if (!trimmed) return "";
  try { return JSON.parse(trimmed); } catch { return value; }
}

async function createProposal(event) {
  event.preventDefault();
  try {
    const proposal = await sendJSON(`/products/${encodeURIComponent(state.productId)}/proposals`, "POST", { reason: $("#proposalReason").value, operations: [{ op: "replace", file: $("#proposalFile").value, path: $("#proposalPath").value, value: parseProposalValue($("#proposalValue").value) }] });
    state.review.proposals.unshift(proposal);
    $("#proposalForm").reset();
    renderIssueDetail(); renderProposals();
  } catch (error) { showActionError(error); }
}

function showActionError(error) {
  $("#appError").textContent = `操作失败：${error.message}`;
  $("#appError").hidden = false;
}

async function sendJSON(path, method, body) {
  const response = await fetch(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || `${response.status} ${response.statusText}`);
  return payload;
}

function renderProposals() {
  $("#proposalList").innerHTML = state.review?.proposals?.length ? state.review.proposals.map(renderProposalCard).join("") : `<div class="empty-state">还没有修改提案。选择一个审核问题后，可以生成结构化 diff。</div>`;
  $("#proposalList").querySelectorAll(".apply-proposal").forEach((button) => button.addEventListener("click", async () => {
    try {
      await sendJSON(`/products/${encodeURIComponent(state.productId)}/proposals/${encodeURIComponent(button.dataset.proposalId)}/apply`, "POST", {});
      await loadProduct(state.productId);
    } catch (error) { showActionError(error); }
  }));
}

function renderChecks() {
  $("#checkList").innerHTML = state.quality.checks.map((check) => `<div class="check-item"><span class="check-mark ${check.status === "pass" ? "pass" : check.status === "fail" ? "fail" : "warn"}">${check.status === "pass" ? "✓" : check.status === "fail" ? "×" : "!"}</span><span>${humanCheckName(check.name)}</span></div>`).join("");
}

function renderClaims() {
  const groups = [["allowedClaims", "allowedCount", state.product.claims_allowed || []], ["evidenceClaims", "evidenceCount", state.product.claims_need_evidence || []], ["forbiddenClaims", "forbiddenCount", state.product.claims_forbidden || []]];
  groups.forEach(([listId, countId, claims]) => {
    setText(`#${countId}`, claims.length);
    $(`#${listId}`).innerHTML = claims.length ? claims.map((claim) => `<span class="claim">${escapeHTML(claim)}</span>`).join("") : `<span class="claim-empty">未配置</span>`;
  });
}

function sourceStatusLabel(status) { return { current: "当前", stale: "已过期", missing: "缺失", unknown: "未知" }[status] || status; }

function renderSources() {
  const sources = state.sources.filter((source) => state.sourceFilter === "all" || source.status === state.sourceFilter);
  $("#sourceList").innerHTML = sources.length ? sources.map((source) => `<div class="source-row"><span class="source-icon">▤</span><div><div class="source-name" title="${escapeHTML(source.path || source.source_id)}">${escapeHTML(source.path || source.source_id)}</div><div class="source-kind">${escapeHTML(source.kind || "未标注类型")}${source.readable === false ? " · 不可直接检索" : " · 可检索"}</div></div><span class="source-status ${escapeHTML(source.status || "unknown")}"><span class="status-dot"></span>${sourceStatusLabel(source.status || "unknown")}</span></div>`).join("") : `<div class="empty-state"><strong>${state.sources.length ? "没有符合条件的来源" : "还没有登记原始来源"}</strong><span>${state.sources.length ? "切换状态筛选查看其他来源。" : "把供应商资料放入 raw/ 后运行 ingest_sources.py。"}</span></div>`;
}

function variantColumns() {
  const axes = state.variants.flatMap((variant) => Object.keys(variant.options || {}));
  return [...new Set(axes)].slice(0, 3);
}

function renderVariants() {
  const columns = variantColumns();
  setText("#variantCount", state.variants.length);
  if (!state.variants.length) {
    $("#variantList").innerHTML = `<div class="empty-state"><strong>还没有规格组合</strong><span>父产品可以在 variants.yaml 中登记 SKU。</span></div>`;
    $("#variantDetail").hidden = true;
    return;
  }
  const head = columns.map((column) => `<th>${escapeHTML(column)}</th>`).join("");
  const rows = state.variants.map((variant, index) => `<tr data-variant-index="${index}" class="${state.selectedVariant === index ? "selected" : ""}"><td>${escapeHTML(variant.sku_id || variant.variant_id || `变体 ${index + 1}`)}</td>${columns.map((column) => `<td><span class="variant-pill">${escapeHTML(formatValue((variant.options || {})[column]))}</span></td>`).join("")}<td>${escapeHTML(formatValue(variant.dimensions_cm || variant.attributes || "—"))}</td></tr>`).join("");
  $("#variantList").innerHTML = `<table class="variant-table"><thead><tr><th>SKU / 编号</th>${head}<th>其他规格</th></tr></thead><tbody>${rows}</tbody></table>`;
  $("#variantList").querySelectorAll("[data-variant-index]").forEach((row) => row.addEventListener("click", () => { state.selectedVariant = Number(row.dataset.variantIndex); renderVariants(); }));
  const detail = $("#variantDetail");
  if (state.selectedVariant == null) { detail.hidden = true; return; }
  const variant = state.variants[state.selectedVariant];
  detail.hidden = false;
  detail.innerHTML = `<div class="variant-detail-header"><span>${escapeHTML(variant.sku_id || variant.variant_id || "选中 SKU")}</span><span>${escapeHTML(formatValue(variant.options || {}))}</span></div><div class="variant-detail-grid">${Object.entries(variant).filter(([key]) => !["sku_id", "variant_id", "options", "media_refs"].includes(key)).slice(0, 6).map(([key, value]) => `<div class="variant-detail-item"><span>${escapeHTML(key)}</span><strong>${escapeHTML(formatValue(value))}</strong></div>`).join("")}</div>`;
}

async function runSearch(event) {
  event.preventDefault();
  const query = $("#searchInput").value.trim();
  if (!query) return;
  const resultBox = $("#searchResults");
  resultBox.hidden = false;
  resultBox.innerHTML = `<p class="empty-state">正在检索…</p>`;
  try {
    const results = await getJSON(`/search?q=${encodeURIComponent(query)}&product_id=${encodeURIComponent(state.productId)}&limit=6`);
    resultBox.innerHTML = `<h3>检索结果 <span class="count-badge">${results.length}</span></h3>${results.length ? results.map((result) => `<article class="search-result"><div class="search-result-header"><span>${escapeHTML(result.path || result.source_id)}</span><small>${escapeHTML(result.source_status || "未知来源")}</small></div><p>${escapeHTML(result.snippet || "没有摘要")}</p></article>`).join("") : `<div class="empty-state">没有匹配结果。可以检查索引是否已重建，或换一个更具体的关键词。</div>`}`;
  } catch (error) { resultBox.innerHTML = `<div class="empty-state">检索失败：${escapeHTML(error.message)}</div>`; }
}

async function loadProduct(productId) {
  state.productId = productId;
  state.selectedVariant = null;
  state.selectedIssueId = null;
  $("#workspace").hidden = true;
  $("#loadingState").hidden = false;
  $("#appError").hidden = true;
  try {
    const [product, quality, sources, variants, review, evidence] = await Promise.all([getJSON(`/products/${encodeURIComponent(productId)}`), getJSON(`/products/${encodeURIComponent(productId)}/quality`), getJSON(`/products/${encodeURIComponent(productId)}/sources`), getJSON(`/products/${encodeURIComponent(productId)}/variants`), getJSON(`/products/${encodeURIComponent(productId)}/review`), getJSON(`/products/${encodeURIComponent(productId)}/evidence`)]);
    Object.assign(state, { product, quality, sources, variants, review, evidence, issueFilter: "all", reviewStatusFilter: "all", sourceFilter: "all" });
    renderProductList(); renderProductSelect(); renderHero(); renderMetrics(); renderIssues(); renderChecks(); renderClaims(); renderSources(); renderVariants(); renderIssueDetail(); renderProposals();
    $("#sourceFilter").value = "all";
    $("#searchResults").hidden = true;
    $("#searchInput").value = "";
    $("#loadingState").hidden = true;
    $("#workspace").hidden = false;
  } catch (error) {
    $("#loadingState").hidden = true;
    $("#appError").textContent = `无法读取产品数据：${error.message}`;
    $("#appError").hidden = false;
  }
}

async function init() {
  try {
    const ids = await getJSON("/products");
    state.products = ids.map((id) => ({ id, name: id }));
    const products = await Promise.all(ids.map(async (id) => { try { const product = await getJSON(`/products/${encodeURIComponent(id)}`); return { id, name: product.product_name || id }; } catch { return { id, name: id }; } }));
    state.products = products;
    renderProductList();
    if (!ids.length) { $("#loadingState").innerHTML = `<div class="empty-state"><strong>还没有产品</strong><span>先运行 scripts/new_product.py 创建一个产品。</span></div>`; return; }
    const selected = new URLSearchParams(location.search).get("product");
    await loadProduct(ids.includes(selected) ? selected : ids[0]);
  } catch (error) {
    $("#loadingState").hidden = true;
    $("#appError").textContent = `无法连接本地 API：${error.message}`;
    $("#appError").hidden = false;
  }
}

$("#productSelect").addEventListener("change", (event) => loadProduct(event.target.value));
$("#reloadButton").addEventListener("click", () => loadProduct(state.productId));
$("#focusIssuesButton").addEventListener("click", () => $("#issues").scrollIntoView({ behavior: "smooth", block: "start" }));
$("#searchForm").addEventListener("submit", runSearch);
$("#issueFilters").addEventListener("click", (event) => { const filter = event.target.closest("[data-filter]"); if (!filter) return; state.issueFilter = filter.dataset.filter; renderIssues(); });
$("#reviewStatusFilter").addEventListener("change", (event) => { state.reviewStatusFilter = event.target.value; renderIssues(); });
$("#sourceFilter").addEventListener("change", (event) => { state.sourceFilter = event.target.value; renderSources(); });
$("#globalSearch").addEventListener("input", (event) => { const query = event.target.value.trim().toLowerCase(); document.querySelectorAll("#productList .product-item").forEach((item) => { item.hidden = query && !item.textContent.toLowerCase().includes(query); }); });

init();
