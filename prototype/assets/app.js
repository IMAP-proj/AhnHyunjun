const DATA_URL = "../data/processed/analysis_results.json";

const riskClass = {
  HIGH: "high",
  MEDIUM: "medium",
  LOW: "low",
};

const categoryClass = {
  "계약리스크": "contract",
  "수주기회": "opp",
  "매출기회": "revenue",
  "보안리스크": "security",
  "운영리스크": "ops",
  "재무리스크": "revenue",
  "일정리스크": "medium",
  "일반업무": "general",
};

function qs(selector, root = document) {
  return root.querySelector(selector);
}

function qsa(selector, root = document) {
  return Array.from(root.querySelectorAll(selector));
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function sourceLabel(value) {
  return {
    mail_subject: "메일 제목",
    mail_body: "메일 본문",
    pdf_text: "PDF 본문",
  }[value] || value || "-";
}

function setText(selector, value, root = document) {
  const node = qs(selector, root);
  if (node) node.textContent = value ?? "-";
}

async function loadResults() {
  const response = await fetch(DATA_URL, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`데이터 파일을 읽지 못했습니다: ${response.status}`);
  }
  return response.json();
}

function showDataError(error) {
  const target = qs("[data-error-target]");
  if (!target) return;
  target.innerHTML = `
    <div class="empty-state">
      <strong>분석 결과 데이터를 불러오지 못했습니다.</strong>
      <span>${escapeHtml(error.message)}</span>
      <span>먼저 <code>.venv/bin/python scripts/collect_gmail_mails.py --analyze</code> 또는 <code>.venv/bin/python scripts/analyze_mail_documents.py</code>를 실행해 결과 JSON을 생성하세요.</span>
      <span>그 다음 <code>python3 -m http.server 8000</code> 실행 후 브라우저에서 접속하세요.</span>
    </div>
  `;
}

function badge(text, variant) {
  return `<span class="badge ${variant}">${escapeHtml(text)}</span>`;
}

function keywordChips(keywords, limit = 4) {
  return (keywords || [])
    .slice(0, limit)
    .map((item) => `<span class="keyword-chip">${escapeHtml(item.term || item.keyword)}<small>${item.count ?? ""}</small></span>`)
    .join("");
}

function renderInbox(payload) {
  const { summary, method, items } = payload;
  setText("#mailCount", summary.mail_count);
  setText("#pdfCount", summary.pdf_count);
  setText("#chunkCount", summary.chunk_count);
  setText("#highCount", summary.high_count);
  setText("#analysisBaseDate", payload.analysis_base_date);
  setText("#resultCount", `${items.length}건 표시`);

  const methodSteps = qs("#methodSteps");
  if (methodSteps) {
    methodSteps.innerHTML = method.steps.map((step) => `<span>${escapeHtml(step)}</span>`).join("");
  }

  const tbody = qs("#mailRows");
  if (!tbody) return;
  tbody.innerHTML = items
    .map((item) => {
      const levelClass = riskClass[item.risk_level] || "low";
      const bizClass = categoryClass[item.business_category] || "general";
      return `
        <tr data-search="${escapeHtml(`${item.subject} ${item.sender} ${item.business_category} ${item.document_type} ${item.insight_summary}`.toLowerCase())}">
          <td>${badge(item.risk_level, levelClass)}</td>
          <td><span class="score ${levelClass}">${escapeHtml(item.priority_score)}</span></td>
          <td>${badge(item.business_category, bizClass)}</td>
          <td>
            <div class="subject">
              <span class="material-symbols-outlined">mail</span>
              <div>
                <strong>${escapeHtml(item.subject)}</strong>
                <span>${escapeHtml(item.sender)}</span>
              </div>
            </div>
          </td>
          <td class="nowrap">${escapeHtml(item.document_type)}</td>
          <td class="nowrap"><strong>${escapeHtml(item.deadline_label)}</strong>${item.deadline ? `<br>${escapeHtml(item.deadline)}` : ""}</td>
          <td><span class="source-pill">${escapeHtml(item.detection_source)}</span></td>
          <td class="insight">${escapeHtml(item.insight_summary)}</td>
          <td class="action-cell">
            <strong>${escapeHtml(item.recommended_action)}</strong>
            <a class="action-link" href="./MailDetail.html?id=${encodeURIComponent(item.mail_id)}">상세보기</a>
          </td>
        </tr>
      `;
    })
    .join("");

  const search = qs("#mailSearch");
  if (search) {
    search.addEventListener("input", () => {
      const keyword = search.value.trim().toLowerCase();
      qsa("#mailRows tr").forEach((row) => {
        row.hidden = keyword && !row.dataset.search.includes(keyword);
      });
    });
  }

  const runButton = qs("#runAnalysis");
  if (runButton) {
    runButton.addEventListener("click", () => {
      const status = qs("#runStatus");
      if (status) {
        status.textContent = "정적 프로토타입입니다. 실제 수집은 터미널에서 scripts/collect_gmail_mails.py --analyze 실행 후 새로고침하세요.";
      }
    });
  }
}

function infoRows(rows) {
  if (!rows || rows.length === 0) {
    return `<tr><td colspan="3">이 메일에서는 Regex로 구조화할 날짜, 금액, 연락처, 문서번호가 발견되지 않았습니다.</td></tr>`;
  }
  return rows
    .map(
      (row) => `
        <tr>
          <th>${escapeHtml(row.label)}</th>
          <td>${escapeHtml(row.value)}</td>
          <td>${escapeHtml(row.source)}</td>
        </tr>
      `,
    )
    .join("");
}

function evidenceRows(rows) {
  if (!rows || rows.length === 0) {
    return `<tr><td colspan="7">탐지된 키워드 근거가 없습니다.</td></tr>`;
  }
  return rows
    .map((row) => {
      const levelClass = riskClass[row.severity] || "low";
      const scoringText = row.capped ? "상한 제외" : "점수 반영";
      const scoringClass = row.capped ? "general" : "opp";
      return `
        <tr>
          <td>${escapeHtml(row.keyword)}</td>
          <td>${badge(row.severity, levelClass)}</td>
          <td>+${escapeHtml(row.weight)}</td>
          <td>${badge(scoringText, scoringClass)}</td>
          <td>${escapeHtml(sourceLabel(row.source_type))}</td>
          <td>${escapeHtml(row.location)}</td>
          <td>${highlightKeywords(row.context, [row.keyword])}</td>
        </tr>
      `;
    })
    .join("");
}

function scoreBreakdownRows(breakdown) {
  if (!breakdown) {
    return `<tr><td colspan="2">점수 산식 정보가 없습니다.</td></tr>`;
  }
  const rows = [
    ["문서 유형 보너스", breakdown.document_type_bonus],
    ["마감 점수", breakdown.deadline_score],
    ["키워드 원점수", breakdown.keyword_raw_score],
    ["키워드 반영 점수", breakdown.keyword_score],
    ["키워드 상한 조정", breakdown.keyword_cap_adjustment],
    ["업무분류 보너스", breakdown.business_category_bonus],
    ["탐지 출처 보너스", breakdown.source_bonus],
    ["PDF 첨부 보너스", breakdown.attachment_bonus],
    ["PDF 내부 리스크 보너스", breakdown.pdf_internal_risk_bonus],
    ["최종 상한 조정", breakdown.final_cap_adjustment],
  ];

  return rows
    .filter(([, value]) => value !== undefined && value !== null && value !== 0)
    .map(
      ([label, value]) => `
        <tr>
          <th>${escapeHtml(label)}</th>
          <td>${Number(value) > 0 ? "+" : ""}${escapeHtml(value)}</td>
        </tr>
      `,
    )
    .join("");
}

function chunkCards(chunks) {
  if (!chunks || chunks.length === 0) {
    return `<div class="empty-state"><strong>청크 데이터가 없습니다.</strong></div>`;
  }
  return chunks
    .slice(0, 6)
    .map(
      (chunk) => `
        <article class="chunk-card">
          <div class="chunk-card-head">
            <strong>${escapeHtml(chunk.chunk_id)}</strong>
            <span>${escapeHtml(sourceLabel(chunk.source_type))}${chunk.page ? ` ${chunk.page}p` : ""}</span>
          </div>
          <p>${escapeHtml(chunk.clean_text)}</p>
          <div class="keyword-row">${keywordChips(chunk.top_terms, 5)}</div>
        </article>
      `,
    )
    .join("");
}

function keywordBars(keywords) {
  if (!keywords || keywords.length === 0) {
    return `<div class="empty-state"><strong>빈도 분석 결과가 없습니다.</strong></div>`;
  }
  const max = Math.max(...keywords.map((item) => item.count || 0), 1);
  return keywords
    .slice(0, 8)
    .map((item, index) => {
      const width = Math.max(12, Math.round(((item.count || 0) / max) * 100));
      return `
        <div class="keyword-bar">
          <span>${index + 1}</span>
          <strong>${escapeHtml(item.term)}</strong>
          <div class="bar-track"><div class="bar-fill" style="width: ${width}%"></div></div>
          <em>${escapeHtml(item.count)}</em>
        </div>
      `;
    })
    .join("");
}

function highlightKeywords(text, keywords) {
  let escaped = escapeHtml(text);
  (keywords || []).forEach((keyword) => {
    if (!keyword) return;
    const safe = escapeHtml(keyword);
    escaped = escaped.replaceAll(safe, `<mark>${safe}</mark>`);
  });
  return escaped;
}

function renderDetail(payload) {
  const params = new URLSearchParams(window.location.search);
  const requestedId = params.get("id");
  const item = payload.items.find((row) => row.mail_id === requestedId) || payload.items[0];
  if (!item) return;

  const levelClass = riskClass[item.risk_level] || "low";
  const bizClass = categoryClass[item.business_category] || "general";
  const keywords = item.evidence.map((row) => row.keyword);

  setText("#detailSubject", item.subject);
  setText("#detailSender", item.sender);
  setText("#detailReceived", item.received_at);
  setText("#detailAttachment", item.attachment_name);
  setText("#detailRisk", item.risk_level);
  setText("#detailScore", `${item.priority_score} / 100`);
  setText("#detailRawScore", item.raw_score ? `${item.raw_score}점` : "-");
  setText("#detailDocType", item.document_type);
  setText("#detailDeadline", item.deadline_label);
  setText("#detailSource", item.detection_source);
  setText("#rawLength", item.preprocess_summary.raw_length);
  setText("#cleanLength", item.preprocess_summary.clean_length);
  setText("#tokenCount", item.preprocess_summary.token_count);
  setText("#chunkCountDetail", item.preprocess_summary.chunk_count);
  setText("#insightSummary", item.insight_summary);
  setText("#recommendedAction", item.recommended_action);
  setText("#baseDateDetail", payload.analysis_base_date);

  const riskCard = qs("#riskCard");
  if (riskCard) {
    riskCard.classList.remove("high", "medium", "low");
    riskCard.classList.add(levelClass);
  }
  const riskValue = qs("#detailRisk");
  if (riskValue) {
    riskValue.className = `value ${levelClass}-text`;
  }
  const categoryNode = qs("#detailCategory");
  if (categoryNode) {
    categoryNode.innerHTML = badge(item.business_category, bizClass);
  }

  qs("#businessRows").innerHTML = infoRows(item.business_info);
  qs("#evidenceRows").innerHTML = evidenceRows(item.evidence);
  qs("#scoreBreakdownRows").innerHTML = scoreBreakdownRows(item.score_breakdown);
  qs("#chunkList").innerHTML = chunkCards(item.chunks);
  qs("#keywordBars").innerHTML = keywordBars(item.top_keywords);
  qs("#originalPreview").innerHTML = highlightKeywords(item.original_preview, keywords);

  const methodSteps = qs("#detailMethodSteps");
  if (methodSteps) {
    methodSteps.innerHTML = payload.method.steps.map((step) => `<span>${escapeHtml(step)}</span>`).join("");
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  try {
    const payload = await loadResults();
    const page = document.body.dataset.page;
    if (page === "inbox") renderInbox(payload);
    if (page === "detail") renderDetail(payload);
  } catch (error) {
    showDataError(error);
  }
});
