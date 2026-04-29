"""메일 본문과 PDF 텍스트를 전처리하고 Regex 정보를 추출한다."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

TOKEN_RE = re.compile(r"[가-힣A-Za-z0-9]+")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。])\s+|(?<=[다요임음됨함])\.\s*|\n+")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"0\d{1,2}-?\d{3,4}-?\d{4}|01[016789]-?\d{3,4}-?\d{4}")
MONEY_RE = re.compile(r"(?:[₩￦]\s*)?\d{1,3}(?:,\d{3})+(?:원|만원|억원)?|\d{1,3}(?:,\d{3})*(?:원|만원|억원)")
ISO_DATE_RE = re.compile(r"(?:19|20)\d{2}[-./]\d{1,2}[-./]\d{1,2}")
KOREAN_DATE_RE = re.compile(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일")
DOCNO_RE = re.compile(r"[A-Z]{2,6}-\d{4}-\d{3,6}[A-Z]?")
FIELD_STOP_WORDS = [
    "계약일",
    "작성일",
    "공급자",
    "공급사",
    "공급업체",
    "수요자",
    "고객사",
    "발주자",
    "문서번호",
    "연락처",
    "전화번호",
    "주소",
    "제1조",
    "제2조",
    "제3조",
    "제4조",
]


@dataclass
class SourceText:
    source_type: str
    label: str
    text: str
    page: int | None = None


def normalize_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[^\w가-힣A-Za-z0-9@.,:/+\-%\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def tokenize(text: str, stopwords: set[str]) -> list[str]:
    tokens = TOKEN_RE.findall(text)
    cleaned: list[str] = []
    for token in tokens:
        value = token.strip()
        if not value or value.isdigit() or value in stopwords:
            continue
        if len(value) == 1 and value.upper() not in {"A", "B"}:
            continue
        cleaned.append(value.upper() if value.isascii() else value)
    return cleaned


def split_sentences(text: str) -> list[str]:
    parts = [normalize_text(part) for part in SENTENCE_SPLIT_RE.split(text)]
    return [part for part in parts if part]


def chunk_text(source: SourceText, stopwords: set[str], max_chars: int = 180) -> list[dict[str, Any]]:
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
    parts = [mail["subject"], mail["body"]]
    for attachment in mail.get("attachments", []):
        for page in attachment.get("text_pages", []):
            parts.append(page["text"])
    return "\n".join(parts)


def unique_preserve_order(values: list[str]) -> list[str]:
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


def _normalize_extracted_date(value: str) -> str:
    korean = KOREAN_DATE_RE.search(value)
    if korean:
        year, month, day = korean.groups()
        return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"

    iso = ISO_DATE_RE.search(value)
    if iso:
        return normalize_date_text(iso.group(0))

    return value.strip()


def _first_named_value(text: str, labels: list[str], require_colon: bool = True) -> str | None:
    stop_pattern = "|".join(re.escape(word) for word in FIELD_STOP_WORDS if word not in labels)
    label_pattern = "|".join(re.escape(label) for label in labels)
    separator = r"\s*[:：]\s*" if require_colon else r"\s*[:：]?\s*"
    pattern = re.compile(
        rf"(?:{label_pattern}){separator}(?P<value>.+?)(?=\s*(?:{stop_pattern})|$)",
        re.DOTALL,
    )
    match = pattern.search(text)
    if not match:
        return None

    value = normalize_text(match.group("value"))
    value = re.split(r"\s{2,}|[.;]|제\d+조", value, maxsplit=1)[0]
    value = value.strip(" :-_.,")
    if not value:
        return None
    return value[:40]


def extract_business_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}

    contract_date_match = re.search(
        rf"(?:계약일|작성일)\s*[:：]?\s*({KOREAN_DATE_RE.pattern}|{ISO_DATE_RE.pattern})",
        text,
    )
    if contract_date_match:
        fields["계약일"] = _normalize_extracted_date(contract_date_match.group(1))

    supplier = _first_named_value(text, ["공급자", "공급사", "공급업체"])
    if supplier:
        fields["공급자"] = supplier

    demander = _first_named_value(text, ["수요자", "발주자"])
    if demander:
        fields["수요자"] = demander

    return fields


def parse_date(value: str) -> date | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def find_date_context(text: str, value: str) -> str:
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


def choose_relative_deadline(text: str, base_date: date) -> str | None:
    action_words = ["회신", "검토", "처리", "발행", "확인", "요청", "공유"]
    if not any(word in text for word in action_words):
        return None

    if any(word in text for word in ["금일", "오늘", "당일"]):
        return base_date.isoformat()

    if "내일" in text:
        return (base_date + timedelta(days=1)).isoformat()

    if any(word in text for word in ["금주", "이번 주"]):
        days_until_friday = max(0, 4 - base_date.weekday())
        return (base_date + timedelta(days=days_until_friday)).isoformat()

    return None


def choose_deadline(text: str, dates: list[str], base_date: date) -> str | None:
    relative_deadline = choose_relative_deadline(text, base_date)
    if relative_deadline:
        return relative_deadline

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
        weight = -10 if has_deadline_context else 0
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
