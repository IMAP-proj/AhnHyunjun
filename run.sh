#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

SINCE_DAYS="${SINCE_DAYS:-7}"
LIMIT="${LIMIT:-100}"
MAX_MAILS="${MAX_MAILS:-10}"
PORT="${PORT:-8000}"
OPEN_BROWSER="${OPEN_BROWSER:-0}"

PYTHON_BIN=".venv/bin/python"
PIP_BIN=".venv/bin/pip"

find_free_port() {
  local candidate="$1"
  while lsof -iTCP:"$candidate" -sTCP:LISTEN -n -P >/dev/null 2>&1; do
    candidate=$((candidate + 1))
  done
  echo "$candidate"
}

echo "[0/4] 실행 환경 확인"

if [ ! -d ".venv" ]; then
  echo "가상환경을 생성합니다: .venv"
  python3 -m venv .venv
fi

echo "필요 패키지를 확인합니다."
"$PIP_BIN" install -q -r requirements.txt

if [ ! -f ".env" ]; then
  cp config.example.env .env
  echo ""
  echo ".env 파일을 생성했습니다."
  echo "MAIL_EMAIL과 MAIL_APP_PASSWORD 값을 입력한 뒤 다시 실행하세요."
  echo ""
  echo "수정 파일: $ROOT_DIR/.env"
  exit 1
fi

if grep -Eq "your_gmail@example.com|your_gmail_app_password" .env; then
  echo ""
  echo ".env에 Gmail 계정 정보가 아직 입력되지 않았습니다."
  echo "MAIL_EMAIL과 MAIL_APP_PASSWORD 값을 실제 값으로 바꾼 뒤 다시 실행하세요."
  echo ""
  echo "수정 파일: $ROOT_DIR/.env"
  exit 1
fi

echo "[1/4] Gmail 메일 수집"
echo "최근 ${SINCE_DAYS}일, 최대 검색 ${LIMIT}건, 분석 대상 최대 ${MAX_MAILS}건"

"$PYTHON_BIN" scripts/collect_gmail_mails.py \
  --since-days "$SINCE_DAYS" \
  --limit "$LIMIT" \
  --max-mails "$MAX_MAILS" \
  --analyze

echo "[2/4] 분석 결과 생성 완료"
echo "결과 위치: data/processed/analysis_results.json"

PORT="$(find_free_port "$PORT")"
URL="http://localhost:${PORT}/prototype/MailInbox.html"

echo "[3/4] 로컬 서버 실행"
echo "화면 주소: $URL"
echo "종료하려면 Ctrl+C를 누르세요."

if [ "$OPEN_BROWSER" = "1" ]; then
  open "$URL" >/dev/null 2>&1 || true
fi

echo "[4/4] 서버 대기 중"
"$PYTHON_BIN" -m http.server "$PORT"
