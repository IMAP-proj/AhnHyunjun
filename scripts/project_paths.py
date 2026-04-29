"""프로젝트에서 공통으로 쓰는 경로와 JSON 입출력 함수."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

RAW_PATH = ROOT / "data/raw/mail_samples.json"
RULE_PATH = ROOT / "data/config/키워드_점수_규칙.json"
PROCESSED_DIR = ROOT / "data/processed"
DOCS_PATH = PROCESSED_DIR / "processed_documents.json"
RESULTS_PATH = PROCESSED_DIR / "analysis_results.json"
CSV_PATH = PROCESSED_DIR / "analysis_results.csv"
ATTACHMENT_DIR = ROOT / "data/mail_attachments"
ENV_PATH = ROOT / ".env"


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def resolve_project_path(path_value: str) -> Path:
    path = Path(path_value)
    return path if path.is_absolute() else ROOT / path
