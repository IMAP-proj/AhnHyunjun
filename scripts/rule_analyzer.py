"""키워드 규칙을 이용해 문서 유형, 업무분류, 점수를 계산한다."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from text_mining import keyword_in_text, parse_date


def classify_document(text: str, rules: dict[str, Any]) -> dict[str, Any]:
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


def calculate_score_details(
    mail: dict[str, Any],
    doc_type: dict[str, Any],
    category: str,
    deadline: str | None,
    evidence: list[dict[str, Any]],
    base_date: date,
    rules: dict[str, Any],
) -> int:
    score_rules = rules["score_rules"]
    has_attachment = bool(mail.get("attachments"))
    has_pdf = any(item["source_type"] == "pdf_text" for item in evidence)
    has_mail = any(item["source_type"].startswith("mail_") for item in evidence)
    unique_keyword_weights: dict[str, int] = {}

    for item in evidence:
        unique_keyword_weights[item["keyword"]] = max(unique_keyword_weights.get(item["keyword"], 0), item["weight"])

    keyword_cap = score_rules["keyword_weight_cap"]
    keyword_items = sorted(unique_keyword_weights.items(), key=lambda item: (-item[1], item[0]))
    counted_keywords: list[str] = []
    keyword_score = 0
    for keyword, weight in keyword_items:
        if keyword_score + weight <= keyword_cap:
            counted_keywords.append(keyword)
            keyword_score += weight
        elif keyword_score < keyword_cap:
            counted_keywords.append(keyword)
            keyword_score = keyword_cap
        else:
            break

    keyword_raw_score = sum(unique_keyword_weights.values())
    attachment_bonus = score_rules["attachment_bonus"] if has_attachment else 0
    document_type_bonus = doc_type.get("score_bonus", 0)
    deadline_score = score_deadline(deadline, base_date, rules)
    business_category_bonus = rules["business_bonus"].get(category, 0)
    source_bonus = 0
    source_bonus += score_rules["mail_and_pdf_source_bonus"] if has_mail and has_pdf else 0
    source_bonus += score_rules["pdf_source_bonus"] if has_pdf and not has_mail else 0
    pdf_internal_risk_bonus = 0
    if has_pdf and any(item["category"].endswith("리스크") for item in evidence):
        pdf_internal_risk_bonus = score_rules["pdf_internal_risk_bonus"]

    raw_score = (
        attachment_bonus
        + document_type_bonus
        + deadline_score
        + keyword_raw_score
        + business_category_bonus
        + source_bonus
        + pdf_internal_risk_bonus
    )
    capped_score = (
        attachment_bonus
        + document_type_bonus
        + deadline_score
        + keyword_score
        + business_category_bonus
        + source_bonus
        + pdf_internal_risk_bonus
    )
    final_score = min(capped_score, 99)
    final_cap_adjustment = final_score - capped_score

    return {
        "attachment_bonus": attachment_bonus,
        "document_type_bonus": document_type_bonus,
        "deadline_score": deadline_score,
        "keyword_raw_score": keyword_raw_score,
        "keyword_score": keyword_score,
        "keyword_cap_adjustment": keyword_score - keyword_raw_score,
        "business_category_bonus": business_category_bonus,
        "source_bonus": source_bonus,
        "pdf_internal_risk_bonus": pdf_internal_risk_bonus,
        "raw_score": raw_score,
        "capped_score": capped_score,
        "final_score": final_score,
        "final_cap_adjustment": final_cap_adjustment,
        "counted_keywords": counted_keywords,
    }


def calculate_score(
    mail: dict[str, Any],
    doc_type: dict[str, Any],
    category: str,
    deadline: str | None,
    evidence: list[dict[str, Any]],
    base_date: date,
    rules: dict[str, Any],
) -> int:
    return calculate_score_details(mail, doc_type, category, deadline, evidence, base_date, rules)["final_score"]


def risk_level(score: int, rules: dict[str, Any]) -> str:
    thresholds = rules["score_rules"]["risk_level"]
    if score >= thresholds["high"]:
        return "HIGH"
    if score >= thresholds["medium"]:
        return "MEDIUM"
    return "LOW"


def build_business_info(
    extracted: dict[str, list[str]],
    deadline: str | None,
    business_fields: dict[str, str] | None = None,
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if deadline:
        rows.append({"label": "마감일", "value": deadline, "source": "Regex 날짜 추출"})
    for label, value in (business_fields or {}).items():
        rows.append({"label": label, "value": value, "source": "문서 필드 패턴 추출"})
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
    seen = set()
    compact = []
    for item in evidence:
        key = (item["keyword"], item["source_type"], item["location"])
        if key in seen:
            continue
        seen.add(key)
        compact.append(item)

    severity_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    compact.sort(
        key=lambda item: (
            0 if item.get("score_applied", True) else 1,
            severity_rank.get(item.get("severity"), 9),
            -int(item.get("weight", 0)),
        )
    )
    return compact[:8]


def mark_evidence_scoring(evidence: list[dict[str, Any]], counted_keywords: list[str]) -> list[dict[str, Any]]:
    counted = set(counted_keywords)
    seen_keywords = set()
    marked = []
    for item in evidence:
        row = dict(item)
        keyword = row["keyword"]
        row["capped"] = keyword not in counted or keyword in seen_keywords
        row["score_applied"] = not row["capped"]
        if keyword in counted:
            seen_keywords.add(keyword)
        marked.append(row)
    return marked
