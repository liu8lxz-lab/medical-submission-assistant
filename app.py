#!/usr/bin/env python3
"""Local web app for medical manuscript submission checks."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import socket
import subprocess
import sys
import tempfile
import traceback
import uuid
import warnings
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

warnings.filterwarnings("ignore", category=DeprecationWarning)
import cgi  # noqa: E402

from manuscript_tool.authors import has_author_info, infer_author_info
from manuscript_tool.docx_processor import create_clean_docx, create_review_docx, extract_manuscript
from manuscript_tool.guidelines import extract_pdf_text, guideline_candidates
from manuscript_tool.journal_selection import (
    build_selection_task,
    create_selection_result_docx,
    create_selection_result_xlsx,
    current_materials_status,
    default_assets,
    load_material_bundle,
    run_openai_selection,
    save_uploaded_material,
)
from manuscript_tool.policy import normalize_suggestions, parse_suggestions
from manuscript_tool.prompt import build_cover_letter_prompt, build_review_prompt


def resource_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def public_dir() -> Path:
    return resource_root() / "public"


def resources_dir() -> Path:
    return resource_root() / "resources"


def data_dir() -> Path:
    override = os.environ.get("SUBMISSION_ASSISTANT_DATA_DIR", "")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "data"
    return resource_root() / "data"


def runtime_dir(data_root: str | Path | None = None) -> Path:
    return (Path(data_root) if data_root is not None else data_dir()) / "runtime"


def runtime_status_path(data_root: str | Path | None = None) -> Path:
    return runtime_dir(data_root) / "status.json"


ROOT = resource_root()
PUBLIC = public_dir()
RESOURCES = resources_dir()
DATA_ROOT = data_dir()
SESSION_ROOT = Path(tempfile.mkdtemp(prefix="submission_assistant_"))
SESSIONS: dict[str, dict[str, object]] = {}
JOURNAL_SELECTION_SESSIONS: dict[str, dict[str, object]] = {}
JOURNAL_SELECTION_HISTORY_NAME = "history.json"
JOURNAL_SELECTION_HISTORY_LIMIT = 10
JOURNAL_SELECTION_RESULT_NAME = "journal_selection_result.docx"
JOURNAL_SELECTION_RESULT_XLSX_NAME = "journal_selection_result.xlsx"


class Handler(BaseHTTPRequestHandler):
    server_version = "SubmissionAssistant/1.0"

    def do_HEAD(self) -> None:
        parsed = urlparse(self.path)
        public = public_dir()
        if parsed.path == "/":
            self._head_file(public / "index.html")
            return
        candidate = (public / parsed.path.lstrip("/")).resolve()
        if public in candidate.parents and candidate.exists():
            self._head_file(candidate)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        public = public_dir()
        if parsed.path == "/api/guideline-candidates":
            journal = parse_qs(parsed.query).get("journal", [""])[0]
            self._json({"candidates": guideline_candidates(journal)})
            return
        if parsed.path == "/api/journal-selection/default-assets":
            self._journal_selection_assets()
            return
        if parsed.path == "/api/journal-selection/materials":
            self._journal_selection_materials()
            return
        if parsed.path == "/api/journal-selection/history":
            self._journal_selection_history()
            return
        if parsed.path.startswith("/download/"):
            self._download(parsed.path)
            return
        if parsed.path == "/":
            self._serve_file(public / "index.html")
            return
        candidate = (public / parsed.path.lstrip("/")).resolve()
        if public in candidate.parents and candidate.exists():
            self._serve_file(candidate)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        try:
            if self.path == "/api/analyze":
                self._analyze()
            elif self.path == "/api/normalize-suggestions":
                self._normalize()
            elif self.path == "/api/generate":
                self._generate()
            elif self.path == "/api/journal-selection/prepare":
                self._prepare_journal_selection()
            elif self.path == "/api/journal-selection/save-result":
                self._save_journal_selection_result()
            elif self.path == "/api/journal-selection/run-api":
                self._run_journal_selection_api()
            elif self.path == "/api/journal-selection/materials":
                self._upload_journal_selection_materials()
            else:
                self.send_error(HTTPStatus.NOT_FOUND)
        except Exception as exc:  # pragma: no cover - keeps local app debuggable
            traceback.print_exc()
            self._json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    def log_message(self, fmt: str, *args) -> None:  # type: ignore[no-untyped-def]
        print(f"{self.address_string()} - {fmt % args}")

    def _analyze(self) -> None:
        form = cgi.FieldStorage(fp=self.rfile, headers=self.headers, environ={"REQUEST_METHOD": "POST"})
        if "manuscript" not in form:
            self._json({"error": "Missing manuscript .docx upload."}, status=HTTPStatus.BAD_REQUEST)
            return
        session_id = uuid.uuid4().hex
        session_dir = SESSION_ROOT / session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        manuscript_item = form["manuscript"]
        filename = _safe_filename(getattr(manuscript_item, "filename", "") or "manuscript.docx")
        manuscript_path = session_dir / filename
        manuscript_path.write_bytes(manuscript_item.file.read())
        journal = _form_text(form, "journal")
        guideline_text = _form_text(form, "guideline_text")
        guideline_url = _form_text(form, "guideline_url")
        author_info = _parse_author_info(_form_text(form, "author_info_json"))
        guideline_pdf_item = form["guideline_pdf"] if "guideline_pdf" in form else None
        has_guideline_pdf = guideline_pdf_item is not None and bool(getattr(guideline_pdf_item, "filename", ""))
        if not journal:
            self._json({"error": "期刊名称是必填项。"}, status=HTTPStatus.BAD_REQUEST)
            return
        guideline_error = ""
        if has_guideline_pdf and guideline_pdf_item is not None:
            try:
                guideline_text = (guideline_text + "\n\n" + extract_pdf_text(guideline_pdf_item.file.read())).strip()
            except Exception as exc:
                guideline_error = f"PDF 抽取失败：{exc}"
        payload = build_analyze_payload(manuscript_path, journal, guideline_text, guideline_url, session_id, guideline_error, author_info)
        SESSIONS[session_id] = {
            "dir": str(session_dir),
            "manuscript_path": str(manuscript_path),
            "journal": journal,
            "analysis": payload["analysis"],
            "author_info": payload.get("author_info", author_info),
        }
        self._json(payload)

    def _normalize(self) -> None:
        payload = self._read_json()
        raw = payload.get("raw_json", "")
        if not isinstance(raw, str):
            raw = json.dumps(raw, ensure_ascii=False)
        items = parse_suggestions(str(raw))
        self._json({"suggestions": normalize_suggestions(items)})

    def _generate(self) -> None:
        payload = self._read_json()
        session_id = str(payload.get("session_id", ""))
        session = SESSIONS.get(session_id)
        if not session:
            self._json({"error": "Session not found. Please upload the manuscript again."}, status=HTTPStatus.BAD_REQUEST)
            return
        suggestions = normalize_suggestions(payload.get("suggestions", []))
        selected_ids = set(str(value) for value in payload.get("selected_ids", []))
        session_dir = Path(str(session["dir"]))
        source_path = Path(str(session["manuscript_path"]))
        clean_path = session_dir / "manuscript_clean.docx"
        review_path = session_dir / "manuscript_review_tracked_comments.docx"
        create_clean_docx(source_path, clean_path, suggestions, selected_ids)
        create_review_docx(source_path, review_path, suggestions, selected_ids)
        self._json(
            {
                "downloads": {
                    "clean": f"/download/{session_id}/{clean_path.name}",
                    "review": f"/download/{session_id}/{review_path.name}",
                }
            }
        )

    def _journal_selection_assets(self) -> None:
        self._json({"assets": default_assets(resources_dir())})

    def _journal_selection_materials(self) -> None:
        self._json(current_materials_status(resources_dir(), data_dir()))

    def _journal_selection_history(self) -> None:
        self._json(list_journal_selection_history(data_dir()))

    def _upload_journal_selection_materials(self) -> None:
        form = cgi.FieldStorage(fp=self.rfile, headers=self.headers, environ={"REQUEST_METHOD": "POST"})
        updated = []
        try:
            for field_name, material_id in (("prompt_docx", "prompt_docx"), ("journal_pool_xlsx", "journal_pool_xlsx")):
                if field_name not in form:
                    continue
                item = form[field_name]
                if isinstance(item, list):
                    item = item[0] if item else None
                if item is None or not getattr(item, "filename", ""):
                    continue
                updated.append(save_uploaded_material(data_dir(), material_id, getattr(item, "filename", ""), item.file.read()))
        except ValueError as exc:
            self._json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        if not updated:
            self._json({"error": "请至少上传一个选刊材料文件。"}, status=HTTPStatus.BAD_REQUEST)
            return
        self._json(current_materials_status(resources_dir(), data_dir()))

    def _prepare_journal_selection(self) -> None:
        payload = self._read_json()
        try:
            response = create_journal_selection_session(
                resources_dir(),
                data_dir(),
                str(payload.get("project_id") or ""),
                str(payload.get("english_title") or ""),
                str(payload.get("score_requirement") or ""),
                str(payload.get("previous_submissions") or ""),
            )
        except ValueError as exc:
            self._json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        self._json(response)

    def _save_journal_selection_result(self) -> None:
        payload = self._read_json()
        try:
            response = save_journal_selection_result(
                str(payload.get("session_id") or ""),
                str(payload.get("result_text") or ""),
                "手动辅助",
            )
        except LookupError:
            self._json(
                {"error": "Selection session not found. Please generate the task package again."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        except ValueError as exc:
            self._json({"error": "请先粘贴 GPT 返回的选刊结果。"}, status=HTTPStatus.BAD_REQUEST)
            return
        self._json(response)

    def _run_journal_selection_api(self) -> None:
        payload = self._read_json()
        session_id = str(payload.get("session_id") or "")
        api_key = str(payload.get("api_key") or "")
        model = str(payload.get("model") or "")
        try:
            response = run_journal_selection_api(session_id, api_key, model)
        except LookupError:
            self._json(
                {"error": "Selection session not found. Please generate the task package again."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        except (ValueError, RuntimeError) as exc:
            self._json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        self._json(response)

    def _download(self, path: str) -> None:
        parts = path.strip("/").split("/")
        if len(parts) != 3:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        _, session_id, filename = parts
        session = SESSIONS.get(session_id) or JOURNAL_SELECTION_SESSIONS.get(session_id) or _restore_journal_selection_session_from_history(session_id, data_dir())
        if not session:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        session_dir = Path(str(session["dir"])).resolve()
        file_path = (session_dir / filename).resolve()
        if session_dir not in file_path.parents or not file_path.exists():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self.send_response(HTTPStatus.OK)
        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(file_path.stat().st_size))
        self.end_headers()
        with file_path.open("rb") as handle:
            self.wfile.write(handle.read())

    def _serve_file(self, path: Path) -> None:
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _head_file(self, path: Path) -> None:
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(path.stat().st_size))
        self.end_headers()

    def _json(self, payload: dict[str, object], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, object]:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        return json.loads(body.decode("utf-8"))


def _form_text(form: cgi.FieldStorage, key: str) -> str:
    value = form.getvalue(key)
    if value is None:
        return ""
    if isinstance(value, list):
        return "\n".join(str(item) for item in value)
    return str(value).strip()


def _safe_filename(filename: str) -> str:
    filename = re.sub(r"[^A-Za-z0-9_.-]+", "_", filename).strip("._")
    if not filename.lower().endswith(".docx"):
        filename += ".docx"
    return filename or "manuscript.docx"


def _parse_author_info(raw: str) -> dict[str, object]:
    if not raw.strip():
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(value, dict):
        return {}
    authors = value.get("authors", [])
    if not isinstance(authors, list):
        authors = []
    normalized_authors = []
    for index, item in enumerate(authors, start=1):
        if not isinstance(item, dict):
            continue
        author = {
            "order": index,
            "name": str(item.get("name") or "").strip(),
            "affiliations": str(item.get("affiliations") or "").strip(),
            "email": str(item.get("email") or "").strip(),
            "orcid": str(item.get("orcid") or "").strip(),
            "equal_first": bool(item.get("equal_first")),
            "corresponding": bool(item.get("corresponding")),
            "signoff": bool(item.get("signoff")),
        }
        if any(author[key] for key in ("name", "affiliations", "email", "orcid")) or author["equal_first"] or author["corresponding"] or author["signoff"]:
            normalized_authors.append(author)
    return {
        "authors": normalized_authors,
        "affiliations_text": str(value.get("affiliations_text") or "").strip(),
        "signoff_author": str(value.get("signoff_author") or "").strip(),
        "signoff_contact": str(value.get("signoff_contact") or "").strip(),
    }


def build_analyze_payload(
    manuscript_path: str | Path,
    journal: str,
    guideline_text: str,
    guideline_url: str,
    session_id: str,
    guideline_error: str = "",
    author_info: dict[str, object] | None = None,
) -> dict[str, object]:
    analysis = extract_manuscript(manuscript_path)
    extracted_author_info = infer_author_info(analysis)
    if has_author_info(author_info):
        effective_author_info = author_info or {}
        author_info_source = "provided"
    elif has_author_info(extracted_author_info):
        effective_author_info = extracted_author_info
        author_info_source = "inferred"
    else:
        effective_author_info = {}
        author_info_source = "none"
    return {
        "session_id": session_id,
        "analysis": analysis,
        "author_info": effective_author_info,
        "author_info_source": author_info_source,
        "extracted_author_info": extracted_author_info,
        "prompt": build_review_prompt(journal, guideline_text, analysis, guideline_url, effective_author_info, author_info_source),
        "cover_letter_prompt": build_cover_letter_prompt(
            journal,
            guideline_text,
            analysis,
            guideline_url,
            effective_author_info,
            author_info_source,
        ),
        "guideline_error": guideline_error,
    }


def create_journal_selection_session(
    resources_root: str | Path,
    data_root: str | Path,
    project_id: str,
    english_title: str,
    score_requirement: str,
    previous_submissions: str,
) -> dict[str, object]:
    material_bundle = load_material_bundle(resources_root, data_root)
    task_text = build_selection_task(
        project_id,
        english_title,
        score_requirement,
        previous_submissions,
        material_bundle["prompt_text"],
        material_bundle["journal_pool_text"],
        material_bundle["summary"],
    )
    session_id = uuid.uuid4().hex
    created_at = _now_iso()
    session_dir = journal_selection_history_task_dir(data_root, session_id)
    session_dir.mkdir(parents=True, exist_ok=True)
    JOURNAL_SELECTION_SESSIONS[session_id] = {
        "dir": str(session_dir),
        "data_root": str(data_root),
        "created_at": created_at,
        "updated_at": created_at,
        "project_id": project_id.strip(),
        "english_title": english_title.strip(),
        "score_requirement": score_requirement.strip(),
        "previous_submissions": previous_submissions.strip(),
        "task_text": task_text,
        "materials": material_bundle["status"]["materials"],
        "material_summary": material_bundle["summary"],
        "result_text": "",
    }
    _upsert_journal_selection_history(
        data_root,
        _history_record_from_session(session_id, JOURNAL_SELECTION_SESSIONS[session_id]),
    )
    return {
        "session_id": session_id,
        "created_at": created_at,
        "task_text": task_text,
        "materials": material_bundle["status"]["materials"],
        "material_summary": material_bundle["summary"],
    }


def save_journal_selection_result(session_id: str, result_text: str, mode_label: str = "手动辅助", data_root: str | Path | None = None) -> dict[str, object]:
    session = JOURNAL_SELECTION_SESSIONS.get(session_id) or _restore_journal_selection_session_from_history(session_id, data_root or data_dir())
    if not session:
        raise LookupError(session_id)
    result_text = result_text.strip()
    if not result_text:
        raise ValueError("empty result")
    session["result_text"] = result_text
    session["result_mode"] = mode_label
    session["updated_at"] = _now_iso()
    session_dir = Path(str(session["dir"]))
    session_dir.mkdir(parents=True, exist_ok=True)
    output_path = session_dir / JOURNAL_SELECTION_RESULT_NAME
    output_xlsx_path = session_dir / JOURNAL_SELECTION_RESULT_XLSX_NAME
    create_selection_result_docx(session, result_text, output_path, mode_label)
    create_selection_result_xlsx(session, result_text, output_xlsx_path, mode_label)
    session["result_docx_path"] = str(output_path)
    session["result_xlsx_path"] = str(output_xlsx_path)
    history_root = Path(str(session.get("data_root") or data_root or data_dir()))
    _upsert_journal_selection_history(history_root, _history_record_from_session(session_id, session))
    return {
        "session_id": session_id,
        "saved": True,
        "result_text": result_text,
        "downloads": {
            "result_docx": f"/download/{session_id}/{output_path.name}",
            "result_xlsx": f"/download/{session_id}/{output_xlsx_path.name}",
        },
    }


def run_journal_selection_api(session_id: str, api_key: str, model: str) -> dict[str, object]:
    session = JOURNAL_SELECTION_SESSIONS.get(session_id) or _restore_journal_selection_session_from_history(session_id, data_dir())
    if not session:
        raise LookupError(session_id)
    task_text = str(session.get("task_text") or "")
    result_text, raw_response = run_openai_selection(api_key, model, task_text)
    session["openai_response_id"] = raw_response.get("id", "")
    saved = save_journal_selection_result(session_id, result_text, "API 自动化")
    saved["openai_response_id"] = raw_response.get("id", "")
    saved["model"] = model.strip()
    return saved


def journal_selection_history_dir(data_root: str | Path) -> Path:
    return Path(data_root) / "journal_selection" / "history"


def journal_selection_history_task_dir(data_root: str | Path, session_id: str) -> Path:
    return journal_selection_history_dir(data_root) / session_id


def journal_selection_history_path(data_root: str | Path) -> Path:
    return Path(data_root) / "journal_selection" / JOURNAL_SELECTION_HISTORY_NAME


def list_journal_selection_history(data_root: str | Path) -> dict[str, object]:
    items = _read_journal_selection_history(data_root)
    changed = False
    for item in items:
        changed = _ensure_journal_selection_history_outputs(data_root, item) or changed
    if changed:
        _write_journal_selection_history(data_root, items)
    return {"items": [_public_history_record(item) for item in items]}


def _restore_journal_selection_session_from_history(session_id: str, data_root: str | Path) -> dict[str, object] | None:
    for item in _read_journal_selection_history(data_root):
        if str(item.get("session_id") or "") != session_id:
            continue
        session = _session_from_history_item(data_root, item)
        JOURNAL_SELECTION_SESSIONS[session_id] = session
        return session
    return None


def _session_from_history_item(data_root: str | Path, item: dict[str, object]) -> dict[str, object]:
    session_id = str(item.get("session_id") or "")
    session = {
        "dir": str(journal_selection_history_task_dir(data_root, session_id)),
        "data_root": str(data_root),
        "created_at": str(item.get("created_at") or ""),
        "updated_at": str(item.get("updated_at") or ""),
        "project_id": str(item.get("project_id") or ""),
        "english_title": str(item.get("english_title") or ""),
        "score_requirement": str(item.get("score_requirement") or ""),
        "previous_submissions": str(item.get("previous_submissions") or ""),
        "task_text": str(item.get("task_text") or ""),
        "materials": item.get("materials") if isinstance(item.get("materials"), list) else [],
        "material_summary": item.get("material_summary") if isinstance(item.get("material_summary"), dict) else {},
        "result_text": str(item.get("result_text") or ""),
        "result_mode": str(item.get("result_mode") or ""),
    }
    result_docx_path = str(item.get("result_docx_path") or "")
    if result_docx_path:
        session["result_docx_path"] = result_docx_path
    result_xlsx_path = str(item.get("result_xlsx_path") or "")
    if result_xlsx_path:
        session["result_xlsx_path"] = result_xlsx_path
    return session


def _ensure_journal_selection_history_outputs(data_root: str | Path, item: dict[str, object]) -> bool:
    session_id = str(item.get("session_id") or "")
    result_text = str(item.get("result_text") or "").strip()
    if not session_id or not result_text:
        return False
    session = _session_from_history_item(data_root, item)
    session_dir = Path(str(session["dir"]))
    session_dir.mkdir(parents=True, exist_ok=True)
    mode_label = str(session.get("result_mode") or "手动辅助")
    changed = False
    docx_path = session_dir / JOURNAL_SELECTION_RESULT_NAME
    if not docx_path.exists():
        create_selection_result_docx(session, result_text, docx_path, mode_label)
        changed = True
    xlsx_path = session_dir / JOURNAL_SELECTION_RESULT_XLSX_NAME
    if not xlsx_path.exists():
        create_selection_result_xlsx(session, result_text, xlsx_path, mode_label)
        changed = True
    if str(item.get("result_docx_path") or "") != str(docx_path):
        item["result_docx_path"] = str(docx_path)
        changed = True
    if str(item.get("result_xlsx_path") or "") != str(xlsx_path):
        item["result_xlsx_path"] = str(xlsx_path)
        changed = True
    item["has_result_docx"] = docx_path.exists()
    item["has_result_xlsx"] = xlsx_path.exists()
    return changed


def _history_record_from_session(session_id: str, session: dict[str, object]) -> dict[str, object]:
    session_dir = Path(str(session.get("dir") or journal_selection_history_task_dir(session.get("data_root") or data_dir(), session_id)))
    result_docx_path = str(session.get("result_docx_path") or "")
    if not result_docx_path:
        candidate = session_dir / JOURNAL_SELECTION_RESULT_NAME
        result_docx_path = str(candidate) if candidate.exists() else ""
    result_xlsx_path = str(session.get("result_xlsx_path") or "")
    if not result_xlsx_path:
        candidate = session_dir / JOURNAL_SELECTION_RESULT_XLSX_NAME
        result_xlsx_path = str(candidate) if candidate.exists() else ""
    result_docx_exists = bool(result_docx_path and Path(result_docx_path).exists())
    result_xlsx_exists = bool(result_xlsx_path and Path(result_xlsx_path).exists())
    return {
        "session_id": session_id,
        "created_at": str(session.get("created_at") or _now_iso()),
        "updated_at": str(session.get("updated_at") or session.get("created_at") or _now_iso()),
        "project_id": str(session.get("project_id") or ""),
        "english_title": str(session.get("english_title") or ""),
        "score_requirement": str(session.get("score_requirement") or ""),
        "previous_submissions": str(session.get("previous_submissions") or ""),
        "task_text": str(session.get("task_text") or ""),
        "materials": session.get("materials") if isinstance(session.get("materials"), list) else [],
        "material_summary": session.get("material_summary") if isinstance(session.get("material_summary"), dict) else {},
        "result_text": str(session.get("result_text") or ""),
        "result_mode": str(session.get("result_mode") or ""),
        "result_docx_path": result_docx_path if result_docx_exists else "",
        "result_xlsx_path": result_xlsx_path if result_xlsx_exists else "",
        "has_result_docx": result_docx_exists,
        "has_result_xlsx": result_xlsx_exists,
    }


def _public_history_record(item: dict[str, object]) -> dict[str, object]:
    session_id = str(item.get("session_id") or "")
    result_docx_path = str(item.get("result_docx_path") or "")
    result_xlsx_path = str(item.get("result_xlsx_path") or "")
    has_result_docx = bool(result_docx_path and Path(result_docx_path).exists())
    has_result_xlsx = bool(result_xlsx_path and Path(result_xlsx_path).exists())
    public = dict(item)
    public["has_result_docx"] = has_result_docx
    public["has_result_xlsx"] = has_result_xlsx
    downloads = {}
    if has_result_docx:
        downloads["result_docx"] = f"/download/{session_id}/{JOURNAL_SELECTION_RESULT_NAME}"
    if has_result_xlsx:
        downloads["result_xlsx"] = f"/download/{session_id}/{JOURNAL_SELECTION_RESULT_XLSX_NAME}"
    public["downloads"] = downloads
    return public


def _read_journal_selection_history(data_root: str | Path) -> list[dict[str, object]]:
    path = journal_selection_history_path(data_root)
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    raw_items = payload.get("items") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        return []
    items = [item for item in raw_items if isinstance(item, dict)]
    return items[:JOURNAL_SELECTION_HISTORY_LIMIT]


def _write_journal_selection_history(data_root: str | Path, items: list[dict[str, object]]) -> None:
    path = journal_selection_history_path(data_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"items": items[:JOURNAL_SELECTION_HISTORY_LIMIT]}, ensure_ascii=False, indent=2), encoding="utf-8")


def _upsert_journal_selection_history(data_root: str | Path, record: dict[str, object]) -> list[dict[str, object]]:
    session_id = str(record.get("session_id") or "")
    items = [item for item in _read_journal_selection_history(data_root) if str(item.get("session_id") or "") != session_id]
    items.insert(0, record)
    items = items[:JOURNAL_SELECTION_HISTORY_LIMIT]
    _write_journal_selection_history(data_root, items)
    return items


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def advertised_urls(host: str, port: int, public_url: str = "") -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    if public_url:
        urls.append(("Fixed", public_url.rstrip("/")))
    if host in {"0.0.0.0", "::", ""}:
        urls.append(("Local", f"http://127.0.0.1:{port}"))
        for ip in _lan_ips():
            urls.append(("LAN", f"http://{ip}:{port}"))
        local_name = _local_hostname()
        if local_name:
            urls.append(("Fixed LAN name", f"http://{local_name}:{port}"))
    else:
        urls.append(("Bound", f"http://{host}:{port}"))
    return _dedupe_urls(urls)


def _lan_ips() -> list[str]:
    ips: set[str] = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            candidate = sock.getsockname()[0]
            if _is_private_lan_ip(candidate):
                ips.add(candidate)
    except OSError:
        pass
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            candidate = info[4][0]
            if _is_private_lan_ip(candidate):
                ips.add(candidate)
    except OSError:
        pass
    return sorted(ips)


def _is_private_lan_ip(ip: str) -> bool:
    if ip.startswith("127."):
        return False
    return ip.startswith("10.") or ip.startswith("192.168.") or re.match(r"^172\.(1[6-9]|2\d|3[0-1])\.", ip) is not None


def _local_hostname() -> str:
    macos_local_name = _macos_local_hostname()
    if macos_local_name:
        return macos_local_name
    for name in (socket.getfqdn(), socket.gethostname()):
        name = name.strip().rstrip(".")
        if not name or name == "localhost":
            continue
        if name.endswith(".local"):
            return name
        if "." not in name:
            return f"{name}.local"
    return ""


def _macos_local_hostname() -> str:
    try:
        proc = subprocess.run(
            ["scutil", "--get", "LocalHostName"],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    name = proc.stdout.strip().rstrip(".")
    if not name:
        return ""
    return name if name.endswith(".local") else f"{name}.local"


def _dedupe_urls(urls: list[tuple[str, str]]) -> list[tuple[str, str]]:
    seen: set[str] = set()
    result: list[tuple[str, str]] = []
    for label, url in urls:
        if url in seen:
            continue
        seen.add(url)
        result.append((label, url))
    return result


def create_server(host: str, port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


def build_runtime_status(
    host: str,
    port: int,
    public_url: str = "",
    *,
    started_at: str | None = None,
    pid: int | None = None,
    data_root: str | Path | None = None,
    session_root: str | Path | None = None,
) -> dict[str, object]:
    effective_data_root = Path(data_root) if data_root is not None else data_dir()
    effective_session_root = Path(session_root) if session_root is not None else SESSION_ROOT
    return {
        "pid": pid if pid is not None else os.getpid(),
        "host": host,
        "port": port,
        "public_url": public_url,
        "started_at": started_at or _now_iso(),
        "data_dir": str(effective_data_root),
        "session_root": str(effective_session_root),
        "urls": [{"label": label, "url": url} for label, url in advertised_urls(host, port, public_url)],
    }


def write_runtime_status(host: str, port: int, public_url: str = "", data_root: str | Path | None = None) -> dict[str, object]:
    status = build_runtime_status(host, port, public_url, data_root=data_root)
    path = runtime_status_path(data_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    return status


def print_server_banner(host: str, port: int, public_url: str = "") -> None:
    print(f"Submission assistant listening on {host}:{port}", flush=True)
    for label, url in advertised_urls(host, port, public_url):
        print(f"{label}: {url}", flush=True)
    print(f"Temporary session files: {SESSION_ROOT}", flush=True)


def serve(host: str, port: int, public_url: str = "") -> None:
    httpd = create_server(host, port)
    write_runtime_status(host, port, public_url)
    print_server_banner(host, port, public_url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server.")
    finally:
        httpd.server_close()


def main() -> None:
    port = int(os.environ.get("APP_PORT", "8765"))
    host = os.environ.get("APP_HOST", "0.0.0.0")
    public_url = os.environ.get("APP_PUBLIC_URL", "")
    try:
        serve(host, port, public_url)
    except OSError as exc:
        print(
            f"Failed to start Submission Assistant on {host}:{port}. "
            f"The port may already be in use or unavailable. Original error: {exc}",
            file=sys.stderr,
            flush=True,
        )
        raise SystemExit(1)


if __name__ == "__main__":
    main()
