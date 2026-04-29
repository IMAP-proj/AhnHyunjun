#!/usr/bin/env python3
"""메일 샘플과 실제 PDF 파일을 텍스트 마이닝 방식으로 분석해 화면용 결과 파일을 만든다.

처리 흐름:
1. 메일 제목/본문/PDF 추출 텍스트를 하나의 분석 대상으로 모은다.
2. 정규화, 문장 분리, 청킹, 토큰화, 불용어 제거를 수행한다.
3. Regex와 키워드 규칙으로 문서 유형, 판단 근거, 우선순위 점수를 만든다.
4. HTML 화면에서 바로 읽을 수 있는 JSON/CSV 파일로 저장한다.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

# 입력 데이터, 분석 규칙, 결과 파일 경로
ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = ROOT / "data/raw/mail_samples.json"
RULE_PATH = ROOT / "data/config/키워드_점수_규칙.json"
PROCESSED_DIR = ROOT / "data/processed"
DOCS_PATH = PROCESSED_DIR / "processed_documents.json"
RESULTS_PATH = PROCESSED_DIR / "analysis_results.json"
CSV_PATH = PROCESSED_DIR / "analysis_results.csv"

# 텍스트 마이닝과 Regex 추출에 사용하는 기본 패턴
TOKEN_RE = re.compile(r"[가-힣A-Za-z0-9]+")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。])\s+|(?<=[다요임음됨함])\.\s*|\n+")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"0\d{1,2}-?\d{3,4}-?\d{4}|01[016789]-?\d{3,4}-?\d{4}")
MONEY_RE = re.compile(r"(?:[₩￦]\s*)?\d{1,3}(?:,\d{3})+(?:원|만원|억원)?|\d{1,3}(?:,\d{3})*(?:원|만원|억원)")
ISO_DATE_RE = re.compile(r"(?:19|20)\d{2}[-./]\d{1,2}[-./]\d{1,2}")
KOREAN_DATE_RE = re.compile(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일")
DOCNO_RE = re.compile(r"[A-Z]{2,6}-\d{4}-\d{3,6}[A-Z]?")

@dataclass
class SourceText:
    """메일 제목/본문/PDF 페이지처럼 출처가 다른 텍스트를 같은 단위로 다루기 위한 구조."""

    source_type: str
    label: str
    text: str
    page: int | None = None


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_path(path_value: str) -> Path:
    """JSON에 적힌 상대 경로와 절대 경로를 모두 실제 파일 경로로 변환한다."""

    path = Path(path_value)
    return path if path.is_absolute() else ROOT / path


def extract_pdf_text_pages(pdf_path: Path) -> list[dict[str, Any]]:
    """pypdf로 실제 PDF 파일에서 페이지별 텍스트를 추출한다."""

    try:
        from pypdf import PdfReader
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "PDF 파일 테스트에는 pypdf가 필요합니다. "
            "`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` 실행 후 "
            "`.venv/bin/python scripts/process_dummy_mails.py`로 다시 실행하세요."
        ) from exc

    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF 파일을 찾을 수 없습니다: {pdf_path}")

    reader = PdfReader(str(pdf_path))
    pages = []
    for index, page in enumerate(reader.pages, 1):
        pages.append({"page": index, "text": page.extract_text() or ""})
    return pages


def prepare_mail(mail: dict[str, Any]) -> dict[str, Any]:
    """실제 PDF 경로가 있는 첨부파일은 실행 시점에 텍스트를 추출해 분석용 구조로 바꾼다."""

    prepared = {**mail}
    attachments = []
    for attachment in mail.get("attachments", []):
        item = {**attachment}
        source_pdf_path = item.get("source_pdf_path")
        if source_pdf_path:
            pdf_path = resolve_path(source_pdf_path)
            text_pages = extract_pdf_text_pages(pdf_path)
            item["text_pages"] = text_pages
            item["page_count"] = len(text_pages)
            item["extraction_method"] = "pypdf"
            item["resolved_pdf_path"] = str(pdf_path)
        attachments.append(item)
    prepared["attachments"] = attachments
    return prepared


def normalize_text(text: str) -> str:
    """분석에 방해되는 특수문자와 공백을 정리한다."""

    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[^\w가-힣A-Za-z0-9@.,:/+\-%\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def tokenize(text: str, stopwords: set[str]) -> list[str]:
    """단어 단위로 나눈 뒤 숫자, 불용어, 의미 없는 한 글자 토큰을 제거한다."""

    tokens = TOKEN_RE.findall(text)
    cleaned: list[str] = []
    for token in tokens:
        value = token.strip()
        if not value:
            continue
        if value.isdigit():
            continue
        if value in stopwords:
            continue
        if len(value) == 1 and value.upper() not in {"A", "B"}:
            continue
        cleaned.append(value.upper() if value.isascii() else value)
    return cleaned


def split_sentences(text: str) -> list[str]:
    parts = [normalize_text(part) for part in SENTENCE_SPLIT_RE.split(text)]
    return [part for part in parts if part]


def chunk_text(source: SourceText, stopwords: set[str], max_chars: int = 180) -> list[dict[str, Any]]:
    """긴 텍스트를 화면에 보여주기 좋은 문장 묶음으로 나눈다."""

    sentences = split_sentences(source.text)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if not current:
            current = sentence
        elif len(current) + len(sentence) + 1 <= max_chars:
            current = f"{current} {sentence}"
        else:
            chunks.append(current)
            current = sentence
    if current:
        chunks.append(current)

    result = []
    for index, chunk in enumerate(chunks, 1):
        clean = normalize_text(chunk)
        tokens = tokenize(clean, stopwords)
        top_terms = Counter(tokens).most_common(5)
        result.append(
            {
                "chunk_id": f"{source.label}-{index:02d}",
                "source_type": source.source_type,
                "source_label": source.label,
                "page": source.page,
                "original_text": chunk,
                "clean_text": clean,
                "tokens": tokens,
                "token_count": len(tokens),
                "top_terms": [{"term": term, "count": count} for term, count in top_terms],
            }
        )
    return result


def source_texts(mail: dict[str, Any]) -> list[SourceText]:
    """메일 제목, 메일 본문, PDF 페이지 텍스트를 출처별 분석 단위로 변환한다."""

    sources = [
        SourceText("mail_subject", "메일 제목", mail["subject"]),
        SourceText("mail_body", "메일 본문", mail["body"]),
    ]
    for attachment in mail.get("attachments", []):
        for page in attachment.get("text_pages", []):
            sources.append(
                SourceText(
                    "pdf_text",
                    attachment["file_name"],
                    page["text"],
                    page=page.get("page"),
                )
            )
    return sources


def all_text(mail: dict[str, Any]) -> str:
    """문서 분류와 Regex 추출을 위해 메일/PDF 전체 텍스트를 합친다."""

    parts = [mail["subject"], mail["body"]]
    for attachment in mail.get("attachments", []):
        for page in attachment.get("text_pages", []):
            parts.append(page["text"])
    return "\n".join(parts)


def unique_preserve_order(values: list[str]) -> list[str]:
    """Regex 추출 결과의 중복을 제거하되 발견 순서는 유지한다."""

    seen = set()
    result = []
    for value in values:
        if value not in seen:
            result.append(value)
            seen.add(value)
    return result


def normalize_date_text(value: str) -> str:
    value = value.replace(".", "-").replace("/", "-")
    parts = value.split("-")
    if len(parts) == 3:
        return f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
    return value


def extract_info(text: str) -> dict[str, list[str]]:
    """날짜, 금액, 이메일, 전화번호, 문서번호처럼 구조화 가능한 정보를 추출한다."""

    korean_dates = [
        f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
        for year, month, day in KOREAN_DATE_RE.findall(text)
    ]
    iso_dates = [normalize_date_text(value) for value in ISO_DATE_RE.findall(text)]
    return {
        "emails": unique_preserve_order(EMAIL_RE.findall(text)),
        "phones": unique_preserve_order(PHONE_RE.findall(text)),
        "dates": unique_preserve_order(iso_dates + korean_dates),
        "money": unique_preserve_order(MONEY_RE.findall(text)),
        "document_numbers": unique_preserve_order(DOCNO_RE.findall(text)),
    }


def parse_date(value: str) -> date | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def find_date_context(text: str, value: str) -> str:
    """정규화된 날짜와 원문 날짜 표기가 달라도 주변 문맥을 찾는다."""

    candidates = [value]
    parsed = parse_date(value)
    if parsed:
        candidates.extend(
            [
                f"{parsed.year}년 {parsed.month}월 {parsed.day}일",
                f"{parsed.year}년 {parsed.month:02d}월 {parsed.day:02d}일",
                f"{parsed.year}.{parsed.month}.{parsed.day}",
                f"{parsed.year}/{parsed.month}/{parsed.day}",
            ]
        )

    for candidate in candidates:
        idx = text.find(candidate)
        if idx >= 0:
            return text[max(0, idx - 25) : idx + len(candidate) + 25]
    return ""


def choose_deadline(text: str, dates: list[str], base_date: date) -> str | None:
    """추출된 날짜 중 마감/제출/회신 문맥에 가까운 날짜를 마감일로 선택한다.

    이미 지난 날짜라도 지급 기한, 조치 기한처럼 명확한 마감 문맥이면
    D+로 표시하기 위해 후보에 포함한다.
    """

    candidates: list[tuple[int, str]] = []
    for value in dates:
        parsed = parse_date(value)
        if not parsed:
            continue
        context = find_date_context(text, value)
        has_deadline_context = any(key in context for key in ["마감", "제출", "회신", "기한", "검토", "조치", "지급"])
        if parsed < base_date and not has_deadline_context:
            continue

        diff = (parsed - base_date).days
        weight = 0
        if has_deadline_context:
            weight -= 10
        if any(key in context for key in ["작성일", "계약일", "공급 기간", "점검 기간", "발생 시각", "복구 시각", "확인 일자"]):
            weight += 15
        if diff < 0 and has_deadline_context:
            weight -= 20
        candidates.append((weight + max(diff, 0), value))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def d_day_label(deadline: str | None, base_date: date) -> str:
    if not deadline:
        return "없음"
    parsed = parse_date(deadline)
    if not parsed:
        return deadline
    diff = (parsed - base_date).days
    if diff == 0:
        return "D-Day"
    if diff > 0:
        return f"D-{diff}"
    return f"D+{abs(diff)}"


def keyword_in_text(keyword: str, text: str) -> bool:
    return keyword.lower() in text.lower()


def classify_document(text: str, rules: dict[str, Any]) -> dict[str, Any]:
    """문서 유형별 키워드 매칭 점수로 계약서/RFP/견적서 등을 분류한다."""

    scored = []
    for doc_type in rules["document_types"]:
        score = sum(1 for keyword in doc_type["keywords"] if keyword_in_text(keyword, text))
        scored.append((score, -doc_type["priority"], doc_type))
    scored.sort(reverse=True)
    best_score, _, best = scored[0]
    if best_score == 0:
        return {"name": "기타", "score_bonus": 0}
    return best


def detect_evidence(chunks: list[dict[str, Any]], rules: dict[str, Any]) -> list[dict[str, Any]]:
    """우선순위 판단에 사용된 키워드와 원문 위치를 판단 근거로 저장한다."""

    evidence: list[dict[str, Any]] = []
    for chunk in chunks:
        for rule in rules["keyword_rules"]:
            if keyword_in_text(rule["keyword"], chunk["clean_text"]):
                source = chunk["source_type"]
                if source == "pdf_text":
                    location = f"PDF {chunk.get('page')}p"
                elif source == "mail_subject":
                    location = "메일 제목"
                else:
                    location = "메일 본문"
                evidence.append(
                    {
                        "keyword": rule["keyword"],
                        "category": rule["category"],
                        "severity": rule["severity"],
                        "weight": rule["weight"],
                        "action": rule["action"],
                        "source_type": source,
                        "source_label": chunk["source_label"],
                        "location": location,
                        "context": chunk["original_text"],
                    }
                )
    return evidence


def summarize_detection_source(evidence: list[dict[str, Any]]) -> str:
    """목록 화면에서 보여줄 탐지 출처를 메일/PDF 단위로 요약한다."""

    has_mail = any(item["source_type"].startswith("mail_") for item in evidence)
    has_pdf = any(item["source_type"] == "pdf_text" for item in evidence)
    if has_mail and has_pdf:
        return "메일+PDF"
    if has_pdf:
        return "PDF"
    if has_mail:
        return "메일"
    return "미탐지"

def choose_business_category(document_type: str, evidence: list[dict[str, Any]], rules: dict[str, Any]) -> str:
    """문서 유형과 판단 근거를 합쳐 계약리스크, 수주기회 같은 업무분류를 정한다."""

    scores: dict[str, int] = defaultdict(int)
    for item in evidence:
        scores[item["category"]] += item["weight"]

    if document_type == "계약서":
        scores["계약리스크"] += 25
    elif document_type == "RFP":
        scores["수주기회"] += 25
    elif document_type == "견적서":
        scores["매출기회"] += 20
    elif document_type == "세금계산서":
        scores["재무리스크"] += 25
    elif document_type == "보안점검리포트":
        scores["보안리스크"] += 25
    elif document_type == "제안서":
        scores["수주기회"] += 20
    elif document_type == "장애보고":
        scores["운영리스크"] += 20
    elif document_type == "회의자료":
        scores["일반업무"] += 10

    if not scores:
        return "일반업무"

    priority = {name: index for index, name in enumerate(rules["business_priority"])}
    return sorted(scores.items(), key=lambda item: (-item[1], priority.get(item[0], 999)))[0][0]


def choose_recommended_action(category: str, evidence: list[dict[str, Any]]) -> str:
    """업무분류에 맞는 검토 액션을 제안한다. 실제 자동 배정은 하지 않는다."""

    category_actions = {
        "계약리스크": "법무 검토 권장",
        "보안리스크": "보안 담당 검토 권장",
        "운영리스크": "운영팀 확인 필요",
        "수주기회": "제안 검토 권장",
        "일정리스크": "우선 회신 필요",
        "재무리스크": "재무/견적 확인 필요",
        "매출기회": "견적 확인 필요",
        "일반업무": "담당자 확인 필요",
    }
    for item in evidence:
        if item["category"] == category:
            return item["action"]
    return category_actions.get(category, "담당자 확인 필요")


def score_deadline(deadline: str | None, base_date: date, rules: dict[str, Any]) -> int:
    """마감이 가까울수록 우선순위 점수를 높인다."""

    if not deadline:
        return 0
    parsed = parse_date(deadline)
    if not parsed:
        return 0
    diff = max((parsed - base_date).days, 0)
    for row in rules["score_rules"]["deadline_scores"]:
        if diff <= row["max_days"]:
            return row["score"]
    return 0

def calculate_score(
    mail: dict[str, Any],
    doc_type: dict[str, Any],
    category: str,
    deadline: str | None,
    evidence: list[dict[str, Any]],
    base_date: date,
    rules: dict[str, Any],
) -> int:
    """목록 정렬에 사용할 우선순위 점수를 계산한다."""

    score_rules = rules["score_rules"]
    has_attachment = bool(mail.get("attachments"))
    has_pdf = any(item["source_type"] == "pdf_text" for item in evidence)
    has_mail = any(item["source_type"].startswith("mail_") for item in evidence)
    unique_keyword_weights = {}
    for item in evidence:
        unique_keyword_weights[item["keyword"]] = max(unique_keyword_weights.get(item["keyword"], 0), item["weight"])
    keyword_score = min(sum(unique_keyword_weights.values()), score_rules["keyword_weight_cap"])

    score = 0
    score += score_rules["attachment_bonus"] if has_attachment else 0
    score += doc_type.get("score_bonus", 0)
    score += score_deadline(deadline, base_date, rules)
    score += keyword_score
    score += rules["business_bonus"].get(category, 0)
    score += score_rules["mail_and_pdf_source_bonus"] if has_mail and has_pdf else 0
    score += score_rules["pdf_source_bonus"] if has_pdf and not has_mail else 0
    if has_pdf and any(item["category"].endswith("리스크") for item in evidence):
        score += score_rules["pdf_internal_risk_bonus"]
    return min(score, 99)


def risk_level(score: int, rules: dict[str, Any]) -> str:
    """점수를 HIGH/MEDIUM/LOW 라벨로 변환한다."""

    thresholds = rules["score_rules"]["risk_level"]
    if score >= thresholds["high"]:
        return "HIGH"
    if score >= thresholds["medium"]:
        return "MEDIUM"
    return "LOW"


def build_business_info(extracted: dict[str, list[str]], deadline: str | None) -> list[dict[str, str]]:
    """상세 화면의 'Regex로 추출된 정보' 표에 표시할 행을 만든다."""

    rows: list[dict[str, str]] = []
    if deadline:
        rows.append({"label": "마감일", "value": deadline, "source": "Regex 날짜 추출"})
    if extracted["money"]:
        rows.append({"label": "금액", "value": ", ".join(extracted["money"]), "source": "Regex 금액 추출"})
    if extracted["emails"]:
        rows.append({"label": "이메일", "value": ", ".join(extracted["emails"]), "source": "Regex 이메일 추출"})
    if extracted["phones"]:
        rows.append({"label": "전화번호", "value": ", ".join(extracted["phones"]), "source": "Regex 전화번호 추출"})
    if extracted["document_numbers"]:
        rows.append({"label": "문서번호", "value": ", ".join(extracted["document_numbers"]), "source": "Regex 문서번호 추출"})
    return rows


def build_insight(category: str, deadline_label: str, evidence: list[dict[str, Any]], action: str) -> str:
    """상위 판단 근거 3개와 마감 정보를 이용해 짧은 인사이트 문장을 만든다."""

    top = []
    for item in evidence:
        if item["keyword"] not in top:
            top.append(item["keyword"])
        if len(top) == 3:
            break
    keyword_text = ", ".join(top) if top else "중요 키워드 없음"
    deadline_text = "마감 정보는 없습니다." if deadline_label == "없음" else f"마감은 {deadline_label}입니다."
    return f"{category} 후보입니다. 주요 근거는 {keyword_text}이며, {deadline_text} 추천 액션은 {action}입니다."


def compact_evidence(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """같은 키워드가 같은 위치에서 반복 감지된 경우 상세 화면에는 한 번만 보여준다."""

    seen = set()
    compact = []
    for item in evidence:
        key = (item["keyword"], item["source_type"], item["location"])
        if key in seen:
            continue
        seen.add(key)
        compact.append(item)
    return compact[:8]


def main() -> None:
    raw = load_json(RAW_PATH)
    rules = load_json(RULE_PATH)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    base_date = datetime.strptime(rules.get("analysis_base_date", raw["analysis_base_date"]), "%Y-%m-%d").date()
    stopwords = set(rules["stopwords"])

    documents = []
    results = []
    for raw_mail in raw["mails"]:
        mail = prepare_mail(raw_mail)
        sources = source_texts(mail)

        chunks: list[dict[str, Any]] = []
        for source in sources:
            chunks.extend(chunk_text(source, stopwords))

        combined_text = all_text(mail)
        clean_text = normalize_text(combined_text)
        tokens = tokenize(clean_text, stopwords)

        # 텍스트 마이닝 결과와 룰 기반 판단 결과를 차례대로 만든다.
        top_keywords = [{"term": term, "count": count} for term, count in Counter(tokens).most_common(10)]
        extracted = extract_info(combined_text)
        deadline = choose_deadline(combined_text, extracted["dates"], base_date)
        deadline_label = d_day_label(deadline, base_date)
        doc_type = classify_document(combined_text, rules)
        evidence = detect_evidence(chunks, rules)
        category = choose_business_category(doc_type["name"], evidence, rules)
        action = choose_recommended_action(category, evidence)
        score = calculate_score(mail, doc_type, category, deadline, evidence, base_date, rules)
        level = risk_level(score, rules)
        source_summary = summarize_detection_source(evidence)
        insight = build_insight(category, deadline_label, evidence, action)
        compacted_evidence = compact_evidence(evidence)
        attachments = mail.get("attachments", [])
        first_attachment = attachments[0] if attachments else {}
        business_info = build_business_info(extracted, deadline)

        # processed_documents.json: 전처리/청킹 과정을 확인하기 위한 상세 데이터
        documents.append(
            {
                "mail_id": mail["mail_id"],
                "clean_text": clean_text,
                "token_count": len(tokens),
                "unique_token_count": len(set(tokens)),
                "top_keywords": top_keywords,
                "chunks": chunks,
                "extracted": extracted,
            }
        )

        # analysis_results.json: HTML 화면에서 바로 사용하는 요약 데이터
        results.append(
            {
                "mail_id": mail["mail_id"],
                "subject": mail["subject"],
                "sender": mail["sender"],
                "received_at": mail["received_at"],
                "attachment_name": first_attachment.get("file_name", "-"),
                "attachment_source_path": first_attachment.get("source_pdf_path", ""),
                "extraction_method": first_attachment.get("extraction_method", "provided_text_pages"),
                "page_count": first_attachment.get("page_count", 0),
                "document_type": doc_type["name"],
                "business_category": category,
                "deadline": deadline,
                "deadline_label": deadline_label,
                "detection_source": source_summary,
                "priority_score": score,
                "risk_level": level,
                "recommended_action": action,
                "insight_summary": insight,
                "top_keywords": top_keywords[:6],
                "business_info": business_info,
                "evidence": compacted_evidence,
                "preprocess_summary": {
                    "raw_length": len(combined_text),
                    "clean_length": len(clean_text),
                    "chunk_count": len(chunks),
                    "token_count": len(tokens),
                    "unique_token_count": len(set(tokens)),
                    "stopword_removed": True,
                },
                "chunks": chunks[:8],
                "original_preview": combined_text[:700],
            }
        )

    results.sort(key=lambda item: item["priority_score"], reverse=True)

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "analysis_base_date": base_date.isoformat(),
        "method": {
            "name": "룰 기반 텍스트 마이닝",
            "steps": ["정규화", "문장 분리", "청킹", "토큰화", "불용어 제거", "빈도 분석", "Regex 추출", "키워드 점수화"],
            "note": "첨부파일에 source_pdf_path가 있으면 pypdf로 실제 PDF 텍스트를 추출하고, 없으면 text_pages에 제공된 텍스트를 사용한다."
        },
        "summary": {
            "mail_count": len(results),
            "pdf_count": sum(1 for item in results if item["attachment_name"].lower().endswith(".pdf")),
            "chunk_count": sum(item["preprocess_summary"]["chunk_count"] for item in results),
            "high_count": sum(1 for item in results if item["risk_level"] == "HIGH"),
            "medium_count": sum(1 for item in results if item["risk_level"] == "MEDIUM"),
            "low_count": sum(1 for item in results if item["risk_level"] == "LOW"),
        },
        "items": results,
    }

    DOCS_PATH.write_text(json.dumps({"documents": documents}, ensure_ascii=False, indent=2), encoding="utf-8")
    RESULTS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # CSV는 발표/검토용 보조 산출물이다.
    csv_columns = [
        "mail_id",
        "risk_level",
        "priority_score",
        "business_category",
        "document_type",
        "deadline",
        "detection_source",
        "subject",
        "sender",
        "recommended_action",
        "insight_summary",
    ]
    with CSV_PATH.open("w", encoding="utf-8") as fp:
        fp.write(",".join(csv_columns) + "\n")
        for item in results:
            values = []
            for column in csv_columns:
                value = str(item.get(column, "") or "")
                values.append('"' + value.replace('"', '""') + '"')
            fp.write(",".join(values) + "\n")

    print("메일/PDF 샘플 분석 결과")
    print(f"- raw: {RAW_PATH.relative_to(ROOT)}")
    print(f"- processed: {RESULTS_PATH.relative_to(ROOT)}")
    print(f"- chunks: {sum(item['preprocess_summary']['chunk_count'] for item in results)}개")
    for index, item in enumerate(results, 1):
        keywords = ", ".join(keyword["term"] for keyword in item["top_keywords"][:3])
        print(
            f"{index}. [{item['risk_level']}] {item['priority_score']}점 | "
            f"{item['business_category']} | {item['subject']} | {item['deadline_label']} | {keywords}"
        )


if __name__ == "__main__":
    main()
