from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import app
from app import create_journal_selection_session, save_journal_selection_result
from docx import Document
from openpyxl import Workbook, load_workbook
from manuscript_tool.journal_selection import (
    JOURNAL_POOL_XLSX_NAME,
    PROMPT_DOCX_NAME,
    build_selection_task,
    build_openai_responses_payload,
    create_selection_result_docx,
    create_selection_result_xlsx,
    current_materials_status,
    default_assets,
    extract_openai_output_text,
    parse_journal_pool_xlsx,
    parse_prompt_docx,
    save_uploaded_material,
    validate_default_assets,
)


class JournalSelectionTests(unittest.TestCase):
    def test_build_selection_task_contains_required_inputs(self) -> None:
        task = build_selection_task(
            "#55",
            "Association between inflammation and postoperative outcomes",
            "有影响因子即可",
            "已投 Medicine，拒稿；已投 BMC Surgery，在审",
            "这是选刊提示词全文。",
            "| 期刊英文名 | 最新JIF |\n| --- | --- |\n| Medicine | 1.2 |",
            {"prompt_chars": 10, "journal_pool_sheets": 1, "journal_pool_rows": 2},
        )

        self.assertIn("协助我进行选刊", task)
        self.assertIn("不要要求我再上传材料", task)
        self.assertIn("这是选刊提示词全文", task)
        self.assertIn("Medicine", task)
        self.assertIn("项目编号：#55", task)
        self.assertIn("论文英文题目：Association between inflammation and postoperative outcomes", task)
        self.assertIn("分值范围/客户要求：有影响因子即可", task)
        self.assertIn("已投 Medicine，拒稿", task)
        self.assertIn("最终5个首选+2个备选", task)

    def test_build_selection_task_requires_all_frontend_fields(self) -> None:
        with self.assertRaisesRegex(ValueError, "既往投稿期刊及状态"):
            build_selection_task("#55", "A title", "1-2分", "")

    def test_default_assets_report_presence_and_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asset_root = root / "journal_selection"
            asset_root.mkdir()
            (asset_root / PROMPT_DOCX_NAME).write_bytes(b"prompt")
            (asset_root / JOURNAL_POOL_XLSX_NAME).write_bytes(b"pool")

            assets = default_assets(root)
            paths = validate_default_assets(root)

        self.assertEqual(len(assets), 2)
        self.assertTrue(all(item["exists"] for item in assets))
        self.assertEqual({path.name for path in paths}, {PROMPT_DOCX_NAME, JOURNAL_POOL_XLSX_NAME})

    def test_prepare_and_save_result_helpers(self) -> None:
        app.JOURNAL_SELECTION_SESSIONS.clear()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                prepared = create_journal_selection_session(
                    app.resources_dir(),
                    tmp,
                    "#55",
                    "Clinical predictors of wound healing",
                    "1-2分",
                    "无",
                )
                self.assertIn("session_id", prepared)
                self.assertIn("Clinical predictors of wound healing", prepared["task_text"])
                self.assertIn("【选刊提示词全文】", prepared["task_text"])
                self.assertEqual(len(prepared["materials"]), 2)
                self.assertTrue(all(item["parse_status"] == "ok" for item in prepared["materials"]))

                saved = save_journal_selection_result(str(prepared["session_id"]), "最终建议：先投 Medicine。")
                self.assertTrue(saved["saved"])
                self.assertEqual(saved["result_text"], "最终建议：先投 Medicine。")
                self.assertIn("result_docx", saved["downloads"])
                self.assertIn("result_xlsx", saved["downloads"])
            finally:
                app.JOURNAL_SELECTION_SESSIONS.clear()

    def test_save_result_rejects_unknown_session(self) -> None:
        app.JOURNAL_SELECTION_SESSIONS.clear()
        with self.assertRaises(LookupError):
            save_journal_selection_result("missing", "result")

    def test_create_selection_result_docx_converts_markdown_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "result.docx"
            session = {
                "project_id": "#55",
                "english_title": "Clinical predictors",
                "score_requirement": "有影响因子即可",
                "previous_submissions": "无",
            }
            create_selection_result_docx(
                session,
                """
第一部分：论文基础信息表
| 期刊 | IF |
| --- | --- |
| Medicine | 1.2 |

最终裁定
最推荐先投 Medicine。
""",
                output,
            )
            doc = Document(output)

        text = "\n".join(paragraph.text for paragraph in doc.paragraphs)
        self.assertIn("选刊建议 #55", text)
        self.assertIn("最终裁定", text)
        self.assertGreaterEqual(len(doc.tables), 2)
        self.assertEqual(doc.tables[1].cell(1, 0).text, "Medicine")

    def test_create_selection_result_xlsx_splits_tables_into_sheets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "result.xlsx"
            session = {
                "project_id": "#55",
                "english_title": "Clinical predictors",
                "score_requirement": "有影响因子即可",
                "previous_submissions": "无",
            }
            create_selection_result_xlsx(
                session,
                """
第一部分：论文基础信息表
| 项目编号 | 论文英文题目 |
| --- | --- |
| #55 | Clinical predictors |

第四部分：最终5个首选 + 2个备选
| 排序 | 期刊 | 匹配理由 | 主要风险 |
| --- | --- | --- | --- |
| 首选1 | Medicine | 综合医学期刊，能承接较长的临床回顾性研究说明 | 需要复核最新影响因子和单位认可情况 |

最终裁定
最推荐先投 Medicine。
""",
                output,
            )
            workbook = load_workbook(output)

        self.assertIn("任务信息", workbook.sheetnames)
        self.assertIn("文本与裁定", workbook.sheetnames)
        table_sheets = [name for name in workbook.sheetnames if name.startswith(("01_", "02_"))]
        self.assertEqual(len(table_sheets), 2)
        final_sheet = workbook[table_sheets[-1]]
        self.assertEqual(final_sheet["A1"].value, "排序")
        self.assertEqual(final_sheet["B2"].value, "Medicine")
        self.assertEqual(final_sheet.freeze_panes, "A2")
        self.assertTrue(final_sheet.auto_filter.ref)
        self.assertTrue(final_sheet["C2"].alignment.wrap_text)

    def test_openai_payload_uses_text_only_by_default(self) -> None:
        payload = build_openai_responses_payload("gpt-5.5", "协助我进行选刊")

        content = payload["input"][0]["content"]
        self.assertEqual(payload["model"], "gpt-5.5")
        self.assertEqual(len(content), 1)
        self.assertEqual(content[0]["type"], "input_text")
        self.assertNotIn("input_file", str(payload))

    def test_extract_openai_output_text_falls_back_to_output_parts(self) -> None:
        text = extract_openai_output_text(
            {
                "output": [
                    {
                        "content": [
                            {"type": "output_text", "text": "第一部分"},
                            {"type": "output_text", "text": "最终裁定"},
                        ]
                    }
                ]
            }
        )

        self.assertEqual(text, "第一部分\n\n最终裁定")

    def test_parse_prompt_docx_preserves_paragraphs_and_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "prompt.docx"
            doc = Document()
            doc.add_paragraph("规则一")
            table = doc.add_table(rows=2, cols=2)
            table.cell(0, 0).text = "字段"
            table.cell(0, 1).text = "要求"
            table.cell(1, 0).text = "最终推荐"
            table.cell(1, 1).text = "5+2"
            doc.save(path)
            text, meta = parse_prompt_docx(path)

        self.assertIn("规则一", text)
        self.assertIn("| 字段 | 要求 |", text)
        self.assertEqual(meta["paragraphs"], 1)
        self.assertEqual(meta["tables"], 1)

    def test_parse_journal_pool_xlsx_reads_multiple_sheets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pool.xlsx"
            workbook = Workbook()
            ws = workbook.active
            ws.title = "友好期刊池"
            ws.append(["期刊英文名", "最新JIF"])
            ws.append(["Medicine", 1.2])
            second = workbook.create_sheet("筛选口径与汇总")
            second.append(["使用原则", "优先友好池"])
            workbook.save(path)
            text, meta = parse_journal_pool_xlsx(path)

        self.assertIn("## Sheet: 友好期刊池", text)
        self.assertIn("Medicine", text)
        self.assertIn("1.2", text)
        self.assertEqual(meta["sheet_count"], 2)
        self.assertEqual(meta["total_rows"], 3)

    def test_save_uploaded_material_persists_and_status_uses_uploaded_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            prompt = Document()
            prompt.add_paragraph("用户上传提示词")
            prompt_path = Path(tmp) / "uploaded.docx"
            prompt.save(prompt_path)
            pool_path = Path(tmp) / "pool.xlsx"
            workbook = Workbook()
            workbook.active.append(["期刊英文名"])
            workbook.active.append(["Medicine"])
            workbook.save(pool_path)

            save_uploaded_material(tmp, "prompt_docx", "uploaded.docx", prompt_path.read_bytes())
            save_uploaded_material(tmp, "journal_pool_xlsx", "pool.xlsx", pool_path.read_bytes())
            status = current_materials_status(app.resources_dir(), tmp)

        self.assertTrue(status["ready"])
        self.assertTrue(all(item["source"] == "uploaded" for item in status["materials"]))

    def test_history_keeps_recent_ten_and_restores_for_word_generation(self) -> None:
        app.JOURNAL_SELECTION_SESSIONS.clear()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "resources"
            data_root = Path(tmp) / "data"
            _write_selection_resources(root)
            session_ids = []
            try:
                for index in range(11):
                    prepared = create_journal_selection_session(
                        root,
                        data_root,
                        f"#{index}",
                        f"Clinical predictors {index}",
                        "1-2分",
                        "无",
                    )
                    session_ids.append(str(prepared["session_id"]))

                history = app.list_journal_selection_history(data_root)
                items = history["items"]
                self.assertEqual(len(items), 10)
                self.assertEqual(items[0]["project_id"], "#10")
                self.assertNotIn(session_ids[0], {item["session_id"] for item in items})

                app.JOURNAL_SELECTION_SESSIONS.clear()
                saved = save_journal_selection_result(session_ids[-1], "最终裁定：先投 Medicine。", "手动辅助", data_root)
                self.assertIn("result_docx", saved["downloads"])
                self.assertIn("result_xlsx", saved["downloads"])

                updated = app.list_journal_selection_history(data_root)["items"][0]
                self.assertEqual(updated["session_id"], session_ids[-1])
                self.assertTrue(updated["has_result_docx"])
                self.assertTrue(updated["has_result_xlsx"])
                self.assertTrue(Path(str(updated["result_docx_path"])).exists())
                xlsx_path = Path(str(updated["result_xlsx_path"]))
                self.assertTrue(xlsx_path.exists())

                xlsx_path.unlink()
                backfilled = app.list_journal_selection_history(data_root)["items"][0]
                self.assertTrue(backfilled["has_result_xlsx"])
                self.assertTrue(Path(str(backfilled["result_xlsx_path"])).exists())
                self.assertIn("result_xlsx", backfilled["downloads"])
            finally:
                app.JOURNAL_SELECTION_SESSIONS.clear()

def _write_selection_resources(root: Path) -> None:
    asset_root = root / "journal_selection"
    asset_root.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_paragraph("选刊规则：输出最终5+2。")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "字段"
    table.cell(0, 1).text = "要求"
    table.cell(1, 0).text = "最终裁定"
    table.cell(1, 1).text = "必须给出"
    doc.save(asset_root / PROMPT_DOCX_NAME)

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "友好期刊池"
    worksheet.append(["期刊英文名", "最新JIF"])
    worksheet.append(["Medicine", 1.4])
    workbook.save(asset_root / JOURNAL_POOL_XLSX_NAME)


if __name__ == "__main__":
    unittest.main()
