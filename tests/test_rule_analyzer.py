import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from rule_analyzer import build_business_info, calculate_score_details, compact_evidence, mark_evidence_scoring
from text_mining import extract_business_fields, extract_info


class RuleAnalyzerTest(unittest.TestCase):
    def test_extracts_contract_specific_business_fields(self):
        text = """
        서비스 공급 계약서
        문서번호: CONT-2026-1088A
        계약일: 2026년 3월 15일
        공급자: 넥스트솔루션
        수요자: 한국제조산업
        연락처: 02-1234-5678
        """

        fields = extract_business_fields(text)

        self.assertEqual(fields["계약일"], "2026-03-15")
        self.assertEqual(fields["공급자"], "넥스트솔루션")
        self.assertEqual(fields["수요자"], "한국제조산업")

        rows = build_business_info(extract_info(text), None, fields)
        labels = [row["label"] for row in rows]
        self.assertIn("계약일", labels)
        self.assertIn("공급자", labels)
        self.assertIn("수요자", labels)
        self.assertIn("문서번호", labels)

    def test_calculates_score_breakdown_and_marks_capped_evidence(self):
        rules = {
            "score_rules": {
                "attachment_bonus": 5,
                "mail_and_pdf_source_bonus": 7,
                "pdf_source_bonus": 5,
                "pdf_internal_risk_bonus": 0,
                "keyword_weight_cap": 35,
                "deadline_scores": [
                    {"max_days": 1, "score": 30},
                    {"max_days": 3, "score": 20},
                    {"max_days": 7, "score": 10},
                ],
            },
            "business_bonus": {"계약리스크": 15},
        }
        evidence = [
            {"keyword": "위약금", "category": "계약리스크", "weight": 20, "source_type": "pdf_text"},
            {"keyword": "손해배상", "category": "계약리스크", "weight": 20, "source_type": "pdf_text"},
            {"keyword": "연체", "category": "재무리스크", "weight": 15, "source_type": "pdf_text"},
        ]

        details = calculate_score_details(
            mail={"attachments": [{"file_name": "contract.pdf"}]},
            doc_type={"name": "계약서", "score_bonus": 10},
            category="계약리스크",
            deadline=None,
            evidence=evidence,
            base_date=date(2026, 4, 28),
            rules=rules,
        )

        self.assertEqual(details["keyword_raw_score"], 55)
        self.assertEqual(details["keyword_score"], 35)
        self.assertEqual(details["keyword_cap_adjustment"], -20)
        self.assertEqual(details["raw_score"], 90)
        self.assertEqual(details["final_score"], 70)

        marked = mark_evidence_scoring(evidence, details["counted_keywords"])
        self.assertFalse(marked[0]["capped"])
        self.assertFalse(marked[1]["capped"])
        self.assertTrue(marked[2]["capped"])

    def test_compact_evidence_prioritizes_score_applied_items(self):
        evidence = [
            {
                "keyword": f"제외{i}",
                "source_type": "mail_body",
                "location": "메일 본문",
                "severity": "LOW",
                "weight": 1,
                "score_applied": False,
                "capped": True,
            }
            for i in range(9)
        ]
        evidence.append(
            {
                "keyword": "위약금",
                "source_type": "pdf_text",
                "location": "PDF 2p",
                "severity": "HIGH",
                "weight": 20,
                "score_applied": True,
                "capped": False,
            }
        )

        compacted = compact_evidence(evidence)

        self.assertEqual(compacted[0]["keyword"], "위약금")
        self.assertFalse(compacted[0]["capped"])


if __name__ == "__main__":
    unittest.main()
