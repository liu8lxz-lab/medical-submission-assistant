"""Journal selection task preparation for the local web app."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import openpyxl
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side


ASSET_DIRNAME = "journal_selection"
PROMPT_DOCX_NAME = "选刊提示词V1.docx"
JOURNAL_POOL_XLSX_NAME = "友好期刊池_V1.0_含平台系统预警.xlsx"
OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
MATERIALS_META_NAME = "materials.json"
STORED_PROMPT_NAME = "selection_prompt.docx"
STORED_POOL_XLSX_NAME = "journal_pool.xlsx"
STORED_POOL_XLSM_NAME = "journal_pool.xlsm"
MAX_TASK_TEXT_CHARS = 1_000_000
EXCEL_HEADER_FILL = "25635A"
EXCEL_LIGHT_FILL = "E8F3F1"
EXCEL_BORDER = "D8DEE8"


def assets_dir(resources_root: str | Path) -> Path:
    return Path(resources_root) / ASSET_DIRNAME


def material_store_dir(data_root: str | Path) -> Path:
    return Path(data_root) / ASSET_DIRNAME


def default_assets(resources_root: str | Path) -> list[dict[str, Any]]:
    root = assets_dir(resources_root)
    return [
        _asset_info(root / PROMPT_DOCX_NAME, "prompt_docx", "选刊提示词"),
        _asset_info(root / JOURNAL_POOL_XLSX_NAME, "journal_pool_xlsx", "友好期刊池"),
    ]


def validate_default_assets(resources_root: str | Path) -> list[Path]:
    assets = default_assets(resources_root)
    missing = [str(item["filename"]) for item in assets if not item["exists"]]
    if missing:
        raise ValueError(f"缺少内置选刊文件：{', '.join(missing)}")
    return [Path(str(item["path"])) for item in assets]


def save_uploaded_material(data_root: str | Path, material_id: str, filename: str, data: bytes) -> dict[str, Any]:
    filename = Path(filename).name
    if not data:
        raise ValueError(f"{filename or '上传文件'} 为空。")
    store = material_store_dir(data_root)
    store.mkdir(parents=True, exist_ok=True)
    metadata = _read_material_metadata(store)
    uploaded_at = datetime.now(timezone.utc).isoformat()
    if material_id == "prompt_docx":
        if not filename.lower().endswith(".docx"):
            raise ValueError("选刊提示词仅支持 .docx。")
        target = store / STORED_PROMPT_NAME
    elif material_id == "journal_pool_xlsx":
        suffix = Path(filename).suffix.lower()
        if suffix == ".xls":
            raise ValueError("友好期刊池暂不支持旧版 .xls，请另存为 .xlsx 或 .xlsm 后上传。")
        if suffix not in {".xlsx", ".xlsm"}:
            raise ValueError("友好期刊池仅支持 .xlsx 或 .xlsm。")
        target = store / (STORED_POOL_XLSM_NAME if suffix == ".xlsm" else STORED_POOL_XLSX_NAME)
        other = store / (STORED_POOL_XLSX_NAME if target.name == STORED_POOL_XLSM_NAME else STORED_POOL_XLSM_NAME)
        if other.exists():
            other.unlink()
    else:
        raise ValueError(f"未知材料类型：{material_id}")
    target.write_bytes(data)
    metadata[material_id] = {
        "original_filename": filename,
        "stored_filename": target.name,
        "uploaded_at": uploaded_at,
    }
    _write_material_metadata(store, metadata)
    return material_status(Path(), data_root, material_id, target, metadata.get(material_id, {}), "uploaded")


def copy_uploaded_material(data_root: str | Path, material_id: str, filename: str, source_path: str | Path) -> dict[str, Any]:
    return save_uploaded_material(data_root, material_id, filename, Path(source_path).read_bytes())


def current_materials_status(resources_root: str | Path, data_root: str | Path) -> dict[str, Any]:
    store = material_store_dir(data_root)
    metadata = _read_material_metadata(store)
    materials = []
    for material_id, fallback_name, label in (
        ("prompt_docx", PROMPT_DOCX_NAME, "选刊提示词"),
        ("journal_pool_xlsx", JOURNAL_POOL_XLSX_NAME, "友好期刊池"),
    ):
        path, source, meta = _effective_material_path(resources_root, store, metadata, material_id, fallback_name)
        materials.append(material_status(resources_root, data_root, material_id, path, meta, source, label))
    return {"materials": materials, "ready": all(item["exists"] and item["parse_status"] == "ok" for item in materials)}


def load_material_bundle(resources_root: str | Path, data_root: str | Path) -> dict[str, Any]:
    status = current_materials_status(resources_root, data_root)
    prompt_item = next(item for item in status["materials"] if item["id"] == "prompt_docx")
    pool_item = next(item for item in status["materials"] if item["id"] == "journal_pool_xlsx")
    if prompt_item["parse_status"] != "ok":
        raise ValueError(f"选刊提示词解析失败：{prompt_item.get('parse_error') or '未知错误'}")
    if pool_item["parse_status"] != "ok":
        raise ValueError(f"友好期刊池解析失败：{pool_item.get('parse_error') or '未知错误'}")
    prompt_text, prompt_meta = parse_prompt_docx(prompt_item["path"])
    pool_text, pool_meta = parse_journal_pool_xlsx(pool_item["path"])
    return {
        "prompt_text": prompt_text,
        "journal_pool_text": pool_text,
        "status": status,
        "summary": {
            "prompt_chars": prompt_meta["chars"],
            "journal_pool_sheets": pool_meta["sheet_count"],
            "journal_pool_rows": pool_meta["total_rows"],
        },
    }


def material_status(
    resources_root: str | Path,
    data_root: str | Path,
    material_id: str,
    path: str | Path,
    metadata: dict[str, Any],
    source: str,
    label: str | None = None,
) -> dict[str, Any]:
    path = Path(path)
    label = label or ("选刊提示词" if material_id == "prompt_docx" else "友好期刊池")
    info: dict[str, Any] = {
        "id": material_id,
        "label": label,
        "filename": str(metadata.get("original_filename") or path.name),
        "stored_filename": path.name,
        "path": str(path.resolve()) if path.exists() else str(path),
        "source": source,
        "uploaded_at": str(metadata.get("uploaded_at") or ""),
        "exists": path.exists(),
        "size": path.stat().st_size if path.exists() else 0,
        "parse_status": "missing",
    }
    if not path.exists():
        return info
    try:
        if material_id == "prompt_docx":
            _, meta = parse_prompt_docx(path)
            info.update({"parse_status": "ok", "chars": meta["chars"], "paragraphs": meta["paragraphs"], "tables": meta["tables"]})
        else:
            _, meta = parse_journal_pool_xlsx(path)
            info.update(
                {
                    "parse_status": "ok",
                    "sheet_count": meta["sheet_count"],
                    "total_rows": meta["total_rows"],
                    "sheets": meta["sheets"],
                }
            )
    except Exception as exc:
        info.update({"parse_status": "error", "parse_error": str(exc)})
    return info


def parse_prompt_docx(path: str | Path) -> tuple[str, dict[str, Any]]:
    document = Document(path)
    chunks: list[str] = []
    paragraphs = 0
    tables = 0
    for block in _iter_docx_blocks(document):
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if text:
                chunks.append(text)
                paragraphs += 1
        elif isinstance(block, Table):
            table_text = _docx_table_to_markdown(block)
            if table_text:
                chunks.append(table_text)
                tables += 1
    text = "\n\n".join(chunks).strip()
    if not text:
        raise ValueError("DOCX 未解析到有效文本。")
    return text, {"chars": len(text), "paragraphs": paragraphs, "tables": tables}


def parse_journal_pool_xlsx(path: str | Path) -> tuple[str, dict[str, Any]]:
    suffix = Path(path).suffix.lower()
    if suffix == ".xls":
        raise ValueError("暂不支持旧版 .xls，请另存为 .xlsx 或 .xlsm。")
    if suffix not in {".xlsx", ".xlsm"}:
        raise ValueError("友好期刊池仅支持 .xlsx 或 .xlsm。")
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    chunks: list[str] = []
    sheet_meta: list[dict[str, Any]] = []
    total_rows = 0
    for worksheet in workbook.worksheets:
        rows = _worksheet_values(worksheet)
        non_empty_rows = len(rows)
        total_rows += non_empty_rows
        sheet_meta.append({"name": worksheet.title, "rows": non_empty_rows, "columns": max((len(row) for row in rows), default=0)})
        chunks.append(f"## Sheet: {worksheet.title}")
        if rows:
            chunks.append(_rows_to_markdown_table(rows))
        else:
            chunks.append("（空 sheet）")
    workbook.close()
    if total_rows == 0:
        raise ValueError("XLSX 未解析到有效表格内容。")
    text = "\n\n".join(chunks).strip()
    return text, {"sheet_count": len(sheet_meta), "total_rows": total_rows, "sheets": sheet_meta}


def build_selection_task(
    project_id: str,
    english_title: str,
    score_requirement: str,
    previous_submissions: str,
    prompt_text: str = "",
    journal_pool_text: str = "",
    material_summary: dict[str, Any] | None = None,
) -> str:
    project_id = project_id.strip()
    english_title = english_title.strip()
    score_requirement = score_requirement.strip()
    previous_submissions = previous_submissions.strip()
    missing = []
    if not project_id:
        missing.append("项目编号")
    if not english_title:
        missing.append("论文英文题目")
    if not score_requirement:
        missing.append("分值范围/客户要求")
    if not previous_submissions:
        missing.append("既往投稿期刊及状态")
    if missing:
        raise ValueError(f"请填写：{'、'.join(missing)}。如无既往投稿，请填写“无”。")

    material_summary = material_summary or {}
    task = f"""
协助我进行选刊

请基于下方【选刊提示词全文】、【友好期刊池解析文本】和【项目信息】输出中文选刊建议。不要要求我再上传材料；所有选刊规则和期刊池数据都已经嵌入在本消息中。

【项目信息】
项目编号：{project_id}
论文英文题目：{english_title}
分值范围/客户要求：{score_requirement}
既往投稿期刊及状态：
{previous_submissions}

【材料解析摘要】
选刊提示词字数：{material_summary.get("prompt_chars", "未统计")}
友好期刊池 sheet 数：{material_summary.get("journal_pool_sheets", "未统计")}
友好期刊池总行数：{material_summary.get("journal_pool_rows", "未统计")}

【选刊提示词全文】
{prompt_text.strip() or "（未提供选刊提示词全文）"}

【友好期刊池解析文本】
{journal_pool_text.strip() or "（未提供友好期刊池解析文本）"}

【最终输出要求】
请严格按选刊提示词中的结构输出：论文基础信息表、既往投稿状态与处理、按投稿系统/平台分组推荐候选期刊、最终5个首选+2个备选、最终裁定。请体现影响因子、出版品牌/集团、投稿系统/平台、是否友好池、既往录用、预警风险、匹配理由和主要风险。
""".strip()
    if len(task) > MAX_TASK_TEXT_CHARS:
        raise ValueError(f"完整任务文本过长（{len(task)} 字符），请精简期刊池后重试。")
    return task


def create_selection_result_docx(session: dict[str, Any], result_text: str, output_path: str | Path, mode_label: str = "手动辅助") -> None:
    result_text = result_text.strip()
    if not result_text:
        raise ValueError("empty result")
    doc = Document()
    title = str(session.get("project_id") or "选刊结果").strip()
    doc.add_heading(f"选刊建议 {title}".strip(), level=1)
    meta = doc.add_table(rows=5, cols=2)
    meta.style = "Table Grid"
    rows = [
        ("运行模式", mode_label),
        ("项目编号", str(session.get("project_id") or "")),
        ("论文英文题目", str(session.get("english_title") or "")),
        ("分值范围/客户要求", str(session.get("score_requirement") or "")),
        ("既往投稿期刊及状态", str(session.get("previous_submissions") or "")),
    ]
    for row, (key, value) in zip(meta.rows, rows):
        row.cells[0].text = key
        row.cells[1].text = value
    doc.add_paragraph()
    doc.add_heading("GPT 返回的选刊建议", level=2)
    _append_markdownish_content(doc, result_text)
    doc.save(output_path)


def create_selection_result_xlsx(session: dict[str, Any], result_text: str, output_path: str | Path, mode_label: str = "手动辅助") -> None:
    result_text = result_text.strip()
    if not result_text:
        raise ValueError("empty result")
    workbook = openpyxl.Workbook()
    info_sheet = workbook.active
    info_sheet.title = "任务信息"
    info_rows = [
        ("运行模式", mode_label),
        ("项目编号", str(session.get("project_id") or "")),
        ("论文英文题目", str(session.get("english_title") or "")),
        ("分值范围/客户要求", str(session.get("score_requirement") or "")),
        ("既往投稿期刊及状态", str(session.get("previous_submissions") or "")),
    ]
    info_sheet.append(["字段", "内容"])
    for row in info_rows:
        info_sheet.append(list(row))
    _format_excel_table_sheet(info_sheet)
    info_sheet.column_dimensions["A"].width = 22
    info_sheet.column_dimensions["B"].width = 80

    text_sheet = workbook.create_sheet("文本与裁定")
    text_sheet.append(["序号", "类型", "内容"])
    blocks = _markdownish_blocks(result_text)
    text_index = 1
    table_index = 0
    used_names = set(workbook.sheetnames)
    last_heading = ""
    last_text_context = ""
    for block in blocks:
        block_type = str(block["type"])
        if block_type == "heading":
            last_heading = str(block["text"])
            last_text_context = last_heading
            text_sheet.append([text_index, "标题", last_heading])
            text_index += 1
            continue
        if block_type == "table":
            rows = block["rows"]
            if not isinstance(rows, list) or not rows:
                continue
            table_index += 1
            label = last_heading or last_text_context or "表格"
            sheet_name = _unique_sheet_name(f"{table_index:02d}_{label}", used_names)
            used_names.add(sheet_name)
            table_sheet = workbook.create_sheet(sheet_name)
            _write_excel_rows(table_sheet, rows)
            _format_excel_table_sheet(table_sheet)
            text_sheet.append([text_index, "表格", f"{label}（详见 sheet：{sheet_name}）"])
            text_index += 1
            continue
        text = str(block["text"])
        text_sheet.append([text_index, "正文", text])
        text_index += 1
        if text and len(text) <= 60:
            last_text_context = text
    if text_index == 1:
        text_sheet.append([1, "正文", result_text])
    _format_text_sheet(text_sheet)
    workbook.save(output_path)


def run_openai_selection(api_key: str, model: str, task_text: str, timeout: int = 180) -> tuple[str, dict[str, Any]]:
    api_key = api_key.strip()
    model = model.strip()
    if not api_key:
        raise ValueError("请填写 OpenAI API key。")
    if not model:
        raise ValueError("请填写模型名称。")
    payload = build_openai_responses_payload(model, task_text)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        OPENAI_RESPONSES_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(_openai_error_message(exc.code, error_body)) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"OpenAI API 连接失败：{exc.reason}") from exc
    data = json.loads(raw)
    output_text = extract_openai_output_text(data)
    if not output_text:
        raise RuntimeError("OpenAI API 未返回可用文本。")
    return output_text, data


def build_openai_responses_payload(model: str, task_text: str) -> dict[str, Any]:
    content: list[dict[str, Any]] = [{"type": "input_text", "text": task_text}]
    return {"model": model.strip(), "input": [{"role": "user", "content": content}]}


def extract_openai_output_text(response: dict[str, Any]) -> str:
    direct = response.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    chunks: list[str] = []
    output = response.get("output", [])
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict):
                continue
            content = item.get("content", [])
            if not isinstance(content, list):
                continue
            for part in content:
                if not isinstance(part, dict):
                    continue
                text = part.get("text")
                if isinstance(text, str) and text.strip():
                    chunks.append(text.strip())
    return "\n\n".join(chunks).strip()


def _asset_info(path: Path, asset_id: str, label: str) -> dict[str, Any]:
    exists = path.exists()
    return {
        "id": asset_id,
        "label": label,
        "filename": path.name,
        "path": str(path.resolve()),
        "exists": exists,
        "size": path.stat().st_size if exists else 0,
    }


def _read_material_metadata(store: Path) -> dict[str, Any]:
    path = store / MATERIALS_META_NAME
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_material_metadata(store: Path, metadata: dict[str, Any]) -> None:
    store.mkdir(parents=True, exist_ok=True)
    (store / MATERIALS_META_NAME).write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")


def _effective_material_path(
    resources_root: str | Path,
    store: Path,
    metadata: dict[str, Any],
    material_id: str,
    fallback_name: str,
) -> tuple[Path, str, dict[str, Any]]:
    meta = metadata.get(material_id, {})
    if isinstance(meta, dict):
        stored_filename = str(meta.get("stored_filename") or "")
        candidate = store / stored_filename if stored_filename else Path()
        if stored_filename and candidate.exists():
            return candidate, "uploaded", meta
    if material_id == "journal_pool_xlsx":
        for filename in (STORED_POOL_XLSX_NAME, STORED_POOL_XLSM_NAME):
            candidate = store / filename
            if candidate.exists():
                return candidate, "uploaded", meta if isinstance(meta, dict) else {}
    candidate = store / STORED_PROMPT_NAME if material_id == "prompt_docx" else Path()
    if material_id == "prompt_docx" and candidate.exists():
        return candidate, "uploaded", meta if isinstance(meta, dict) else {}
    return assets_dir(resources_root) / fallback_name, "built_in", {}


def _iter_docx_blocks(document: Document):
    for child in document.element.body.iterchildren():
        if child.tag.endswith("}p"):
            yield Paragraph(child, document)
        elif child.tag.endswith("}tbl"):
            yield Table(child, document)


def _docx_table_to_markdown(table: Table) -> str:
    rows = [[cell.text.replace("\n", " ").strip() for cell in row.cells] for row in table.rows]
    rows = [row for row in rows if any(cell for cell in row)]
    return _rows_to_markdown_table(rows)


def _worksheet_values(worksheet) -> list[list[str]]:
    rows = []
    for values in worksheet.iter_rows(values_only=True):
        row = [_format_cell(value) for value in values]
        while row and not row[-1]:
            row.pop()
        if any(row):
            rows.append(row)
    return rows


def _rows_to_markdown_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    normalized = [row + [""] * (width - len(row)) for row in rows]
    header = [_escape_table_cell(cell or f"列{index + 1}") for index, cell in enumerate(normalized[0])]
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in range(width)) + " |"]
    for row in normalized[1:]:
        lines.append("| " + " | ".join(_escape_table_cell(cell) for cell in row) + " |")
    if len(normalized) == 1:
        lines.append("| " + " | ".join("" for _ in range(width)) + " |")
    return "\n".join(lines)


def _format_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:g}"
    return str(value).strip()


def _escape_table_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip()


def _append_markdownish_content(doc: Document, text: str) -> None:
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index].rstrip()
        if not line.strip():
            index += 1
            continue
        if _looks_like_table_row(line):
            table_lines = []
            while index < len(lines) and _looks_like_table_row(lines[index]):
                table_lines.append(lines[index].strip())
                index += 1
            _append_table(doc, table_lines)
            continue
        heading = _heading_level(line)
        if heading:
            level, content = heading
            doc.add_heading(content, level=level)
        elif line.lstrip().startswith(("- ", "* ")):
            doc.add_paragraph(line.lstrip()[2:].strip(), style="List Bullet")
        elif _numbered_line(line):
            doc.add_paragraph(line.strip(), style="List Number")
        else:
            doc.add_paragraph(line.strip())
        index += 1


def _markdownish_blocks(text: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index].rstrip()
        if not line.strip():
            index += 1
            continue
        if _looks_like_table_row(line):
            table_lines = []
            while index < len(lines) and _looks_like_table_row(lines[index]):
                table_lines.append(lines[index].strip())
                index += 1
            rows = _table_lines_to_rows(table_lines)
            if rows:
                blocks.append({"type": "table", "rows": rows})
            continue
        heading = _heading_level(line)
        if heading:
            _, content = heading
            blocks.append({"type": "heading", "text": content})
        elif line.lstrip().startswith(("- ", "* ")):
            blocks.append({"type": "text", "text": line.lstrip()[2:].strip()})
        else:
            blocks.append({"type": "text", "text": line.strip()})
        index += 1
    return blocks


def _looks_like_table_row(line: str) -> bool:
    stripped = line.strip()
    return stripped.count("|") >= 2


def _append_table(doc: Document, table_lines: list[str]) -> None:
    rows = _table_lines_to_rows(table_lines)
    if not rows:
        return
    width = max(len(row) for row in rows)
    table = doc.add_table(rows=len(rows), cols=width)
    table.style = "Table Grid"
    for row_index, row in enumerate(rows):
        for col_index in range(width):
            table.cell(row_index, col_index).text = row[col_index] if col_index < len(row) else ""
    doc.add_paragraph()


def _table_lines_to_rows(table_lines: list[str]) -> list[list[str]]:
    rows = [_split_table_row(line) for line in table_lines if not _is_separator_row(line)]
    return [row for row in rows if row]


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip().strip("|")
    return [cell.strip() for cell in stripped.split("|")]


def _is_separator_row(line: str) -> bool:
    cells = _split_table_row(line)
    return bool(cells) and all(cell and set(cell.replace(":", "").strip()) <= {"-"} for cell in cells)


def _heading_level(line: str) -> tuple[int, str] | None:
    stripped = line.strip()
    if stripped.startswith("#"):
        marks = len(stripped) - len(stripped.lstrip("#"))
        content = stripped[marks:].strip()
        if content:
            return min(max(marks, 1), 3), content
    for prefix in ("第一部分", "第二部分", "第三部分", "第四部分", "第五部分", "最终裁定"):
        if stripped.startswith(prefix):
            return 2, stripped
    return None


def _numbered_line(line: str) -> bool:
    return re.match(r"^\s*\d+[.)、]\s+", line) is not None


def _write_excel_rows(worksheet, rows: list[list[str]]) -> None:
    width = max((len(row) for row in rows), default=0)
    for row in rows:
        worksheet.append(row + [""] * (width - len(row)))


def _format_excel_table_sheet(worksheet) -> None:
    max_row = worksheet.max_row
    max_column = worksheet.max_column
    if max_row < 1 or max_column < 1:
        return
    header_fill = PatternFill("solid", fgColor=EXCEL_HEADER_FILL)
    header_font = Font(bold=True, color="FFFFFF")
    light_fill = PatternFill("solid", fgColor=EXCEL_LIGHT_FILL)
    side = Side(style="thin", color=EXCEL_BORDER)
    border = Border(left=side, right=side, top=side, bottom=side)
    for row in worksheet.iter_rows(min_row=1, max_row=max_row, max_col=max_column):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            cell.border = border
            if cell.row == 1:
                cell.fill = header_fill
                cell.font = header_font
            elif cell.row % 2 == 0:
                cell.fill = light_fill
    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions
    _apply_excel_column_widths(worksheet)


def _format_text_sheet(worksheet) -> None:
    _format_excel_table_sheet(worksheet)
    worksheet.column_dimensions["A"].width = 10
    worksheet.column_dimensions["B"].width = 14
    worksheet.column_dimensions["C"].width = 100


def _apply_excel_column_widths(worksheet) -> None:
    for column_cells in worksheet.columns:
        letter = column_cells[0].column_letter
        max_length = 0
        header = str(column_cells[0].value or "")
        for cell in column_cells:
            value = str(cell.value or "")
            max_length = max(max_length, min(len(value), 80))
        if any(keyword in header for keyword in ("理由", "风险", "注意", "关键词", "方向", "状态")):
            width = min(max(max_length + 2, 24), 55)
        else:
            width = min(max(max_length + 2, 10), 34)
        worksheet.column_dimensions[letter].width = width


def _unique_sheet_name(raw_name: str, used_names: set[str]) -> str:
    name = re.sub(r"[\[\]:*?/\\]", "_", raw_name).strip() or "Sheet"
    name = re.sub(r"\s+", " ", name)
    base = name[:31].rstrip() or "Sheet"
    candidate = base
    suffix = 2
    while candidate in used_names:
        suffix_text = f"_{suffix}"
        candidate = f"{base[:31 - len(suffix_text)]}{suffix_text}".rstrip()
        suffix += 1
    return candidate


def _openai_error_message(status: int, body: str) -> str:
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        payload = {}
    message = ""
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            message = str(error.get("message") or "")
    return f"OpenAI API 请求失败（HTTP {status}）：{message or body[:500]}"
