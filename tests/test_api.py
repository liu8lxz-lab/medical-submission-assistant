from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from docx import Document

from app import _parse_author_info, build_analyze_payload


class AnalyzeApiTests(unittest.TestCase):
    def test_analyze_payload_returns_review_and_cover_prompts_without_guideline_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manuscript = Path(tmp) / "manuscript.docx"
            self._fixture(manuscript)
            payload = build_analyze_payload(manuscript, "Example Journal", "", "", "test-session")

        self.assertIn("prompt", payload)
        self.assertIn("cover_letter_prompt", payload)
        self.assertIn("请先联网检索目标期刊官方 author guidelines", payload["prompt"])
        self.assertIn("Example Journal", payload["cover_letter_prompt"])
        self.assertIn("cover letter", payload["cover_letter_prompt"])
        self.assertEqual(payload["author_info_source"], "inferred")
        self.assertIn("Jane Smith", payload["author_info"]["signoff_author"])

    def test_analyze_payload_passes_author_info_into_prompts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manuscript = Path(tmp) / "manuscript.docx"
            self._fixture(manuscript)
            author_info = {
                "authors": [
                    {"name": "Jane Smith", "affiliations": "1", "email": "jane@example.org", "corresponding": True, "signoff": True}
                ],
                "affiliations_text": "1. Example Hospital",
                "signoff_author": "Jane Smith",
                "signoff_contact": "Example Hospital; jane@example.org",
            }
            payload = build_analyze_payload(manuscript, "Example Journal", "", "", "test-session", author_info=author_info)

        self.assertIn("Jane Smith", payload["prompt"])
        self.assertIn("* corresponding author", payload["prompt"])
        self.assertIn("Example Hospital; jane@example.org", payload["cover_letter_prompt"])
        self.assertEqual(payload["author_info_source"], "provided")

    def test_analyze_payload_infers_author_info_when_form_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manuscript = Path(tmp) / "manuscript.docx"
            doc = Document()
            doc.add_paragraph("Clinical Study Title")
            doc.add_paragraph("Wei Zhang1#, Li Wang2*")
            doc.add_paragraph("1 Department of Surgery, Example Hospital")
            doc.add_paragraph("2 Department of Oncology, Example Hospital")
            doc.add_paragraph("Corresponding author: Li Wang, li@example.org")
            doc.add_paragraph("Abstract")
            doc.add_paragraph("This study evaluates a clinical workflow.")
            doc.save(manuscript)
            payload = build_analyze_payload(manuscript, "Example Journal", "", "", "test-session")

        self.assertEqual(payload["author_info_source"], "inferred")
        self.assertIn("本地工具自动抽取的作者候选信息", payload["prompt"])
        self.assertIn("Li Wang", payload["author_info"]["signoff_author"])
        self.assertIn("li@example.org", payload["cover_letter_prompt"])

    def test_parse_author_info_normalizes_frontend_payload(self) -> None:
        author_info = _parse_author_info(
            """
            {
              "authors": [
                {"name": "Wei Zhang", "affiliations": "1", "equal_first": true},
                {"name": "", "affiliations": "", "email": "", "orcid": ""},
                {"name": "Li Wang", "affiliations": "2", "email": "li@example.org", "corresponding": true, "signoff": true}
              ],
              "affiliations_text": "1. Department A",
              "signoff_author": "Li Wang",
              "signoff_contact": "Department B; li@example.org"
            }
            """
        )

        self.assertEqual(len(author_info["authors"]), 2)
        self.assertEqual(author_info["authors"][0]["order"], 1)
        self.assertTrue(author_info["authors"][0]["equal_first"])
        self.assertTrue(author_info["authors"][1]["corresponding"])
        self.assertEqual(author_info["signoff_author"], "Li Wang")

    def _fixture(self, path: Path) -> None:
        doc = Document()
        doc.add_paragraph("Clinical Study Title")
        doc.add_paragraph("Corresponding author: Jane Smith, Example Hospital, jane@example.org")
        doc.add_paragraph("Abstract")
        doc.add_paragraph("This study evaluates a clinical workflow.")
        doc.add_paragraph("Methods")
        doc.add_paragraph("This was a retrospective single-center cohort study.")
        doc.add_paragraph("Results")
        doc.add_paragraph("Propensity score matching was performed.")
        doc.add_paragraph("Conclusion")
        doc.add_paragraph("The findings require cautious interpretation.")
        doc.save(path)


if __name__ == "__main__":
    unittest.main()
