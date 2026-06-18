let currentSession = "";
let currentSuggestions = [];

const form = document.querySelector("#analyze-form");
const candidateButton = document.querySelector("#candidate-button");
const candidateList = document.querySelector("#candidate-list");
const promptOutput = document.querySelector("#prompt-output");
const coverLetterPromptOutput = document.querySelector("#cover-letter-prompt-output");
const summary = document.querySelector("#analysis-summary");
const copyPrompt = document.querySelector("#copy-prompt");
const copyCoverLetterPrompt = document.querySelector("#copy-cover-letter-prompt");
const aiJson = document.querySelector("#ai-json");
const normalizeButton = document.querySelector("#normalize-button");
const parseStatus = document.querySelector("#parse-status");
const suggestionsBox = document.querySelector("#suggestions");
const generateButton = document.querySelector("#generate-button");
const generateStatus = document.querySelector("#generate-status");
const downloads = document.querySelector("#downloads");
const authorList = document.querySelector("#author-list");
const addAuthorButton = document.querySelector("#add-author-button");
const affiliationsInput = document.querySelector("#affiliations-input");
const signoffAuthorInput = document.querySelector("#signoff-author-input");
const signoffContactInput = document.querySelector("#signoff-contact-input");
const authorInfoJson = document.querySelector("#author-info-json");
const authorAutofillStatus = document.querySelector("#author-autofill-status");
const submissionTab = document.querySelector("#submission-tab");
const journalSelectionTab = document.querySelector("#journal-selection-tab");
const submissionView = document.querySelector("#submission-view");
const journalSelectionView = document.querySelector("#journal-selection-view");
const selectionForm = document.querySelector("#selection-form");
const selectionProjectId = document.querySelector("#selection-project-id");
const selectionEnglishTitle = document.querySelector("#selection-english-title");
const selectionScoreRequirement = document.querySelector("#selection-score-requirement");
const selectionPreviousSubmissions = document.querySelector("#selection-previous-submissions");
const selectionAssets = document.querySelector("#selection-assets");
const selectionPromptUpload = document.querySelector("#selection-prompt-upload");
const selectionPoolUpload = document.querySelector("#selection-pool-upload");
const uploadSelectionMaterials = document.querySelector("#upload-selection-materials");
const selectionMaterialStatus = document.querySelector("#selection-material-status");
const selectionTaskOutput = document.querySelector("#selection-task-output");
const selectionPrepareStatus = document.querySelector("#selection-prepare-status");
const selectionAssetPaths = document.querySelector("#selection-asset-paths");
const copySelectionTask = document.querySelector("#copy-selection-task");
const selectionResultInput = document.querySelector("#selection-result-input");
const saveSelectionResult = document.querySelector("#save-selection-result");
const selectionResultStatus = document.querySelector("#selection-result-status");
const selectionSavedResult = document.querySelector("#selection-saved-result");
const selectionManualMode = document.querySelector("#selection-manual-mode");
const selectionApiMode = document.querySelector("#selection-api-mode");
const selectionManualPanel = document.querySelector("#selection-manual-panel");
const selectionApiPanel = document.querySelector("#selection-api-panel");
const selectionManualResultPanel = document.querySelector("#selection-manual-result-panel");
const selectionApiKey = document.querySelector("#selection-api-key");
const selectionApiModel = document.querySelector("#selection-api-model");
const runSelectionApi = document.querySelector("#run-selection-api");
const selectionApiStatus = document.querySelector("#selection-api-status");
const selectionResultDownloads = document.querySelector("#selection-result-downloads");
const selectionHistory = document.querySelector("#selection-history");
const refreshSelectionHistory = document.querySelector("#refresh-selection-history");
let authorCounter = 0;
let currentSelectionSession = "";
let currentSelectionMaterials = [];
let currentSelectionMode = "manual";
let currentSelectionHistory = [];

addAuthorButton.addEventListener("click", () => {
  addAuthorCard();
});

addAuthorCard();
loadSelectionMaterials();
loadSelectionHistory();

submissionTab.addEventListener("click", () => {
  setActiveView("submission");
});

journalSelectionTab.addEventListener("click", () => {
  setActiveView("journal-selection");
  loadSelectionMaterials();
  loadSelectionHistory();
});

selectionManualMode.addEventListener("click", () => {
  setSelectionMode("manual");
});

selectionApiMode.addEventListener("click", () => {
  setSelectionMode("api");
});

refreshSelectionHistory.addEventListener("click", () => {
  loadSelectionHistory();
});

uploadSelectionMaterials.addEventListener("click", async () => {
  const formData = new FormData();
  if (selectionPromptUpload.files[0]) {
    formData.append("prompt_docx", selectionPromptUpload.files[0]);
  }
  if (selectionPoolUpload.files[0]) {
    formData.append("journal_pool_xlsx", selectionPoolUpload.files[0]);
  }
  if (!formData.has("prompt_docx") && !formData.has("journal_pool_xlsx")) {
    selectionMaterialStatus.textContent = "请选择至少一个材料文件。";
    return;
  }
  selectionMaterialStatus.textContent = "上传解析中...";
  const response = await fetch("/api/journal-selection/materials", {
    method: "POST",
    body: formData,
  });
  const data = await response.json();
  if (!response.ok) {
    selectionMaterialStatus.textContent = data.error || "上传失败。";
    return;
  }
  currentSelectionMaterials = data.materials || [];
  renderMaterials(selectionAssets, currentSelectionMaterials, false);
  renderMaterials(selectionAssetPaths, currentSelectionMaterials, true);
  selectionMaterialStatus.textContent = "已上传并解析。";
  selectionPromptUpload.value = "";
  selectionPoolUpload.value = "";
});

candidateButton.addEventListener("click", async () => {
  const journal = document.querySelector("#journal").value.trim();
  candidateList.innerHTML = "";
  const response = await fetch(`/api/guideline-candidates?journal=${encodeURIComponent(journal)}`);
  const data = await response.json();
  data.candidates.forEach((item) => {
    const node = document.createElement("div");
    node.className = "candidate-item";
    node.innerHTML = `<a href="${escapeAttr(item.url)}" target="_blank" rel="noreferrer">${escapeHtml(item.label)}</a><div class="muted">${escapeHtml(item.note)}</div>`;
    candidateList.appendChild(node);
  });
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  promptOutput.value = "";
  coverLetterPromptOutput.value = "";
  summary.innerHTML = "";
  downloads.innerHTML = "";
  authorInfoJson.value = JSON.stringify(collectAuthorInfo());
  const response = await fetch("/api/analyze", {
    method: "POST",
    body: new FormData(form),
  });
  const data = await response.json();
  if (!response.ok) {
    promptOutput.value = data.error || "分析失败。";
    return;
  }
  currentSession = data.session_id;
  promptOutput.value = data.prompt;
  coverLetterPromptOutput.value = data.cover_letter_prompt || "";
  populateAuthorInfo(data.author_info || data.extracted_author_info || {}, data.author_info_source || "none");
  renderSummary(data.analysis, data.guideline_error);
});

copyPrompt.addEventListener("click", async () => {
  await navigator.clipboard.writeText(promptOutput.value);
  copyPrompt.textContent = "已复制";
  setTimeout(() => {
    copyPrompt.textContent = "复制提示词";
  }, 1200);
});

copyCoverLetterPrompt.addEventListener("click", async () => {
  await navigator.clipboard.writeText(coverLetterPromptOutput.value);
  copyCoverLetterPrompt.textContent = "已复制";
  setTimeout(() => {
    copyCoverLetterPrompt.textContent = "复制 Cover letter 提示词";
  }, 1200);
});

normalizeButton.addEventListener("click", async () => {
  parseStatus.textContent = "解析中...";
  suggestionsBox.innerHTML = "";
  const response = await fetch("/api/normalize-suggestions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_json: aiJson.value }),
  });
  const data = await response.json();
  if (!response.ok) {
    parseStatus.textContent = data.error || "解析失败。";
    return;
  }
  currentSuggestions = data.suggestions;
  parseStatus.textContent = `已解析 ${currentSuggestions.length} 条建议。`;
  renderSuggestions(currentSuggestions);
});

generateButton.addEventListener("click", async () => {
  if (!currentSession) {
    generateStatus.textContent = "请先上传并分析稿件。";
    return;
  }
  const selected = [...document.querySelectorAll(".apply-checkbox:checked")].map((item) => item.value);
  generateStatus.textContent = "生成中...";
  downloads.innerHTML = "";
  const response = await fetch("/api/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: currentSession,
      suggestions: currentSuggestions,
      selected_ids: selected,
    }),
  });
  const data = await response.json();
  if (!response.ok) {
    generateStatus.textContent = data.error || "生成失败。";
    return;
  }
  generateStatus.textContent = "已生成。";
  downloads.innerHTML = `
    <div class="download-item"><a href="${data.downloads.clean}">下载 clean 版 DOCX</a><div class="muted">无批注、无修订痕迹，仅包含已勾选的安全修改。</div></div>
    <div class="download-item"><a href="${data.downloads.review}">下载修订批注版 DOCX</a><div class="muted">包含真实 Word 修订和中文批注；受保护内容只批注。</div></div>
  `;
});

selectionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  selectionPrepareStatus.textContent = "生成中...";
  selectionTaskOutput.value = "";
  selectionAssetPaths.innerHTML = "";
  selectionResultDownloads.innerHTML = "";
  selectionSavedResult.hidden = true;
  const response = await fetch("/api/journal-selection/prepare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      project_id: selectionProjectId.value,
      english_title: selectionEnglishTitle.value,
      score_requirement: selectionScoreRequirement.value,
      previous_submissions: selectionPreviousSubmissions.value,
    }),
  });
  const data = await response.json();
  if (!response.ok) {
    selectionPrepareStatus.textContent = data.error || "生成失败。";
    return;
  }
  currentSelectionSession = data.session_id;
  currentSelectionMaterials = data.materials || [];
  selectionTaskOutput.value = data.task_text || "";
  renderMaterials(selectionAssets, currentSelectionMaterials, false);
  renderMaterials(selectionAssetPaths, currentSelectionMaterials, true);
  selectionPrepareStatus.textContent = "已生成。";
  loadSelectionHistory();
  if (currentSelectionMode === "api") {
    selectionApiStatus.textContent = "任务包已准备，可以调用 API。";
  }
});

copySelectionTask.addEventListener("click", async () => {
  await navigator.clipboard.writeText(selectionTaskOutput.value);
  copySelectionTask.textContent = "已复制";
  setTimeout(() => {
    copySelectionTask.textContent = "复制任务文本";
  }, 1200);
});

saveSelectionResult.addEventListener("click", async () => {
  if (!currentSelectionSession) {
    selectionResultStatus.textContent = "请先生成选刊任务包。";
    return;
  }
  selectionResultStatus.textContent = "保存中...";
  const response = await fetch("/api/journal-selection/save-result", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: currentSelectionSession,
      result_text: selectionResultInput.value,
    }),
  });
  const data = await response.json();
  if (!response.ok) {
    selectionResultStatus.textContent = data.error || "保存失败。";
    return;
  }
  selectionResultStatus.textContent = "已生成 Word 和 Excel。";
  selectionSavedResult.textContent = data.result_text || "";
  selectionSavedResult.hidden = false;
  renderSelectionDownloads(data.downloads);
  loadSelectionHistory();
});

runSelectionApi.addEventListener("click", async () => {
  if (!currentSelectionSession) {
    selectionApiStatus.textContent = "请先生成选刊任务包。";
    return;
  }
  selectionApiStatus.textContent = "API 调用中...";
  selectionResultStatus.textContent = "";
  selectionResultDownloads.innerHTML = "";
  const response = await fetch("/api/journal-selection/run-api", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: currentSelectionSession,
      api_key: selectionApiKey.value,
      model: selectionApiModel.value,
    }),
  });
  const data = await response.json();
  if (!response.ok) {
    selectionApiStatus.textContent = data.error || "API 调用失败。";
    return;
  }
  selectionApiStatus.textContent = data.openai_response_id ? `已完成：${data.openai_response_id}` : "已完成。";
  selectionResultInput.value = data.result_text || "";
  selectionSavedResult.textContent = data.result_text || "";
  selectionSavedResult.hidden = false;
  selectionResultStatus.textContent = "API 结果已生成 Word 和 Excel。";
  renderSelectionDownloads(data.downloads);
  loadSelectionHistory();
});

function setActiveView(view) {
  const isJournalSelection = view === "journal-selection";
  submissionView.hidden = isJournalSelection;
  journalSelectionView.hidden = !isJournalSelection;
  submissionTab.classList.toggle("active", !isJournalSelection);
  journalSelectionTab.classList.toggle("active", isJournalSelection);
  submissionTab.setAttribute("aria-pressed", String(!isJournalSelection));
  journalSelectionTab.setAttribute("aria-pressed", String(isJournalSelection));
}

function setSelectionMode(mode) {
  currentSelectionMode = mode;
  const isApi = mode === "api";
  selectionManualMode.classList.toggle("active", !isApi);
  selectionApiMode.classList.toggle("active", isApi);
  selectionManualMode.setAttribute("aria-pressed", String(!isApi));
  selectionApiMode.setAttribute("aria-pressed", String(isApi));
  selectionManualPanel.hidden = isApi;
  selectionApiPanel.hidden = !isApi;
  selectionManualResultPanel.hidden = isApi;
  saveSelectionResult.hidden = isApi;
  selectionResultStatus.textContent = "";
  selectionApiStatus.textContent = "";
}

async function loadSelectionMaterials() {
  const response = await fetch("/api/journal-selection/materials");
  const data = await response.json();
  currentSelectionMaterials = data.materials || [];
  renderMaterials(selectionAssets, currentSelectionMaterials, false);
  if (!currentSelectionSession) {
    renderMaterials(selectionAssetPaths, currentSelectionMaterials, true);
  }
}

async function loadSelectionHistory() {
  if (!selectionHistory) return;
  const response = await fetch("/api/journal-selection/history");
  const data = await response.json();
  currentSelectionHistory = data.items || [];
  renderSelectionHistory(currentSelectionHistory);
}

function renderSelectionHistory(items) {
  if (!selectionHistory) return;
  if (!items.length) {
    selectionHistory.innerHTML = `<div class="muted">暂无历史任务。生成选刊任务包后会显示在这里。</div>`;
    return;
  }
  selectionHistory.innerHTML = items
    .map((item) => {
      const sessionId = item.session_id || "";
      const title = `${item.project_id || "未编号"} · ${item.english_title || "未填写英文题目"}`;
      const state = item.result_text ? `已生成文档${item.result_mode ? ` · ${item.result_mode}` : ""}` : "仅任务文本";
      const downloads = item.downloads || {};
      const downloadButtons = [
        downloads.result_docx ? `<a class="download-button small" href="${escapeAttr(downloads.result_docx)}" download>下载 Word</a>` : "",
        downloads.result_xlsx ? `<a class="download-button small" href="${escapeAttr(downloads.result_xlsx)}" download>下载 Excel</a>` : "",
      ].join("");
      const resultButton = item.result_text
        ? `<button type="button" class="history-result" data-session-id="${escapeAttr(sessionId)}">查看结果</button>`
        : "";
      return `
        <div class="history-item">
          <div class="history-main">
            <strong>${escapeHtml(title)}</strong>
            <div class="muted">${escapeHtml(formatHistoryTime(item.updated_at || item.created_at))} · ${escapeHtml(item.score_requirement || "")} · ${escapeHtml(state)}</div>
          </div>
          <div class="history-actions">
            <button type="button" class="history-restore" data-session-id="${escapeAttr(sessionId)}">恢复任务</button>
            ${resultButton}
            ${downloadButtons}
          </div>
        </div>
      `;
    })
    .join("");
  selectionHistory.querySelectorAll(".history-restore").forEach((button) => {
    button.addEventListener("click", () => restoreSelectionHistory(button.dataset.sessionId || "", false));
  });
  selectionHistory.querySelectorAll(".history-result").forEach((button) => {
    button.addEventListener("click", () => restoreSelectionHistory(button.dataset.sessionId || "", true));
  });
}

function restoreSelectionHistory(sessionId, showResult) {
  const item = currentSelectionHistory.find((record) => record.session_id === sessionId);
  if (!item) return;
  currentSelectionSession = item.session_id || "";
  selectionProjectId.value = item.project_id || "";
  selectionEnglishTitle.value = item.english_title || "";
  selectionScoreRequirement.value = item.score_requirement || "";
  selectionPreviousSubmissions.value = item.previous_submissions || "";
  selectionTaskOutput.value = item.task_text || "";
  currentSelectionMaterials = item.materials || [];
  renderMaterials(selectionAssets, currentSelectionMaterials, false);
  renderMaterials(selectionAssetPaths, currentSelectionMaterials, true);
  selectionPrepareStatus.textContent = "已恢复历史任务。";
  selectionResultInput.value = item.result_text || "";
  selectionSavedResult.textContent = item.result_text || "";
  selectionSavedResult.hidden = !item.result_text;
  renderSelectionDownloads(item.downloads || {});
  if (showResult) {
    selectionResultStatus.textContent = item.result_text ? "已恢复历史结果。" : "该历史任务还没有结果。";
  } else {
    selectionResultStatus.textContent = item.result_text ? "历史任务已有文档，可直接下载或重新生成。" : "";
  }
}

function renderMaterials(container, materials, includeDetails) {
  if (!container) return;
  if (!materials.length) {
    container.innerHTML = `<div class="muted">未找到选刊材料。</div>`;
    return;
  }
  container.innerHTML = materials
    .map((item) => {
      const source = item.source === "uploaded" ? "后台上传" : "内置默认";
      const state = item.exists ? `${formatBytes(item.size)} · ${parseStateText(item)}` : "缺失";
      const sourceLine = `${source}${item.uploaded_at ? ` · ${escapeHtml(item.uploaded_at)}` : ""}`;
      const detail = includeDetails ? `<div class="muted">${escapeHtml(materialDetailText(item))}</div>` : "";
      const missingClass = item.exists && item.parse_status === "ok" ? "" : " asset-missing";
      return `
        <div class="asset-item${missingClass}">
          <strong>${escapeHtml(item.label)}：${escapeHtml(item.filename)}</strong>
          <span class="muted">${escapeHtml(state)}</span>
          <div class="muted">${sourceLine}</div>
          ${detail}
        </div>
      `;
    })
    .join("");
}

function parseStateText(item) {
  if (item.parse_status === "ok") return "解析正常";
  if (item.parse_status === "error") return `解析失败：${item.parse_error || "未知错误"}`;
  return "未解析";
}

function materialDetailText(item) {
  if (item.id === "prompt_docx") {
    return `字数 ${item.chars || 0}；段落 ${item.paragraphs || 0}；表格 ${item.tables || 0}`;
  }
  const sheets = Array.isArray(item.sheets) ? item.sheets.map((sheet) => `${sheet.name}: ${sheet.rows}行`).join("；") : "";
  return `sheet ${item.sheet_count || 0}；总行数 ${item.total_rows || 0}${sheets ? `；${sheets}` : ""}`;
}

function formatBytes(size) {
  const value = Number(size || 0);
  if (value >= 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`;
  if (value >= 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${value} B`;
}

function renderSelectionDownloads(downloads) {
  if (!selectionResultDownloads) return;
  if (!downloads || (!downloads.result_docx && !downloads.result_xlsx)) {
    selectionResultDownloads.innerHTML = "";
    return;
  }
  const wordButton = downloads.result_docx ? `<a class="download-button" href="${escapeAttr(downloads.result_docx)}" download>下载 Word 文档</a>` : "";
  const excelButton = downloads.result_xlsx ? `<a class="download-button" href="${escapeAttr(downloads.result_xlsx)}" download>下载 Excel 表格</a>` : "";
  selectionResultDownloads.innerHTML = `
    <div class="download-item">
      <div class="inline-actions">${wordButton}${excelButton}</div>
      <div class="muted">Word 保留完整文字汇总；Excel 将宽表拆成独立 sheet，便于筛选、横向浏览和阅读长文本。</div>
    </div>
  `;
}

function formatHistoryTime(value) {
  if (!value) return "时间未记录";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function renderSummary(analysis, guidelineError) {
  const stats = analysis.stats || {};
  const cards = [
    ["段落", stats.paragraphs || 0],
    ["Word 表格", stats.tables || 0],
    ["嵌入图片", stats.embedded_images || 0],
    ["Title page", (analysis.title_page || []).length],
    ["Abstract", (analysis.abstract || []).length],
    ["Declarations", (analysis.declarations || []).length],
  ];
  summary.innerHTML = cards
    .map(([label, value]) => `<div class="summary-card"><strong>${value}</strong>${escapeHtml(label)}</div>`)
    .join("");
  if (guidelineError) {
    const node = document.createElement("div");
    node.className = "candidate-item";
    node.textContent = guidelineError;
    summary.appendChild(node);
  }
}

function renderSuggestions(items) {
  if (!items.length) {
    suggestionsBox.innerHTML = `<p class="muted">没有建议。</p>`;
    return;
  }
  const rows = items
    .map((item) => {
      const disabled = item.clean_applicable ? "" : "disabled";
      const tag = item.clean_applicable
        ? `<span class="tag tag-safe">可勾选写入 clean</span>`
        : item.protected
          ? `<span class="tag tag-blocked">只批注</span>`
          : `<span class="tag tag-comment">默认批注</span>`;
      return `
        <tr>
          <td>
            <label class="compact">
              <input class="apply-checkbox" type="checkbox" value="${escapeAttr(item.id)}" ${disabled} />
              应用
            </label>
          </td>
          <td><strong>${escapeHtml(item.id)}</strong><br />${tag}<br /><span class="muted">${escapeHtml(item.severity)}</span></td>
          <td>${escapeHtml(item.section)}<br /><span class="muted">${escapeHtml(item.location)}</span></td>
          <td>${escapeHtml(item.comment)}${item.policy_note ? `<br /><span class="muted">${escapeHtml(item.policy_note)}</span>` : ""}</td>
          <td>${escapeHtml(item.suggested_text || "")}</td>
        </tr>
      `;
    })
    .join("");
  suggestionsBox.innerHTML = `
    <table class="suggestion-table">
      <thead>
        <tr>
          <th>Clean</th>
          <th>ID</th>
          <th>位置</th>
          <th>批注</th>
          <th>建议文本</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}

function addAuthorCard(author = {}) {
  authorCounter += 1;
  const card = document.createElement("div");
  card.className = "author-card";
  card.dataset.authorId = String(authorCounter);
  card.innerHTML = `
    <div class="author-card-header">
      <span class="author-card-title">作者 ${authorCounter}</span>
      <button type="button" class="remove-author-button">删除</button>
    </div>
    <div class="author-row">
      <label>
        姓名
        <input class="author-name" type="text" value="${escapeAttr(author.name || "")}" placeholder="例如: Wei Zhang" />
      </label>
      <label>
        单位编号
        <input class="author-affiliations" type="text" value="${escapeAttr(author.affiliations || "")}" placeholder="例如: 1,2" />
      </label>
    </div>
    <div class="author-row">
      <label>
        邮箱
        <input class="author-email" type="email" value="${escapeAttr(author.email || "")}" placeholder="通讯作者建议填写" />
      </label>
      <label>
        ORCID
        <input class="author-orcid" type="text" value="${escapeAttr(author.orcid || "")}" placeholder="可选" />
      </label>
    </div>
    <div class="author-flags">
      <label><input class="author-equal-first" type="checkbox" ${author.equal_first ? "checked" : ""} />共同第一作者 #</label>
      <label><input class="author-corresponding" type="checkbox" ${author.corresponding ? "checked" : ""} />通讯作者 *</label>
      <label><input class="author-signoff" type="checkbox" ${author.signoff ? "checked" : ""} />Cover letter 落款</label>
    </div>
  `;
  card.querySelector(".remove-author-button").addEventListener("click", () => {
    card.remove();
    refreshAuthorTitles();
  });
  authorList.appendChild(card);
  refreshAuthorTitles();
}

function populateAuthorInfo(info, source) {
  if (!info || typeof info !== "object") {
    updateAuthorStatus("none");
    return;
  }
  const authors = Array.isArray(info.authors) ? info.authors : [];
  authorList.innerHTML = "";
  authorCounter = 0;
  authors.forEach((author) => addAuthorCard(author));
  if (!authors.length) {
    addAuthorCard();
  }
  affiliationsInput.value = info.affiliations_text || "";
  signoffAuthorInput.value = info.signoff_author || "";
  signoffContactInput.value = info.signoff_contact || "";
  updateAuthorStatus(source, authors.length);
}

function updateAuthorStatus(source, count = 0) {
  if (!authorAutofillStatus) return;
  if (source === "provided") {
    authorAutofillStatus.textContent = `已使用你填写的作者信息生成提示词，共 ${count} 位作者。`;
  } else if (source === "inferred") {
    authorAutofillStatus.textContent = `已从 title page 自动抽取 ${count} 位作者候选，请核对姓名、单位编号、# 共同第一作者、* 通讯作者和落款信息。`;
  } else {
    authorAutofillStatus.textContent = "未能从 title page 自动识别作者信息，请手动填写或核对原稿 title page。";
  }
}

function refreshAuthorTitles() {
  [...authorList.querySelectorAll(".author-card")].forEach((card, index) => {
    card.querySelector(".author-card-title").textContent = `作者 ${index + 1}`;
  });
}

function collectAuthorInfo() {
  const authors = [...authorList.querySelectorAll(".author-card")]
    .map((card, index) => ({
      order: index + 1,
      name: card.querySelector(".author-name").value.trim(),
      affiliations: card.querySelector(".author-affiliations").value.trim(),
      email: card.querySelector(".author-email").value.trim(),
      orcid: card.querySelector(".author-orcid").value.trim(),
      equal_first: card.querySelector(".author-equal-first").checked,
      corresponding: card.querySelector(".author-corresponding").checked,
      signoff: card.querySelector(".author-signoff").checked,
    }))
    .filter((author) => author.name || author.affiliations || author.email || author.orcid || author.equal_first || author.corresponding || author.signoff);
  return {
    authors,
    affiliations_text: affiliationsInput.value.trim(),
    signoff_author: signoffAuthorInput.value.trim(),
    signoff_contact: signoffContactInput.value.trim(),
  };
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function escapeAttr(value) {
  return escapeHtml(value).replaceAll("'", "&#39;");
}
