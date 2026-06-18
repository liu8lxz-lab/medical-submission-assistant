from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from docx import Document
from lxml import etree

from manuscript_tool.docx_processor import create_clean_docx, create_review_docx, extract_manuscript
from manuscript_tool.policy import normalize_suggestions

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


class DocxProcessorTests(unittest.TestCase):
    def test_extract_and_generate_outputs_respect_protected_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "fixture.docx"
            clean = root / "clean.docx"
            review = root / "review.docx"
            self._fixture(source)

            analysis = extract_manuscript(source)
            self.assertGreaterEqual(len(analysis["abstract"]), 1)
            self.assertGreaterEqual(len(analysis["protected_items"]), 2)

            suggestions = normalize_suggestions(
                [
                    {
                        "id": "S001",
                        "section": "abstract",
                        "location": "Abstract paragraph 1",
                        "issue_type": "length_limit",
                        "severity": "medium",
                        "original_text": "This study evaluates a local workflow.",
                        "suggested_text": "This study evaluates a local manuscript submission workflow.",
                        "allow_clean_edit": True,
                        "comment": "摘要需更明确说明研究对象。",
                        "rationale": "Author guidelines require a structured, specific abstract.",
                    },
                    {
                        "id": "S002",
                        "section": "figure/table",
                        "location": "Figure 1",
                        "issue_type": "figure_table_check",
                        "severity": "high",
                        "original_text": "Figure 1. Workflow accuracy.",
                        "suggested_text": "Figure 1. Revised caption.",
                        "allow_clean_edit": True,
                        "comment": "图题只能提醒作者核对，不能自动修改。",
                    },
                    {
                        "id": "S003",
                        "section": "references",
                        "location": "References",
                        "issue_type": "reference_check",
                        "severity": "low",
                        "original_text": "1. Smith J. Example.",
                        "suggested_text": "1. Smith J. Example. doi:10.0000/example",
                        "allow_clean_edit": True,
                        "comment": "参考文献默认只检查，不自动修改。",
                    },
                ]
            )
            create_clean_docx(source, clean, suggestions, {"S001", "S002", "S003"})
            create_review_docx(source, review, suggestions, {"S001", "S002", "S003"})

            clean_doc = Document(clean)
            clean_text = "\n".join(paragraph.text for paragraph in clean_doc.paragraphs)
            self.assertIn("local manuscript submission workflow", clean_text)
            self.assertIn("Figure 1. Workflow accuracy.", clean_text)
            self.assertIn("1. Smith J. Example.", clean_text)
            self.assertNotIn("Revised caption", clean_text)
            self.assertNotIn("doi:10.0000/example", clean_text)

            with zipfile.ZipFile(clean) as archive:
                names = set(archive.namelist())
                self.assertNotIn("word/comments.xml", names)
                document_xml = archive.read("word/document.xml").decode("utf-8")
                self.assertNotIn("<w:ins", document_xml)
                self.assertNotIn("<w:del", document_xml)

            with zipfile.ZipFile(review) as archive:
                names = set(archive.namelist())
                self.assertIn("word/comments.xml", names)
                document_xml = archive.read("word/document.xml").decode("utf-8")
                comments_xml = archive.read("word/comments.xml").decode("utf-8")
                self.assertIn("<w:ins", document_xml)
                self.assertIn("<w:del", document_xml)
                self.assertIn("commentReference", document_xml)
                self.assertIn("图题只能提醒作者核对", comments_xml)
                self.assertIn("参考文献默认只检查", comments_xml)

    def test_missing_declaration_can_be_inserted_when_selected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "fixture.docx"
            clean = root / "clean.docx"
            self._fixture(source)
            suggestions = normalize_suggestions(
                [
                    {
                        "id": "S004",
                        "section": "declarations",
                        "location": "Declarations",
                        "issue_type": "missing_statement",
                        "severity": "high",
                        "original_text": "",
                        "suggested_text": "Data availability: Data are available from the corresponding author upon reasonable request.",
                        "allow_clean_edit": True,
                        "comment": "缺少数据可用性声明。",
                    }
                ]
            )
            create_clean_docx(source, clean, suggestions, {"S004"})
            clean_text = "\n".join(paragraph.text for paragraph in Document(clean).paragraphs)
            self.assertIn("Data availability", clean_text)
            self.assertLess(clean_text.index("Data availability"), clean_text.index("References"))

    def test_clean_output_strips_existing_comments_and_revisions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "fixture.docx"
            marked = root / "marked.docx"
            clean = root / "clean.docx"
            self._fixture(source)
            suggestions = normalize_suggestions(
                [
                    {
                        "id": "S005",
                        "section": "abstract",
                        "location": "Abstract paragraph 1",
                        "issue_type": "length_limit",
                        "severity": "medium",
                        "original_text": "This study evaluates a local workflow.",
                        "suggested_text": "This study evaluates a local manuscript submission workflow.",
                        "allow_clean_edit": True,
                        "comment": "摘要需更明确。",
                    }
                ]
            )
            create_review_docx(source, marked, suggestions, {"S005"})
            create_clean_docx(marked, clean, [], set())

            with zipfile.ZipFile(clean) as archive:
                names = set(archive.namelist())
                self.assertNotIn("word/comments.xml", names)
                document_xml = archive.read("word/document.xml").decode("utf-8")
                self.assertNotIn("<w:ins", document_xml)
                self.assertNotIn("<w:del", document_xml)
                self.assertNotIn("commentReference", document_xml)
            clean_text = "\n".join(paragraph.text for paragraph in Document(clean).paragraphs)
            self.assertIn("local manuscript submission workflow", clean_text)

    def test_general_formatting_rules_are_applied(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root_dir = Path(tmp)
            source = root_dir / "fixture.docx"
            clean = root_dir / "clean.docx"
            review = root_dir / "review.docx"
            self._fixture(source)

            create_clean_docx(source, clean, [], set())
            create_review_docx(source, review, [], set())

            clean_text = "\n".join(paragraph.text for paragraph in Document(clean).paragraphs)
            self.assertIn("1. Introduction", clean_text)
            self.assertIn("2. Methods", clean_text)
            self.assertIn("3. Conclusion", clean_text)

            with zipfile.ZipFile(clean) as archive:
                names = set(archive.namelist())
                self.assertTrue(any(name.startswith("word/footer") for name in names))
                document_xml = archive.read("word/document.xml")
                root = etree.fromstring(document_xml)
                self.assertTrue(root.xpath("//w:sectPr/w:lnNumType[@w:countBy='1']", namespaces=NS))
                self.assertTrue(root.xpath("//w:rFonts[@w:ascii='Times New Roman']", namespaces=NS))
                self.assertTrue(root.xpath("//w:sz[@w:val='20']", namespaces=NS))
                self.assertTrue(root.xpath("//w:tbl//w:sz[@w:val='18']", namespaces=NS))
                self.assertTrue(root.xpath("//w:tblBorders/w:top[@w:sz='12']", namespaces=NS))
                self.assertTrue(root.xpath("//w:tblBorders/w:bottom[@w:sz='12']", namespaces=NS))
                self.assertTrue(root.xpath("//w:pPr/w:spacing[@w:line='360']", namespaces=NS))
                body_paragraph = _paragraph_containing(root, "The manuscript includes a figure and references.")
                self.assertIsNotNone(body_paragraph)
                self.assertEqual(_first_line_chars(body_paragraph), "150")
                abstract_paragraph = _paragraph_containing(root, "This study evaluates a local workflow.")
                self.assertIsNotNone(abstract_paragraph)
                self.assertIsNone(_first_line_chars(abstract_paragraph))
                footer_xml = b"\n".join(archive.read(name) for name in names if name.startswith("word/footer"))
                self.assertIn(b" PAGE ", footer_xml)

            with zipfile.ZipFile(review) as archive:
                document_xml = archive.read("word/document.xml").decode("utf-8")
                self.assertIn("lnNumType", document_xml)
                self.assertIn("footerReference", document_xml)

    def _fixture(self, path: Path) -> None:
        doc = Document()
        doc.add_paragraph("A Local Submission Workflow Study")
        doc.add_paragraph("Authors: A. Researcher")
        doc.add_paragraph("Abstract")
        doc.add_paragraph("This study evaluates a local workflow.")
        doc.add_paragraph("Keywords: manuscript; journal; compliance")
        doc.add_paragraph("Introduction")
        doc.add_paragraph("The manuscript includes a figure and references.")
        doc.add_paragraph("Methods")
        doc.add_paragraph("We tested the manuscript assistant.")
        doc.add_paragraph("Figure 1. Workflow accuracy.")
        doc.add_paragraph("Table 1. Submission checks.")
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Check"
        table.cell(0, 1).text = "Status"
        table.cell(1, 0).text = "Abstract"
        table.cell(1, 1).text = "Needs review"
        doc.add_paragraph("Conclusion")
        doc.add_paragraph("The tool is usable.")
        doc.add_paragraph("References")
        doc.add_paragraph("1. Smith J. Example.")
        doc.save(path)


def _paragraph_containing(root: etree._Element, text: str) -> etree._Element | None:
    for paragraph in root.xpath("//w:body/w:p", namespaces=NS):
        paragraph_text = "".join(paragraph.xpath(".//w:t/text()", namespaces=NS))
        if text in paragraph_text:
            return paragraph
    return None


def _first_line_chars(paragraph: etree._Element | None) -> str | None:
    if paragraph is None:
        return None
    values = paragraph.xpath("./w:pPr/w:ind/@w:firstLineChars", namespaces=NS)
    return values[0] if values else None


if __name__ == "__main__":
    unittest.main()
