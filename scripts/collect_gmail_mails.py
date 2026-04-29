#!/usr/bin/env python3
"""Gmail IMAP에서 최근 업무 메일을 읽고 PDF 첨부파일을 저장한다."""

from __future__ import annotations

import argparse
import email
import imaplib
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from email.header import decode_header
from email.message import Message
from email.utils import parsedate_to_datetime
from pathlib import Path

from project_paths import ATTACHMENT_DIR, ENV_PATH, RAW_PATH, ROOT, write_json


def load_dotenv(path: Path = ENV_PATH) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"환경변수 {name} 값이 필요합니다. config.example.env를 참고해 .env를 작성하세요.")
    return value


def decode_mime(value: str | None) -> str:
    if not value:
        return ""
    fragments = []
    for part, charset in decode_header(value):
        if isinstance(part, bytes):
            fragments.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            fragments.append(part)
    return "".join(fragments)


def clean_filename(value: str) -> str:
    value = decode_mime(value).strip() or "attachment.pdf"
    return re.sub(r"[^\w가-힣A-Za-z0-9_.()-]+", "_", value)


def parse_received_at(value: str | None) -> str:
    if not value:
        return datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        parsed = parsedate_to_datetime(value)
        return parsed.strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return datetime.now().strftime("%Y-%m-%d %H:%M")


def get_message_text(message: Message) -> str:
    if message.is_multipart():
        html_fallback = ""
        for part in message.walk():
            if part.get_content_disposition() == "attachment":
                continue
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            charset = part.get_content_charset() or "utf-8"
            text = payload.decode(charset, errors="replace").strip()
            if part.get_content_type() == "text/plain" and text:
                return text
            if part.get_content_type() == "text/html" and text and not html_fallback:
                html_fallback = re.sub(r"<[^>]+>", " ", text)
        return re.sub(r"\s+", " ", html_fallback).strip()

    payload = message.get_payload(decode=True)
    if not payload:
        return ""
    charset = message.get_content_charset() or "utf-8"
    return payload.decode(charset, errors="replace").strip()


def pdf_parts(message: Message) -> list[tuple[str, bytes]]:
    attachments: list[tuple[str, bytes]] = []
    for part in message.walk():
        filename = part.get_filename()
        if not filename:
            continue
        filename = clean_filename(filename)
        if not filename.lower().endswith(".pdf"):
            continue
        payload = part.get_payload(decode=True)
        if payload:
            attachments.append((filename, payload))
    return attachments


def parse_keywords(values: list[str]) -> list[str]:
    env_keywords = os.environ.get("MAIL_FILTER_KEYWORDS", "")
    joined = ",".join(values + [env_keywords])
    return [item.strip() for item in joined.split(",") if item.strip()]


def matches_keywords(subject: str, body: str, filenames: list[str], keywords: list[str]) -> bool:
    if not keywords:
        return True
    haystack = f"{subject}\n{body}\n{' '.join(filenames)}".lower()
    return any(keyword.lower() in haystack for keyword in keywords)


def collect_messages(args: argparse.Namespace) -> list[dict]:
    load_dotenv()
    username = require_env("MAIL_EMAIL")
    password = require_env("MAIL_APP_PASSWORD").replace(" ", "")
    imap_server = os.environ.get("IMAP_SERVER", "imap.gmail.com")
    mailbox = os.environ.get("MAILBOX", "INBOX")
    keywords = parse_keywords(args.keyword)
    since_date = (date.today() - timedelta(days=args.since_days)).strftime("%d-%b-%Y")

    mails = []
    ATTACHMENT_DIR.mkdir(parents=True, exist_ok=True)

    with imaplib.IMAP4_SSL(imap_server) as client:
        client.login(username, password)
        client.select(mailbox)
        status, data = client.uid("search", None, "SINCE", since_date)
        if status != "OK":
            raise SystemExit("IMAP 메일 검색에 실패했습니다.")

        uids = data[0].split()
        for uid in reversed(uids[-args.limit:]):
            status, fetched = client.uid("fetch", uid, "(BODY.PEEK[])")
            if status != "OK" or not fetched:
                continue

            message_bytes = next((item[1] for item in fetched if isinstance(item, tuple)), None)
            if not message_bytes:
                continue

            message = email.message_from_bytes(message_bytes)
            subject = decode_mime(message.get("Subject"))
            body = get_message_text(message)
            attachments = pdf_parts(message)
            if not attachments:
                continue
            if not matches_keywords(subject, body, [name for name, _ in attachments], keywords):
                continue

            mail_id = f"mail-{len(mails) + 1:03d}"
            saved_attachments = []
            for attach_index, (filename, payload) in enumerate(attachments, 1):
                saved_name = f"{mail_id}_{filename}"
                saved_path = ATTACHMENT_DIR / saved_name
                if not args.dry_run:
                    saved_path.write_bytes(payload)
                saved_attachments.append(
                    {
                        "attachment_id": f"att-{len(mails) + 1:03d}-{attach_index:02d}",
                        "file_name": filename,
                        "file_type": "pdf",
                        "source_pdf_path": str(saved_path.relative_to(ROOT)),
                    }
                )

            mails.append(
                {
                    "mail_id": mail_id,
                    "subject": subject,
                    "sender": decode_mime(message.get("From")),
                    "received_at": parse_received_at(message.get("Date")),
                    "body": body,
                    "attachments": saved_attachments,
                }
            )

            if len(mails) >= args.max_mails:
                break

    return mails


def write_mail_samples(mails: list[dict]) -> None:
    payload = {
        "description": "AhnHyunjun Mail Reader Gmail IMAP 수집 결과. Gmail에서 받은 PDF 첨부파일을 내려받아 분석한다.",
        "analysis_base_date": date.today().isoformat(),
        "mails": mails,
    }
    write_json(RAW_PATH, payload)
    print(f"수집 결과 저장: {RAW_PATH.relative_to(ROOT)}")


def run_analysis() -> None:
    subprocess.run([sys.executable, str(ROOT / "scripts/analyze_mail_documents.py")], cwd=ROOT, check=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gmail IMAP 메일 수집")
    parser.add_argument("--since-days", type=int, default=7, help="최근 며칠 이내 메일을 검색할지 지정")
    parser.add_argument("--limit", type=int, default=100, help="최근 검색 메일 중 확인할 최대 개수")
    parser.add_argument("--max-mails", type=int, default=10, help="분석 대상으로 저장할 최대 메일 수")
    parser.add_argument("--keyword", action="append", default=[], help="제목/본문/파일명 필터 키워드. 여러 번 지정 가능")
    parser.add_argument("--dry-run", action="store_true", help="수집 대상만 출력하고 파일은 저장하지 않음")
    parser.add_argument("--analyze", action="store_true", help="수집 후 analyze_mail_documents.py 실행")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    mails = collect_messages(args)
    if args.dry_run:
        print(f"수집 후보 {len(mails)}건")
        for mail in mails:
            print(f"- {mail['received_at']} | {mail['subject']} | PDF {len(mail['attachments'])}개")
        return

    if not mails:
        raise SystemExit("PDF 첨부파일이 있는 수집 대상 메일을 찾지 못했습니다.")

    write_mail_samples(mails)
    if args.analyze:
        run_analysis()


if __name__ == "__main__":
    main()
