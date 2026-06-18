"""Suggestion normalization and manuscript safety policy."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict
from typing import Any


SAFE_SECTIONS = {
    "title page",
    "title",
    "abstract",
    "keywords",
    "key words",
    "declarations",
    "declaration",
    "ethics",
    "ethical approval",
    "funding",
    "conflict of interest",
    "competing interests",
    "data availability",
}

PROTECTED_PATTERNS = [
    r"\bfig(?:ure)?\.?\s*\d*",
    r"\btable\s*\d*",
    r"\breferences?\b",
    r"\bbibliograph",
    r"\bendnote\b",
    r"\bzotero\b",
    r"\bdoi\b",
    r"\bsupplement(?:ary|al)?\b",
    r"\bappendix\b",
    r"\bchecklist\b",
    r"\braw data\b",
    r"\bsource data\b",
    r"\bcode availability\b",
    r"图\s*\d*",
    r"表\s*\d*",
    r"参考文献",
    r"补充材料",
]


@dataclass
class Suggestion:
    id: str
    section: str
    location: str
    issue_type: str
    severity: str
    original_text: str
    suggested_text: str
    allow_clean_edit: bool
    comment: str
    rationale: str
    protected: bool
    clean_applicable: bool
    policy_note: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_suggestions(raw_text: str) -> list[dict[str, Any]]:
    """Parse AI output as a list of issue dictionaries.

    The UI instructs the user to paste strict JSON, but this parser accepts the
    common wrapped shapes returned by LLMs.
    """

    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```$", "", text)
    payload = json.loads(text)
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("issues", "suggestions", "items", "recommendations"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
    raise ValueError("AI result must be a JSON array or an object containing an issues/suggestions list.")


def normalize_suggestions(raw_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[Suggestion] = []
    for index, item in enumerate(raw_items, start=1):
        section = _string(item, "section")
        location = _string(item, "location")
        issue_type = _string(item, "issue_type", "type", "category")
        severity = _string(item, "severity") or "medium"
        original_text = _string(item, "original_text", "source_text", "current_text")
        suggested_text = _string(item, "suggested_text", "replacement_text", "recommendation")
        allow_clean_edit = _bool(item.get("allow_clean_edit", item.get("can_apply_clean", False)))
        comment = _string(item, "comment", "comment_text", "note")
        rationale = _string(item, "rationale", "basis", "guideline_basis")
        item_id = _string(item, "id") or f"S{index:03d}"
        protected = is_protected_item(section, location, issue_type, original_text)
        clean_applicable = allow_clean_edit and bool(suggested_text.strip()) and not protected
        policy_note = ""
        if protected:
            policy_note = "受保护区域：图表、参考文献或补充材料只允许批注提醒，不写入 clean 版。"
        elif not allow_clean_edit:
            policy_note = "AI 结果未声明可直接应用；默认仅批注。"
        elif not suggested_text.strip():
            policy_note = "缺少 suggested_text；无法写入 clean 版。"
        normalized.append(
            Suggestion(
                id=item_id,
                section=section,
                location=location,
                issue_type=issue_type,
                severity=severity,
                original_text=original_text,
                suggested_text=suggested_text,
                allow_clean_edit=allow_clean_edit,
                comment=comment or suggested_text or "请按期刊指南核对此处。",
                rationale=rationale,
                protected=protected,
                clean_applicable=clean_applicable,
                policy_note=policy_note,
            )
        )
    return [item.to_dict() for item in normalized]


def is_safe_section(section: str) -> bool:
    value = section.strip().lower()
    return any(safe in value for safe in SAFE_SECTIONS)


def is_protected_item(*parts: str) -> bool:
    haystack = " ".join(part or "" for part in parts).lower()
    return any(re.search(pattern, haystack, flags=re.I) for pattern in PROTECTED_PATTERNS)


def _string(item: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = item.get(key)
        if value is None:
            continue
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        return str(value).strip()
    return ""


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "是", "可", "可以"}
    return bool(value)
