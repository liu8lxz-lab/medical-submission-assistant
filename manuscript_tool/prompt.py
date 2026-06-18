"""Prompt construction for external web AI review."""

from __future__ import annotations

import re
from typing import Any


def build_review_prompt(
    journal_name: str,
    guideline_text: str,
    analysis: dict[str, Any],
    guideline_url: str = "",
    author_info: dict[str, Any] | None = None,
    author_info_source: str = "provided",
) -> str:
    title_page = "\n".join(analysis.get("title_page", [])[:12])
    abstract = "\n".join(analysis.get("abstract", [])[:20])
    keywords = "\n".join(analysis.get("keywords", [])[:5])
    declarations = "\n".join(analysis.get("declarations", [])[:20])
    protected = "\n".join(analysis.get("protected_items", [])[:40])
    guideline_source = _guideline_source_block(guideline_url, guideline_text)
    author_info_block = _author_info_block(author_info, author_info_source)
    body = f"""
你是医学论文期刊投稿合规审查助手。请根据目标期刊 author guidelines 审查主文稿的投稿合规问题。

目标期刊：{journal_name or "未填写"}

强制安全边界：
1. 不直接改图、表、图题、表题、坐标轴、图例、单位、小数位、显著性标记；这些只能提出批注提醒。
2. 不默认修改参考文献；只检查并提醒，不改正文引用编号、EndNote/Zotero 域代码、DOI、期刊缩写或文末列表。
3. 不直接处理补充材料、补充表、补充图、checklist、原始数据、代码附件；只提醒需要单独检查和命名。
4. clean 版只能建议轻量合规修改：title page、abstract、keywords、declarations、伦理、基金、利益冲突、数据可用性声明。
5. 如果原稿缺少伦理、基金、利益冲突、数据可用性声明，请明确指出缺失位置和建议声明文本。

请在网页端 AI 中同步读取用户上传的完整 Word 原稿；下方稿件抽取信息只是定位辅助，不能替代全文阅读。

通用格式规则由本地工具自动应用，无需在 JSON 中重复建议：全文 Times New Roman 10 号、1.5 倍行距、插入行号和页码、正文段落首行缩进 1.5 字符、摘要不缩进、主文 Introduction 到 Conclusion 一级标题编号、表格上下边框 1.5 磅且表内字体 9 号。

请重点检查 title page 作者信息：
1. 作者姓名后的单位编号是否和单位列表对应。
2. 是否存在共同第一作者；如果存在，应提醒用 # 标识。
3. 是否存在共同通讯作者；如果存在，应提醒用 * 标识。
4. 如果缺少贡献说明或通讯作者说明，请输出 title page/declarations 相关建议。
5. 如果有结构化作者信息，请优先用它核对 title page 标记；如果该信息标注为自动抽取候选，请只把它当作待确认线索。若结构化信息与稿件 title page 不一致，不要擅自改作者顺序，输出 title_page_author_marker 问题提醒人工核对。

请只输出严格 JSON，不要输出 Markdown。JSON 形状如下：
{{
  "guideline_source": {{
    "journal_name": "你核对后的期刊名称",
    "official_url": "官方 author guidelines URL；如果无法访问则为空字符串",
    "publisher_or_site": "出版社、期刊官网或投稿系统名称",
    "access_status": "accessed | unavailable | user_provided",
    "source_note": "简要说明你如何确认该指南来源"
  }},
  "issues": [
    {{
      "id": "S001",
      "section": "title page | abstract | keywords | declarations | figure/table | references | supplemental | other",
      "location": "尽量具体的位置，例如 Abstract paragraph 1 或 Declarations",
      "issue_type": "missing_statement | wrong_location | length_limit | keyword_count | required_heading | title_page_author_marker | figure_table_check | reference_check | supplemental_check | other",
      "severity": "high | medium | low",
      "original_text": "原文中需要定位的短文本；若是缺失项则为空字符串",
      "suggested_text": "可写入 clean 版的替换或新增文本；图表/参考文献/补充材料必须为空字符串或仅说明不要写入",
      "allow_clean_edit": true,
      "comment": "写入 Word 批注的中文提醒",
      "rationale": "对应指南依据，简短说明"
    }}
  ]
}}

当 section 是 figure/table、references、supplemental 时，allow_clean_edit 必须是 false。

{guideline_source}

{author_info_block}

【稿件抽取信息】
Title page:
{_trim(title_page, 2500)}

Abstract:
{_trim(abstract, 3500)}

Keywords:
{_trim(keywords, 1000)}

Declarations:
{_trim(declarations, 3000)}

Protected items to check by comment only:
{_trim(protected, 3000)}
""".strip()
    return body


def _guideline_source_block(guideline_url: str, guideline_text: str) -> str:
    guideline_url = guideline_url.strip()
    guideline_text = guideline_text.strip()
    if guideline_url:
        excerpt = _trim(guideline_text, 2500) if guideline_text else "未提供摘录。请优先打开上方 URL 解析 author guidelines。"
        return f"""【目标期刊 author guidelines 来源】
用户提供的优先 URL：{guideline_url}

请优先打开并解析该 URL，同时核对它是否为目标期刊官方 author guidelines。若你的当前环境无法访问 URL，请自行检索官方指南；如仍无法访问，请基于下方摘录审查，并在 guideline_source.access_status 中标为 unavailable。

【author guidelines 摘录（可选，非全文）】
{excerpt}"""
    if guideline_text:
        return f"""【目标期刊 author guidelines 来源】
用户未提供 URL，但提供了指南文本或摘录。请先自行检索目标期刊官方 author guidelines 核对来源；若无法访问官方网页，再基于下方摘录审查，并在 guideline_source.source_note 中说明。

【author guidelines 摘录（非全文）】
{_trim(guideline_text, 7000)}"""
    return f"""【目标期刊 author guidelines 文本】
用户未提供 author guidelines URL、文本或 PDF。请先联网检索目标期刊官方 author guidelines，优先使用期刊官网、出版社官网或投稿系统页面；核对期刊名称、出版社/官网、ISSN 或 journal identity，避免同名期刊、分刊或非官方页面。若无法联网访问，请在 guideline_source.access_status 中标为 unavailable，并输出一条 high severity 问题，提醒需要人工提供官方 author guidelines 来源。"""


def build_cover_letter_prompt(
    journal_name: str,
    guideline_text: str,
    analysis: dict[str, Any],
    guideline_url: str = "",
    author_info: dict[str, Any] | None = None,
    author_info_source: str = "provided",
) -> str:
    title_page = "\n".join(analysis.get("title_page", [])[:14])
    abstract = "\n".join(analysis.get("abstract", [])[:24])
    methods = _section_excerpt(analysis, {"methods", "materials and methods", "patients and methods"}, 1800)
    results = _section_excerpt(analysis, {"results"}, 1800)
    conclusion = _section_excerpt(analysis, {"conclusion", "conclusions"}, 1200)
    declarations = "\n".join(analysis.get("declarations", [])[:16])
    guideline_source = _cover_letter_guideline_block(guideline_url, guideline_text)
    author_info_block = _author_info_block(author_info, author_info_source)
    return f"""
你是一名资深的医学专家和医学 SCI 期刊编辑。请仔细阅读我上传的完整论文 Word 原稿，并帮我撰写一份用于投稿至 {journal_name or "[目标期刊]"} 期刊的英文 cover letter。

重要工作流程：
1. 请先阅读完整论文原稿；下方抽取信息只作为辅助，不替代全文阅读。
2. 请检索 {journal_name or "目标期刊"} 的官方 author guidelines 或 cover letter instructions，优先使用期刊官网、出版社官网或投稿系统页面。
3. 如果用户提供了 author guidelines URL 或摘录，请优先核对该来源是否官方；如果无法访问指南，请在输出 cover letter 前用一句中文说明“未能访问期刊 cover letter 要求，需人工复核”，然后仍按通用 SCI cover letter 格式撰写。
4. 如果有结构化作者信息，请优先使用其中的通讯作者、落款作者、单位和邮箱；如果该信息标注为自动抽取候选，请结合完整 Word 原稿核对后再使用，不要自行改变作者顺序或共同贡献标记。

{guideline_source}

{author_info_block}

Cover letter 写作要求：
1. 第一段表述我们现在向贵刊投稿标题为 XX 的论文。请基于完整稿件准确提取标题，并概括此论文在怎样的患者中，使用怎样的研究设计和统计学方法，完成了怎样的分析，得出了怎样的结果与结论。患者信息应包括诊断、关键特征、单中心或多中心、回顾性或前瞻性；统计方法如 PSM、训练/验证队列、回归、Cox、ROC、机器学习、敏感性分析等，只有稿件确实使用时才写。
2. 第二段简明扼要地从创新性、实用性、可行性角度，总结本研究可能具有的潜在价值；必要时可用 firstly, secondly 等逻辑连接。
3. 语言要专业、简洁、精准，语气谨慎、恭敬，上下文之间要有逻辑性。
4. 全文约 200 English words，不要啰嗦。
5. 符合专业 SCI 投稿 cover letter 格式，落款使用排名最末尾的通讯作者、单位和通讯方式；如果稿件无法明确识别最末尾通讯作者或邮箱，请用 [Corresponding author name]、[Affiliation]、[Email] 占位并保持英文正文可直接替换。
6. 使用连贯段落呈现，不要使用多层级标题，不要使用破折号。
7. 不要插入引用文献，不要编造未在稿件中出现的结果、统计方法、创新性或通讯作者信息。
8. 只输出英文 cover letter 正文；不要输出 JSON，不要输出解释性中文，不要输出检查清单。

【稿件抽取信息，仅供辅助】
Title page:
{_trim(title_page, 2500)}

Abstract:
{_trim(abstract, 3500)}

Methods-related excerpts:
{_trim(methods, 1800)}

Results excerpts:
{_trim(results, 1800)}

Conclusion excerpts:
{_trim(conclusion, 1200)}

Declarations:
{_trim(declarations, 1800)}
""".strip()


def _cover_letter_guideline_block(guideline_url: str, guideline_text: str) -> str:
    guideline_url = guideline_url.strip()
    guideline_text = guideline_text.strip()
    if guideline_url:
        excerpt = _trim(guideline_text, 1800) if guideline_text else "未提供摘录。"
        return f"""【期刊指南优先来源】
用户提供 URL：{guideline_url}
请优先检查该 URL 中是否有 cover letter 格式、声明、编辑称呼、投稿类别或伦理合规声明要求。
摘录：
{excerpt}"""
    if guideline_text:
        return f"""【期刊指南摘录】
用户未提供 URL，但提供了以下指南摘录。请仍尽量检索官方页面核对 cover letter 要求。
{_trim(guideline_text, 2500)}"""
    return "【期刊指南来源】用户未提供 URL 或摘录。请自行检索官方 cover letter 或 author guidelines 要求。"


def _author_info_block(author_info: dict[str, Any] | None, source: str = "provided") -> str:
    if not author_info:
        return "【用户确认的作者信息】\n用户未填写结构化作者信息。请从完整 Word 原稿的 title page 中提取作者顺序、单位编号、共同第一作者、通讯作者、邮箱和 cover letter 落款信息；无法确认时使用占位符并提醒人工核对。"
    authors = author_info.get("authors", [])
    if source == "inferred":
        lines = ["【本地工具自动抽取的作者候选信息】", "这些信息尚未人工确认。请结合完整 Word title page 核对作者顺序、单位编号、共同第一作者、通讯作者和邮箱。"]
    else:
        lines = ["【用户确认的作者信息】"]
    if isinstance(authors, list) and authors:
        lines.append("Authors:")
        for index, item in enumerate(authors, start=1):
            if not isinstance(item, dict):
                continue
            flags = []
            if item.get("equal_first"):
                flags.append("# equal first author")
            if item.get("corresponding"):
                flags.append("* corresponding author")
            if item.get("signoff"):
                flags.append("cover letter signoff")
            detail = [
                f"{index}. {str(item.get('name') or '').strip() or '[name missing]'}",
                f"affiliations: {str(item.get('affiliations') or '').strip() or '[not provided]'}",
            ]
            email = str(item.get("email") or "").strip()
            orcid = str(item.get("orcid") or "").strip()
            if email:
                detail.append(f"email: {email}")
            if orcid:
                detail.append(f"ORCID: {orcid}")
            if flags:
                detail.append(f"markers: {', '.join(flags)}")
            lines.append("; ".join(detail))
    affiliations = str(author_info.get("affiliations_text") or "").strip()
    if affiliations:
        lines.append("Affiliations:")
        lines.append(_trim(affiliations, 1500))
    signoff_author = str(author_info.get("signoff_author") or "").strip()
    signoff_contact = str(author_info.get("signoff_contact") or "").strip()
    if signoff_author or signoff_contact:
        lines.append("Cover letter signoff override:")
        lines.append(f"author: {signoff_author or '[not provided]'}")
        lines.append(f"contact: {signoff_contact or '[not provided]'}")
    if len(lines) == 1:
        lines.append("用户打开了作者信息模块，但未填写有效作者信息。")
    if source == "inferred":
        lines.append("Use this structured author information as editable extraction candidates, not as final confirmed authorship metadata.")
    else:
        lines.append("Use this structured author information as the user-confirmed source when drafting the cover letter or checking title page markers.")
    return _trim("\n".join(lines), 3500)


def _section_excerpt(analysis: dict[str, Any], headings: set[str], limit: int) -> str:
    paragraphs = analysis.get("paragraphs", [])
    if not isinstance(paragraphs, list):
        return ""
    chunks: list[str] = []
    collecting = False
    for item in paragraphs:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        key = _heading_key(text)
        if key in headings:
            collecting = True
            chunks.append(text)
            continue
        if collecting and _looks_like_major_heading(key):
            break
        if collecting:
            chunks.append(text)
        if len("\n".join(chunks)) > limit:
            break
    return _trim("\n".join(chunks), limit)


def _heading_key(text: str) -> str:
    text = re.sub(r"^\s*(?:\d+(?:\.\d+)*|[IVX]+)[.)]?\s+", "", text, flags=re.I)
    return text.strip().lower().rstrip(":")


def _looks_like_major_heading(key: str) -> bool:
    return key in {
        "abstract",
        "introduction",
        "materials and methods",
        "methods",
        "patients and methods",
        "results",
        "discussion",
        "conclusion",
        "conclusions",
        "references",
        "declarations",
    }


def _trim(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "\n【以上为节选。请以上传的完整 Word 原稿或官方指南原文为准，不要仅凭节选判断后文不存在。】"
