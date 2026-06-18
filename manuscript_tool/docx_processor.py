"""DOCX extraction, clean output, and OOXML review output."""

from __future__ import annotations

import datetime as dt
import os
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from docx import Document
from lxml import etree

from .policy import is_protected_item


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_NS = "http://www.w3.org/XML/1998/namespace"
NS = {"w": W_NS, "r": R_NS}
MAIN_BODY_HEADINGS = {
    "introduction",
    "materials and methods",
    "methods",
    "patients and methods",
    "patients and materials",
    "results",
    "discussion",
    "conclusion",
    "conclusions",
}
BODY_STOP_HEADINGS = {
    "references",
    "bibliography",
    "declarations",
    "declaration",
    "acknowledgements",
    "acknowledgments",
    "funding",
    "conflict of interest",
    "competing interests",
    "data availability",
}


def qn(tag: str) -> str:
    prefix, name = tag.split(":")
    namespaces = {"w": W_NS, "r": R_NS, "rel": REL_NS, "ct": CT_NS}
    return f"{{{namespaces[prefix]}}}{name}"


def extract_manuscript(path: str | Path) -> dict[str, Any]:
    document = Document(str(path))
    paragraphs = []
    current_role = "title_page"
    abstract_seen = False
    references_seen = False
    protected_items: list[str] = []

    for index, paragraph in enumerate(document.paragraphs):
        text = _normalize_space(paragraph.text)
        if not text:
            continue
        lower = text.lower().strip(":")
        if _is_heading(lower, {"abstract"}):
            current_role = "abstract"
            abstract_seen = True
        elif abstract_seen and _starts_keywords(lower):
            current_role = "keywords"
        elif _is_declaration_heading(lower):
            current_role = "declarations"
        elif _is_heading(lower, {"references", "bibliography"}):
            current_role = "references"
            references_seen = True
        elif references_seen:
            current_role = "references"
        elif _is_protected_text(text):
            current_role = "protected"
        elif current_role == "keywords" and _looks_like_body_heading(lower):
            current_role = "body"
        paragraphs.append({"index": index, "role": current_role, "text": text})
        if current_role in {"protected", "references"} or _is_protected_text(text):
            protected_items.append(text)

    table_count = len(document.tables)
    image_count = _count_images(path)
    return {
        "paragraphs": paragraphs,
        "title_page": [p["text"] for p in paragraphs if p["role"] == "title_page"],
        "abstract": [p["text"] for p in paragraphs if p["role"] == "abstract"],
        "keywords": [p["text"] for p in paragraphs if p["role"] == "keywords"],
        "declarations": [p["text"] for p in paragraphs if p["role"] == "declarations"],
        "protected_items": protected_items,
        "stats": {
            "paragraphs": len(paragraphs),
            "tables": table_count,
            "embedded_images": image_count,
        },
    }


def create_clean_docx(source_path: str | Path, output_path: str | Path, suggestions: list[dict[str, Any]], selected_ids: set[str]) -> None:
    document = Document(str(source_path))
    for item in suggestions:
        if item.get("id") not in selected_ids:
            continue
        if not item.get("clean_applicable"):
            continue
        original = str(item.get("original_text") or "").strip()
        suggested = str(item.get("suggested_text") or "").strip()
        if not suggested:
            continue
        if original:
            _replace_first_safe_occurrence(document, original, suggested, item)
        else:
            _insert_declaration(document, suggested)
    document.save(str(output_path))
    _strip_comments_and_revisions(output_path)
    apply_submission_formatting(output_path)


def create_review_docx(source_path: str | Path, output_path: str | Path, suggestions: list[dict[str, Any]], selected_ids: set[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        with zipfile.ZipFile(source_path) as archive:
            archive.extractall(tmp_path)
        document_xml = tmp_path / "word" / "document.xml"
        tree = etree.parse(str(document_xml))
        root = tree.getroot()
        comments_root, next_comment_id = _load_or_create_comments(tmp_path)
        next_revision_id = _next_revision_id(root)

        for item in suggestions:
            comment_id = str(next_comment_id)
            next_comment_id += 1
            comment_text = _comment_text(item, item.get("id") in selected_ids)
            _append_comment(comments_root, comment_id, comment_text)

            paragraph = _find_target_paragraph(root, item)
            if item.get("id") in selected_ids and item.get("clean_applicable"):
                original = str(item.get("original_text") or "").strip()
                suggested = str(item.get("suggested_text") or "").strip()
                if original and suggested and paragraph is not None:
                    next_revision_id = _replace_paragraph_text_with_revision(
                        paragraph,
                        original,
                        suggested,
                        next_revision_id,
                        comment_id,
                    )
                    continue
                if suggested:
                    _insert_revision_paragraph(root, paragraph, suggested, next_revision_id, comment_id)
                    next_revision_id += 1
                    continue
            if paragraph is None:
                paragraph = _last_paragraph(root)
            if paragraph is not None:
                _add_comment_range(paragraph, comment_id)

        _write_comments(tmp_path, comments_root)
        _ensure_comments_relationship(tmp_path)
        _ensure_comments_content_type(tmp_path)
        _ensure_track_revisions(tmp_path)
        tree.write(str(document_xml), xml_declaration=True, encoding="UTF-8", standalone=True)
        _zip_dir(tmp_path, output_path)
    apply_submission_formatting(output_path)


def apply_submission_formatting(docx_path: str | Path) -> None:
    """Apply the user's default journal-formatting rules without changing data."""

    docx_path = Path(docx_path)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        with zipfile.ZipFile(docx_path) as archive:
            archive.extractall(tmp_path)
        document_xml = tmp_path / "word" / "document.xml"
        tree = etree.parse(str(document_xml))
        root = tree.getroot()
        _number_main_body_headings(root)
        _format_document_paragraphs(root)
        _format_document_runs(root)
        _format_tables(root)
        _ensure_line_numbers(root)
        _ensure_page_number_footer(tmp_path, root)
        tree.write(str(document_xml), xml_declaration=True, encoding="UTF-8", standalone=True)
        formatted_path = docx_path.with_suffix(".formatted.docx")
        _zip_dir(tmp_path, formatted_path)
        formatted_path.replace(docx_path)


def _replace_first_safe_occurrence(document: Document, original: str, suggested: str, item: dict[str, Any]) -> bool:
    for paragraph in document.paragraphs:
        if original not in paragraph.text:
            continue
        if is_protected_item(item.get("section", ""), item.get("location", ""), paragraph.text):
            continue
        return _replace_text_in_paragraph(paragraph, original, suggested)
    return False


def _replace_text_in_paragraph(paragraph, original: str, suggested: str) -> bool:  # type: ignore[no-untyped-def]
    combined = "".join(run.text for run in paragraph.runs)
    if original not in combined:
        return False
    updated = combined.replace(original, suggested, 1)
    if paragraph.runs:
        paragraph.runs[0].text = updated
        for run in paragraph.runs[1:]:
            run.text = ""
    else:
        paragraph.add_run(updated)
    return True


def _insert_declaration(document: Document, suggested: str) -> None:
    target = None
    for paragraph in document.paragraphs:
        if paragraph.text.strip().lower().rstrip(":") in {"references", "bibliography"}:
            target = paragraph
            break
    if target is not None:
        target.insert_paragraph_before(suggested)
    else:
        document.add_paragraph(suggested)


def _number_main_body_headings(root: etree._Element) -> None:
    section_number = 0
    body_started = False
    for paragraph in root.xpath("//w:body/w:p", namespaces=NS):
        text = _paragraph_text(paragraph).strip()
        key = _heading_key(text)
        if key == "introduction":
            body_started = True
        if not body_started or key not in MAIN_BODY_HEADINGS:
            continue
        section_number += 1
        if not _already_numbered(text):
            _prepend_paragraph_text(paragraph, f"{section_number}. ")


def _format_document_paragraphs(root: etree._Element) -> None:
    in_body = False
    in_abstract = False
    for paragraph in root.xpath("//w:body/w:p", namespaces=NS):
        text = _paragraph_text(paragraph).strip()
        key = _heading_key(text)
        if key == "abstract":
            in_abstract = True
            in_body = False
        elif key in {"keywords", "key words"} or key == "introduction":
            in_abstract = False
        if key == "introduction":
            in_body = True
        elif key in BODY_STOP_HEADINGS:
            in_body = False
        p_pr = _ensure_child(paragraph, qn("w:pPr"), 0)
        spacing = _ensure_child(p_pr, qn("w:spacing"))
        spacing.set(qn("w:line"), "360")
        spacing.set(qn("w:lineRule"), "auto")
        if in_abstract:
            _clear_first_line_indent(p_pr)
        elif in_body and text and key not in MAIN_BODY_HEADINGS and not _is_caption_like(text):
            _set_first_line_indent(p_pr)


def _format_document_runs(root: etree._Element) -> None:
    for run in root.xpath("//w:r", namespaces=NS):
        _set_run_font(run, "20")
    for run in root.xpath("//w:tbl//w:r", namespaces=NS):
        _set_run_font(run, "18")


def _format_tables(root: etree._Element) -> None:
    for table in root.xpath("//w:tbl", namespaces=NS):
        tbl_pr = _ensure_child(table, qn("w:tblPr"), 0)
        borders = _ensure_child(tbl_pr, qn("w:tblBorders"))
        for edge_name in ("top", "bottom"):
            edge = _ensure_child(borders, qn(f"w:{edge_name}"))
            edge.set(qn("w:val"), "single")
            edge.set(qn("w:sz"), "12")
            edge.set(qn("w:space"), "0")
            edge.set(qn("w:color"), "auto")


def _ensure_line_numbers(root: etree._Element) -> None:
    for sect_pr in root.xpath("//w:sectPr", namespaces=NS):
        line_numbers = _ensure_child(sect_pr, qn("w:lnNumType"), 0)
        line_numbers.set(qn("w:countBy"), "1")
        line_numbers.set(qn("w:restart"), "continuous")


def _ensure_page_number_footer(tmp_path: Path, root: etree._Element) -> None:
    rels_path = tmp_path / "word" / "_rels" / "document.xml.rels"
    rels_path.parent.mkdir(parents=True, exist_ok=True)
    if rels_path.exists():
        rels_tree = etree.parse(str(rels_path))
        rels_root = rels_tree.getroot()
    else:
        rels_root = etree.Element(f"{{{REL_NS}}}Relationships", nsmap={None: REL_NS})
        rels_tree = etree.ElementTree(rels_root)

    for sect_pr in root.xpath("//w:sectPr", namespaces=NS):
        ref = _default_footer_reference(sect_pr)
        if ref is None:
            rel_id, footer_path = _create_footer_relationship(tmp_path, rels_root)
            ref = etree.Element(qn("w:footerReference"))
            ref.set(qn("w:type"), "default")
            ref.set(qn("r:id"), rel_id)
            sect_pr.insert(0, ref)
        else:
            footer_path = _footer_path_for_reference(tmp_path, rels_root, ref)
        _ensure_footer_page_field(footer_path)
    rels_tree.write(str(rels_path), xml_declaration=True, encoding="UTF-8", standalone=True)
    _ensure_footer_content_type(tmp_path)


def _default_footer_reference(sect_pr: etree._Element) -> etree._Element | None:
    refs = sect_pr.xpath("./w:footerReference[@w:type='default']", namespaces=NS)
    return refs[0] if refs else None


def _create_footer_relationship(tmp_path: Path, rels_root: etree._Element) -> tuple[str, Path]:
    existing_footer_nums = []
    for path in (tmp_path / "word").glob("footer*.xml"):
        match = re.search(r"footer(\d+)\.xml$", path.name)
        if match:
            existing_footer_nums.append(int(match.group(1)))
    footer_name = f"footer{max(existing_footer_nums, default=0) + 1}.xml"
    existing_rel_nums = []
    for rel in rels_root.xpath("//*[local-name()='Relationship']"):
        rel_id = rel.get("Id", "")
        if rel_id.startswith("rId") and rel_id[3:].isdigit():
            existing_rel_nums.append(int(rel_id[3:]))
    rel_id = f"rId{max(existing_rel_nums, default=0) + 1}"
    relationship = etree.SubElement(rels_root, f"{{{REL_NS}}}Relationship")
    relationship.set("Id", rel_id)
    relationship.set("Type", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer")
    relationship.set("Target", footer_name)
    footer_path = tmp_path / "word" / footer_name
    return rel_id, footer_path


def _footer_path_for_reference(tmp_path: Path, rels_root: etree._Element, ref: etree._Element) -> Path:
    rel_id = ref.get(qn("r:id"))
    for rel in rels_root.xpath("//*[local-name()='Relationship']"):
        if rel.get("Id") == rel_id:
            return tmp_path / "word" / rel.get("Target", "footer1.xml")
    return tmp_path / "word" / "footer1.xml"


def _ensure_footer_page_field(footer_path: Path) -> None:
    if footer_path.exists():
        tree = etree.parse(str(footer_path))
        root = tree.getroot()
    else:
        root = etree.Element(qn("w:ftr"), nsmap={"w": W_NS, "r": R_NS})
        tree = etree.ElementTree(root)
    instr_text = "".join(root.xpath(".//w:instrText/text()", namespaces=NS)).upper()
    if "PAGE" not in instr_text:
        root.append(_page_number_paragraph())
    for run in root.xpath(".//w:r", namespaces=NS):
        _set_run_font(run, "20")
    tree.write(str(footer_path), xml_declaration=True, encoding="UTF-8", standalone=True)


def _page_number_paragraph() -> etree._Element:
    paragraph = etree.Element(qn("w:p"))
    p_pr = etree.SubElement(paragraph, qn("w:pPr"))
    jc = etree.SubElement(p_pr, qn("w:jc"))
    jc.set(qn("w:val"), "center")
    run = etree.SubElement(paragraph, qn("w:r"))
    fld_begin = etree.SubElement(run, qn("w:fldChar"))
    fld_begin.set(qn("w:fldCharType"), "begin")
    run = etree.SubElement(paragraph, qn("w:r"))
    instr = etree.SubElement(run, qn("w:instrText"))
    instr.set(f"{{{XML_NS}}}space", "preserve")
    instr.text = " PAGE "
    run = etree.SubElement(paragraph, qn("w:r"))
    fld_end = etree.SubElement(run, qn("w:fldChar"))
    fld_end.set(qn("w:fldCharType"), "end")
    return paragraph


def _ensure_footer_content_type(tmp_path: Path) -> None:
    content_path = tmp_path / "[Content_Types].xml"
    tree = etree.parse(str(content_path))
    root = tree.getroot()
    existing = {
        node.get("PartName")
        for node in root.xpath("//*[local-name()='Override']")
    }
    for footer_path in (tmp_path / "word").glob("footer*.xml"):
        part_name = f"/word/{footer_path.name}"
        if part_name in existing:
            continue
        override = etree.SubElement(root, f"{{{CT_NS}}}Override")
        override.set("PartName", part_name)
        override.set("ContentType", "application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml")
    tree.write(str(content_path), xml_declaration=True, encoding="UTF-8", standalone=True)


def _prepend_paragraph_text(paragraph: etree._Element, prefix: str) -> None:
    runs = paragraph.xpath("./w:r", namespaces=NS)
    prefix_run = _run(prefix)
    if runs:
        paragraph.insert(paragraph.index(runs[0]), prefix_run)
    else:
        paragraph.append(prefix_run)


def _set_run_font(run: etree._Element, size: str) -> None:
    r_pr = _ensure_child(run, qn("w:rPr"), 0)
    r_fonts = _ensure_child(r_pr, qn("w:rFonts"), 0)
    for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
        r_fonts.set(qn(f"w:{attr}"), "Times New Roman")
    sz = _ensure_child(r_pr, qn("w:sz"))
    sz.set(qn("w:val"), size)
    sz_cs = _ensure_child(r_pr, qn("w:szCs"))
    sz_cs.set(qn("w:val"), size)


def _set_first_line_indent(p_pr: etree._Element) -> None:
    indent = _ensure_child(p_pr, qn("w:ind"))
    indent.set(qn("w:firstLineChars"), "150")
    indent.set(qn("w:firstLine"), "300")
    indent.attrib.pop(qn("w:hanging"), None)
    indent.attrib.pop(qn("w:hangingChars"), None)


def _clear_first_line_indent(p_pr: etree._Element) -> None:
    indent = p_pr.find(qn("w:ind"))
    if indent is None:
        return
    for attr in ("firstLine", "firstLineChars", "hanging", "hangingChars"):
        indent.attrib.pop(qn(f"w:{attr}"), None)


def _ensure_child(parent: etree._Element, tag: str, index: int | None = None) -> etree._Element:
    child = parent.find(tag)
    if child is not None:
        return child
    child = etree.Element(tag)
    if index is None:
        parent.append(child)
    else:
        parent.insert(index, child)
    return child


def _heading_key(text: str) -> str:
    text = re.sub(r"^\s*(?:\d+(?:\.\d+)*|[IVX]+)[.)]?\s+", "", text, flags=re.I)
    return text.strip().lower().rstrip(":")


def _already_numbered(text: str) -> bool:
    return bool(re.match(r"^\s*(?:\d+(?:\.\d+)*|[IVX]+)[.)]?\s+", text, flags=re.I))


def _is_caption_like(text: str) -> bool:
    return bool(re.match(r"^\s*(?:fig(?:ure)?\.?|table)\s*\d+", text, flags=re.I))


def _count_images(path: str | Path) -> int:
    with zipfile.ZipFile(path) as archive:
        return len([name for name in archive.namelist() if name.startswith("word/media/")])


def _is_heading(value: str, headings: set[str]) -> bool:
    return value.strip().lower().rstrip(":") in headings


def _is_declaration_heading(value: str) -> bool:
    needles = [
        "declarations",
        "declaration",
        "ethics approval",
        "funding",
        "conflict of interest",
        "competing interests",
        "data availability",
    ]
    return any(value.startswith(needle) for needle in needles)


def _starts_keywords(value: str) -> bool:
    return value.startswith("keywords") or value.startswith("key words")


def _looks_like_body_heading(value: str) -> bool:
    return value in {"introduction", "methods", "materials and methods", "results", "discussion"}


def _is_protected_text(text: str) -> bool:
    return is_protected_item(text)


def _normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _load_or_create_comments(tmp_path: Path) -> tuple[etree._Element, int]:
    comments_path = tmp_path / "word" / "comments.xml"
    if comments_path.exists():
        tree = etree.parse(str(comments_path))
        root = tree.getroot()
        ids = [int(node.get(qn("w:id"))) for node in root.xpath("//w:comment", namespaces=NS) if str(node.get(qn("w:id"))).isdigit()]
        return root, (max(ids) + 1 if ids else 0)
    root = etree.Element(qn("w:comments"), nsmap={"w": W_NS})
    return root, 0


def _write_comments(tmp_path: Path, root: etree._Element) -> None:
    comments_path = tmp_path / "word" / "comments.xml"
    tree = etree.ElementTree(root)
    tree.write(str(comments_path), xml_declaration=True, encoding="UTF-8", standalone=True)


def _append_comment(root: etree._Element, comment_id: str, text: str) -> None:
    comment = etree.SubElement(root, qn("w:comment"))
    comment.set(qn("w:id"), comment_id)
    comment.set(qn("w:author"), "投稿辅助工具")
    comment.set(qn("w:date"), _word_date())
    paragraph = etree.SubElement(comment, qn("w:p"))
    run = etree.SubElement(paragraph, qn("w:r"))
    t = etree.SubElement(run, qn("w:t"))
    t.text = text


def _comment_text(item: dict[str, Any], selected: bool) -> str:
    parts = []
    issue = str(item.get("issue_type") or "投稿合规检查")
    comment = str(item.get("comment") or "").strip()
    rationale = str(item.get("rationale") or "").strip()
    policy_note = str(item.get("policy_note") or "").strip()
    parts.append(f"[{item.get('id')}] {issue}")
    if comment:
        parts.append(comment)
    if rationale:
        parts.append(f"依据：{rationale}")
    if policy_note:
        parts.append(f"规则：{policy_note}")
    if selected and item.get("clean_applicable"):
        parts.append("状态：已按你的勾选写入 clean 版，并在本批注版显示为修订。")
    else:
        parts.append("状态：未写入 clean 版，仅作为批注提醒。")
    return "\n".join(parts)


def _find_target_paragraph(root: etree._Element, item: dict[str, Any]) -> etree._Element | None:
    original = str(item.get("original_text") or "").strip()
    location = str(item.get("location") or "").strip()
    candidates = [value for value in (original, location) if value]
    paragraphs = root.xpath("//w:body/w:p", namespaces=NS)
    for needle in candidates:
        for paragraph in paragraphs:
            if needle and needle in _paragraph_text(paragraph):
                return paragraph
    return None


def _last_paragraph(root: etree._Element) -> etree._Element | None:
    paragraphs = root.xpath("//w:body/w:p", namespaces=NS)
    return paragraphs[-1] if paragraphs else None


def _paragraph_text(paragraph: etree._Element) -> str:
    return "".join(paragraph.xpath(".//w:t/text() | .//w:delText/text()", namespaces=NS))


def _replace_paragraph_text_with_revision(
    paragraph: etree._Element,
    original: str,
    suggested: str,
    revision_id: int,
    comment_id: str,
) -> int:
    text = _paragraph_text(paragraph)
    before, _, after = text.partition(original)
    if not _:
        _add_comment_range(paragraph, comment_id)
        return revision_id
    props = paragraph.find(qn("w:pPr"))
    for child in list(paragraph):
        paragraph.remove(child)
    if props is not None:
        paragraph.append(props)
    paragraph.append(_comment_start(comment_id))
    if before:
        paragraph.append(_run(before))
    paragraph.append(_deleted_run(original, revision_id))
    revision_id += 1
    paragraph.append(_inserted_run(suggested, revision_id))
    revision_id += 1
    if after:
        paragraph.append(_run(after))
    paragraph.append(_comment_end(comment_id))
    paragraph.append(_comment_ref(comment_id))
    return revision_id


def _insert_revision_paragraph(
    root: etree._Element,
    target: etree._Element | None,
    text: str,
    revision_id: int,
    comment_id: str,
) -> None:
    paragraph = etree.Element(qn("w:p"))
    paragraph.append(_comment_start(comment_id))
    paragraph.append(_inserted_run(text, revision_id))
    paragraph.append(_comment_end(comment_id))
    paragraph.append(_comment_ref(comment_id))
    body = root.find(qn("w:body"))
    if body is None:
        return
    if target is not None and target.getparent() is body:
        body.insert(body.index(target), paragraph)
    else:
        sect_pr = body.find(qn("w:sectPr"))
        if sect_pr is not None:
            body.insert(body.index(sect_pr), paragraph)
        else:
            body.append(paragraph)


def _add_comment_range(paragraph: etree._Element, comment_id: str) -> None:
    paragraph.insert(0, _comment_start(comment_id))
    paragraph.append(_comment_end(comment_id))
    paragraph.append(_comment_ref(comment_id))


def _comment_start(comment_id: str) -> etree._Element:
    element = etree.Element(qn("w:commentRangeStart"))
    element.set(qn("w:id"), comment_id)
    return element


def _comment_end(comment_id: str) -> etree._Element:
    element = etree.Element(qn("w:commentRangeEnd"))
    element.set(qn("w:id"), comment_id)
    return element


def _comment_ref(comment_id: str) -> etree._Element:
    run = etree.Element(qn("w:r"))
    ref = etree.SubElement(run, qn("w:commentReference"))
    ref.set(qn("w:id"), comment_id)
    return run


def _run(text: str) -> etree._Element:
    run = etree.Element(qn("w:r"))
    t = etree.SubElement(run, qn("w:t"))
    t.set(f"{{{XML_NS}}}space", "preserve")
    t.text = text
    return run


def _deleted_run(text: str, revision_id: int) -> etree._Element:
    deleted = etree.Element(qn("w:del"))
    deleted.set(qn("w:id"), str(revision_id))
    deleted.set(qn("w:author"), "投稿辅助工具")
    deleted.set(qn("w:date"), _word_date())
    run = etree.SubElement(deleted, qn("w:r"))
    t = etree.SubElement(run, qn("w:delText"))
    t.set(f"{{{XML_NS}}}space", "preserve")
    t.text = text
    return deleted


def _inserted_run(text: str, revision_id: int) -> etree._Element:
    inserted = etree.Element(qn("w:ins"))
    inserted.set(qn("w:id"), str(revision_id))
    inserted.set(qn("w:author"), "投稿辅助工具")
    inserted.set(qn("w:date"), _word_date())
    inserted.append(_run(text))
    return inserted


def _next_revision_id(root: etree._Element) -> int:
    ids = []
    for node in root.xpath("//w:ins | //w:del", namespaces=NS):
        value = node.get(qn("w:id"))
        if value and value.isdigit():
            ids.append(int(value))
    return max(ids, default=0) + 1


def _ensure_comments_relationship(tmp_path: Path) -> None:
    rels_path = tmp_path / "word" / "_rels" / "document.xml.rels"
    rels_path.parent.mkdir(parents=True, exist_ok=True)
    if rels_path.exists():
        tree = etree.parse(str(rels_path))
        root = tree.getroot()
    else:
        root = etree.Element(f"{{{REL_NS}}}Relationships", nsmap={None: REL_NS})
        tree = etree.ElementTree(root)
    existing = root.xpath("//*[local-name()='Relationship' and @Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments']")
    if not existing:
        ids = []
        for rel in root.xpath("//*[local-name()='Relationship']"):
            rel_id = rel.get("Id", "")
            if rel_id.startswith("rId") and rel_id[3:].isdigit():
                ids.append(int(rel_id[3:]))
        relationship = etree.SubElement(root, f"{{{REL_NS}}}Relationship")
        relationship.set("Id", f"rId{max(ids, default=0) + 1}")
        relationship.set("Type", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments")
        relationship.set("Target", "comments.xml")
    tree.write(str(rels_path), xml_declaration=True, encoding="UTF-8", standalone=True)


def _ensure_comments_content_type(tmp_path: Path) -> None:
    content_path = tmp_path / "[Content_Types].xml"
    tree = etree.parse(str(content_path))
    root = tree.getroot()
    exists = root.xpath("//*[local-name()='Override' and @PartName='/word/comments.xml']")
    if not exists:
        override = etree.SubElement(root, f"{{{CT_NS}}}Override")
        override.set("PartName", "/word/comments.xml")
        override.set("ContentType", "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml")
    tree.write(str(content_path), xml_declaration=True, encoding="UTF-8", standalone=True)


def _ensure_track_revisions(tmp_path: Path) -> None:
    settings_path = tmp_path / "word" / "settings.xml"
    if not settings_path.exists():
        root = etree.Element(qn("w:settings"), nsmap={"w": W_NS})
        tree = etree.ElementTree(root)
    else:
        tree = etree.parse(str(settings_path))
        root = tree.getroot()
    if root.find(qn("w:trackRevisions")) is None:
        root.insert(0, etree.Element(qn("w:trackRevisions")))
    tree.write(str(settings_path), xml_declaration=True, encoding="UTF-8", standalone=True)


def _zip_dir(src_dir: Path, output_path: str | Path) -> None:
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for root, _, files in os.walk(src_dir):
            for filename in files:
                full_path = Path(root) / filename
                archive.write(full_path, full_path.relative_to(src_dir).as_posix())


def _strip_comments_and_revisions(docx_path: str | Path) -> None:
    docx_path = Path(docx_path)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        with zipfile.ZipFile(docx_path) as archive:
            archive.extractall(tmp_path)
        document_xml = tmp_path / "word" / "document.xml"
        if document_xml.exists():
            tree = etree.parse(str(document_xml))
            root = tree.getroot()
            for inserted in list(root.xpath("//w:ins | //w:moveTo", namespaces=NS)):
                parent = inserted.getparent()
                if parent is None:
                    continue
                index = parent.index(inserted)
                for child in list(inserted):
                    parent.insert(index, child)
                    index += 1
                parent.remove(inserted)
            for deleted in list(root.xpath("//w:del | //w:moveFrom", namespaces=NS)):
                parent = deleted.getparent()
                if parent is not None:
                    parent.remove(deleted)
            for marker in list(root.xpath("//w:commentRangeStart | //w:commentRangeEnd", namespaces=NS)):
                parent = marker.getparent()
                if parent is not None:
                    parent.remove(marker)
            for ref_run in list(root.xpath("//w:r[w:commentReference]", namespaces=NS)):
                parent = ref_run.getparent()
                if parent is not None:
                    parent.remove(ref_run)
            tree.write(str(document_xml), xml_declaration=True, encoding="UTF-8", standalone=True)

        comments_path = tmp_path / "word" / "comments.xml"
        if comments_path.exists():
            comments_path.unlink()
        rels_path = tmp_path / "word" / "_rels" / "document.xml.rels"
        if rels_path.exists():
            rels_tree = etree.parse(str(rels_path))
            rels_root = rels_tree.getroot()
            for rel in list(rels_root.xpath("//*[local-name()='Relationship' and @Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments']")):
                rel.getparent().remove(rel)
            rels_tree.write(str(rels_path), xml_declaration=True, encoding="UTF-8", standalone=True)
        content_path = tmp_path / "[Content_Types].xml"
        if content_path.exists():
            content_tree = etree.parse(str(content_path))
            content_root = content_tree.getroot()
            for override in list(content_root.xpath("//*[local-name()='Override' and @PartName='/word/comments.xml']")):
                override.getparent().remove(override)
            content_tree.write(str(content_path), xml_declaration=True, encoding="UTF-8", standalone=True)
        settings_path = tmp_path / "word" / "settings.xml"
        if settings_path.exists():
            settings_tree = etree.parse(str(settings_path))
            settings_root = settings_tree.getroot()
            for node in list(settings_root.xpath("//w:trackRevisions", namespaces=NS)):
                node.getparent().remove(node)
            settings_tree.write(str(settings_path), xml_declaration=True, encoding="UTF-8", standalone=True)
        cleaned_path = docx_path.with_suffix(".cleaned.docx")
        _zip_dir(tmp_path, cleaned_path)
        cleaned_path.replace(docx_path)


def _word_date() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
