# data 폴더 기준

이 저장소에는 실제 메일, PDF 원본, 분석 결과 파일을 올리지 않는다.

GitHub에 올리는 데이터:

- `data/config/키워드_점수_규칙.json`
- 각 데이터 폴더를 유지하기 위한 `.gitkeep`

GitHub에 올리지 않는 데이터:

- `data/raw/mail_samples.json`
- `data/sample_pdfs/*.pdf`
- `data/mail_attachments/*.pdf`
- `data/processed/*.json`
- `data/processed/*.csv`

로컬 실행 시 생성되는 흐름:

```text
Gmail IMAP 수집 또는 로컬 샘플 작성
  ↓
data/raw/mail_samples.json
  ↓
PDF 첨부파일 저장
  ↓
data/mail_attachments/
  ↓
분석 실행
  ↓
data/processed/analysis_results.json
data/processed/processed_documents.json
data/processed/analysis_results.csv
```

화면은 `data/processed/analysis_results.json`을 읽기 때문에, 처음 클론한 뒤에는 메일 수집 또는 분석 스크립트를 먼저 실행해야 한다.
