#!/usr/bin/env python3
"""메일/PDF 입력 데이터를 분석해 화면용 JSON과 CSV를 생성한다."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any

from pdf_text_extractor import attach_pdf_text
from project_paths import CSV_PATH, DOCS_PATH, PROCESSED_DIR, RAW_PATH, RESULTS_PATH, ROOT, RULE_PATH, load_json, write_json
from rule_analyzer import (
    build_business_info,
    build_insight,
    calculate_score_details,
    choose_business_category,
    choose_recommended_action,
    classify_document,
    compact_evidence,
    detect_evidence,
    mark_evidence_scoring,
    risk_level,
    summarize_detection_source,
)
from text_mining import (
    all_text,
    chunk_text,
    choose_deadline,
    d_day_label,
    extract_business_fields,
    extract_info,
    normalize_text,
    source_texts,
    tokenize,
)


def analyze_mail(raw_mail: dict[str, Any], rules: dict[str, Any], base_date) -> tuple[dict[str, Any], dict[str, Any]]:
    stopwords = set(rules["stopwords"])
    mail = attach_pdf_text(raw_mail)
    sources = source_texts(mail)

    chunks: list[dict[str, Any]] = []
    for source in sources:
        chunks.extend(chunk_text(source, stopwords))

    combined_text = all_text(mail)
    clean_text = normalize_text(combined_text)
    tokens = tokenize(clean_text, stopwords)
    top_keywords = [{"term": term, "count": count} for term, count in Counter(tokens).most_common(10)]
    extracted = extract_info(combined_text)
    business_fields = extract_business_fields(combined_text)
    deadline = choose_deadline(combined_text, extracted["dates"], base_date)
    deadline_label = d_day_label(deadline, base_date)
    doc_type = classify_document(combined_text, rules)
    evidence = detect_evidence(chunks, rules)
    category = choose_business_category(doc_type["name"], evidence, rules)
    action = choose_recommended_action(category, evidence)
    score_details = calculate_score_details(mail, doc_type, category, deadline, evidence, base_date, rules)
    score = score_details["final_score"]
    level = risk_level(score, rules)
    source_summary = summarize_detection_source(evidence)
    insight = build_insight(category, deadline_label, evidence, action)
    scored_evidence = mark_evidence_scoring(evidence, score_details["counted_keywords"])
    compacted_evidence = compact_evidence(scored_evidence)
    attachments = mail.get("attachments", [])
    first_attachment = attachments[0] if attachments else {}

    document = {
        "mail_id": mail["mail_id"],
        "clean_text": clean_text,
        "token_count": len(tokens),
        "unique_token_count": len(set(tokens)),
        "top_keywords": top_keywords,
        "chunks": chunks,
        "extracted": extracted,
    }

    result = {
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
        "raw_score": score_details["raw_score"],
        "score_breakdown": {
            key: value
            for key, value in score_details.items()
            if key not in {"counted_keywords"}
        },
        "risk_level": level,
        "recommended_action": action,
        "insight_summary": insight,
        "top_keywords": top_keywords[:6],
        "business_info": build_business_info(extracted, deadline, business_fields),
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
    return document, result


def write_csv(results: list[dict[str, Any]]) -> None:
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


def build_payload(results: list[dict[str, Any]], base_date) -> dict[str, Any]:
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "analysis_base_date": base_date.isoformat(),
        "method": {
            "name": "룰 기반 텍스트 마이닝",
            "steps": ["정규화", "문장 분리", "청킹", "토큰화", "불용어 제거", "빈도 분석", "Regex 추출", "키워드 점수화"],
            "note": "첨부파일에 source_pdf_path가 있으면 PDF 텍스트를 추출하고, 없으면 text_pages에 제공된 텍스트를 사용한다.",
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


def print_summary(results: list[dict[str, Any]]) -> None:
    print("메일/PDF 분석 결과")
    print(f"- raw: {RAW_PATH.relative_to(ROOT)}")
    print(f"- processed: {RESULTS_PATH.relative_to(ROOT)}")
    print(f"- chunks: {sum(item['preprocess_summary']['chunk_count'] for item in results)}개")
    for index, item in enumerate(results, 1):
        keywords = ", ".join(keyword["term"] for keyword in item["top_keywords"][:3])
        print(
            f"{index}. [{item['risk_level']}] {item['priority_score']}점 | "
            f"{item['business_category']} | {item['subject']} | {item['deadline_label']} | {keywords}"
        )


def main() -> None:
    if not RAW_PATH.exists():
        raise SystemExit(
            "분석할 메일 데이터가 없습니다: data/raw/mail_samples.json\n"
            "먼저 Gmail 수집을 실행하세요:\n"
            ".venv/bin/python scripts/collect_gmail_mails.py --since-days 7 --max-mails 10 --analyze\n"
            "또는 로컬 테스트용 mail_samples.json을 data/raw/에 직접 작성하세요."
        )

    raw = load_json(RAW_PATH)
    rules = load_json(RULE_PATH)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    base_date = datetime.strptime(raw.get("analysis_base_date", rules["analysis_base_date"]), "%Y-%m-%d").date()
    documents = []
    results = []
    for raw_mail in raw["mails"]:
        document, result = analyze_mail(raw_mail, rules, base_date)
        documents.append(document)
        results.append(result)

    results.sort(key=lambda item: item["priority_score"], reverse=True)
    write_json(DOCS_PATH, {"documents": documents})
    write_json(RESULTS_PATH, build_payload(results, base_date))
    write_csv(results)
    print_summary(results)


if __name__ == "__main__":
    main()
