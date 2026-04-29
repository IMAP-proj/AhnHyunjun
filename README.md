# AhnHyunjun Mail Reader

메일 본문과 PDF 첨부문서를 분석해 먼저 확인해야 할 업무 문서를 정렬하는 룰 기반 텍스트 마이닝 PoC입니다.

## GitHub에 올리는 것

- Python 수집/분석 스크립트
- HTML 프로토타입
- 분석 규칙 파일
- 실행 방법 문서

## GitHub에 올리지 않는 것

- 실제 메일 원본
- PDF 첨부파일
- `data/raw/mail_samples.json`
- `data/processed/*.json`
- `data/processed/*.csv`
- `.env`

## 한 번에 실행

```bash
./run.sh
```

처음 실행할 때 `.env`가 없으면 자동으로 생성됩니다.
생성된 `.env`에 Gmail 주소와 앱 비밀번호를 입력한 뒤 다시 실행합니다.

```env
MAIL_EMAIL=your_gmail@example.com
MAIL_APP_PASSWORD=your_gmail_app_password
```

`./run.sh`는 아래 작업을 순서대로 실행합니다.

1. `.venv` 가상환경 준비
2. `requirements.txt` 패키지 설치
3. Gmail IMAP 메일 수집
4. PDF 첨부파일 텍스트 추출 및 분석
5. `data/processed/analysis_results.json` 생성
6. 로컬 서버 실행

브라우저에서 확인합니다.

```text
http://localhost:8000/prototype/MailInbox.html
```

8000번 포트가 이미 사용 중이면 자동으로 다음 포트를 사용합니다.

## 실행 옵션

필요하면 환경변수로 수집 범위를 바꿀 수 있습니다.

```bash
SINCE_DAYS=30 MAX_MAILS=20 ./run.sh
```

브라우저를 자동으로 열고 싶으면:

```bash
OPEN_BROWSER=1 ./run.sh
```

## 수동 실행

문제가 생겼을 때는 아래처럼 단계별로 확인할 수 있습니다.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp config.example.env .env
```

```bash
.venv/bin/python scripts/collect_gmail_mails.py --since-days 7 --limit 100 --max-mails 10 --analyze
python3 -m http.server 8000
```

처음 클론한 상태에서는 분석 결과 JSON이 없으므로, 먼저 `./run.sh`를 실행해야 화면에 데이터가 표시됩니다.
