"""Heuristic author extraction from manuscript title pages."""

from __future__ import annotations

import re
from typing import Any


EMAIL_RE = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
AFFILIATION_WORD_RE = re.compile(
    r"\b(department|division|center|centre|hospital|university|institute|institution|school|college|laboratory|lab|clinic)\b",
    re.I,
)
NAME_LINE_PREFIX_RE = re.compile(r"^\s*(?:authors?|by)\s*[:：]\s*", re.I)
CORRESPONDING_RE = re.compile(r"\b(corresponding|correspondence|通讯)\b", re.I)
EQUAL_RE = re.compile(r"\b(equal(?:ly)?|co-?first|共同第一|contributed equally)\b", re.I)


def infer_author_info(analysis: dict[str, Any]) -> dict[str, object]:
    """Return best-effort author metadata extracted from title-page text.

    The output mirrors the frontend author form. It is intentionally conservative:
    it produces editable candidates rather than authoritative metadata.
    """

    title_page = [str(item).strip() for item in analysis.get("title_page", []) if str(item).strip()]
    if not title_page:
        return {}

    emails = _emails_from_lines(title_page)
    corresponding_line = _first_matching_line(title_page, CORRESPONDING_RE)
    equal_line = _first_matching_line(title_page, EQUAL_RE)
    author_line = _find_author_line(title_page)
    authors = _parse_author_line(author_line) if author_line else []

    corresponding_names = _names_from_statement(corresponding_line)
    equal_names = _names_from_statement(equal_line)

    if not authors and corresponding_names:
        authors = [
            {
                "order": 1,
                "name": corresponding_names[-1],
                "affiliations": "",
                "email": emails[-1] if emails else "",
                "orcid": "",
                "equal_first": False,
                "corresponding": True,
                "signoff": False,
            }
        ]

    for author in authors:
        name = str(author.get("name") or "")
        if _name_matches(name, corresponding_names) or author.get("corresponding"):
            author["corresponding"] = True
        if _name_matches(name, equal_names) or author.get("equal_first"):
            author["equal_first"] = True

    if authors and emails:
        corresponding_authors = [item for item in authors if item.get("corresponding")]
        if corresponding_authors:
            corresponding_authors[-1]["email"] = str(corresponding_authors[-1].get("email") or emails[-1])
        elif corresponding_line:
            authors[-1]["corresponding"] = True
            authors[-1]["email"] = str(authors[-1].get("email") or emails[-1])

    signoff_index = _last_corresponding_index(authors)
    if signoff_index is not None:
        authors[signoff_index]["signoff"] = True

    affiliations_text = "\n".join(_affiliation_lines(title_page, author_line))
    signoff_author = str(authors[signoff_index]["name"]) if signoff_index is not None else ""
    signoff_contact = _signoff_contact(signoff_author, affiliations_text, emails)

    if not authors and not affiliations_text and not signoff_contact:
        return {}
    return {
        "authors": authors,
        "affiliations_text": affiliations_text,
        "signoff_author": signoff_author,
        "signoff_contact": signoff_contact,
    }


def has_author_info(author_info: dict[str, object] | None) -> bool:
    if not author_info:
        return False
    authors = author_info.get("authors")
    if isinstance(authors, list) and any(isinstance(item, dict) and _has_author_fields(item) for item in authors):
        return True
    return any(str(author_info.get(key) or "").strip() for key in ("affiliations_text", "signoff_author", "signoff_contact"))


def _has_author_fields(item: dict[str, object]) -> bool:
    text_fields = any(str(item.get(key) or "").strip() for key in ("name", "affiliations", "email", "orcid"))
    flags = any(bool(item.get(key)) for key in ("equal_first", "corresponding", "signoff"))
    return text_fields or flags


def _find_author_line(lines: list[str]) -> str:
    candidates: list[tuple[int, str]] = []
    for index, line in enumerate(lines[:10]):
        if _is_non_author_line(line):
            continue
        normalized = NAME_LINE_PREFIX_RE.sub("", line).strip()
        if not normalized:
            continue
        if index == 0 and normalized == line.strip() and not NAME_LINE_PREFIX_RE.search(line):
            continue
        if _looks_like_author_line(normalized):
            candidates.append((index, normalized))
    if not candidates:
        return ""
    prefixed = [item for item in candidates if NAME_LINE_PREFIX_RE.search(lines[item[0]])]
    if prefixed:
        return prefixed[0][1]
    multi_name = [item for item in candidates if _name_token_count(item[1]) >= 2]
    if multi_name:
        return multi_name[0][1]
    return candidates[0][1]


def _looks_like_author_line(line: str) -> bool:
    if EMAIL_RE.search(line) or AFFILIATION_WORD_RE.search(line):
        return False
    if len(line) > 280:
        return False
    if "," in line or ";" in line:
        return _name_token_count(line) >= 2
    return bool(re.search(r"[A-Z][A-Za-z'.-]+\s+[A-Z][A-Za-z'.-]+", line))


def _name_token_count(line: str) -> int:
    return len([token for token in _split_author_tokens(line) if _clean_author_name(token)])


def _is_non_author_line(line: str) -> bool:
    key = line.strip().lower().rstrip(":")
    if key in {"title page", "abstract", "keywords", "running title"}:
        return True
    if CORRESPONDING_RE.search(line) or EQUAL_RE.search(line):
        return True
    if line.lower().startswith(("affiliation", "institution", "funding", "conflict", "ethics")):
        return True
    return False


def _parse_author_line(line: str) -> list[dict[str, object]]:
    authors: list[dict[str, object]] = []
    for token in _split_author_tokens(line):
        raw = token.strip()
        name = _clean_author_name(raw)
        if not name:
            continue
        affiliations = ",".join(re.findall(r"(?:^|[^\d])(\d{1,2})(?=[,#*†‡\s]*$|[,#*†‡])", raw))
        if not affiliations:
            tail = re.search(r"(\d{1,2}(?:\s*,\s*\d{1,2})*)\s*[#*†‡]*\s*$", raw)
            affiliations = tail.group(1).replace(" ", "") if tail else ""
        authors.append(
            {
                "order": len(authors) + 1,
                "name": name,
                "affiliations": affiliations,
                "email": "",
                "orcid": "",
                "equal_first": "#" in raw or "†" in raw,
                "corresponding": "*" in raw or "‡" in raw,
                "signoff": False,
            }
        )
    return authors


def _split_author_tokens(line: str) -> list[str]:
    line = re.sub(r"\s+(?:and|&)\s+", ", ", line)
    return [part for part in re.split(r"\s*[,;]\s*", line) if part.strip()]


def _clean_author_name(token: str) -> str:
    token = EMAIL_RE.sub("", token)
    token = re.sub(r"\([^)]*(?:ORCID|equal|corresponding|contributed)[^)]*\)", "", token, flags=re.I)
    token = re.sub(r"[\d#*†‡,\s]+$", "", token)
    token = re.sub(r"^[#*†‡,\s]+", "", token)
    token = re.sub(r"\s+", " ", token).strip()
    if not token or len(token) < 3:
        return ""
    if AFFILIATION_WORD_RE.search(token) or ":" in token:
        return ""
    return token


def _emails_from_lines(lines: list[str]) -> list[str]:
    emails: list[str] = []
    for line in lines:
        for email in EMAIL_RE.findall(line):
            if email not in emails:
                emails.append(email)
    return emails


def _first_matching_line(lines: list[str], pattern: re.Pattern[str]) -> str:
    for line in lines:
        if pattern.search(line):
            return line
    return ""


def _names_from_statement(line: str) -> list[str]:
    if not line:
        return []
    line = EMAIL_RE.sub("", line)
    line = re.sub(r"(?i)\b(corresponding author|correspondence|email|e-mail|these authors|contributed equally|equal contribution)\b", "", line)
    line = re.sub(r"^[\s:：,;-]+", "", line)
    parts = _split_author_tokens(line)
    return [_clean_author_name(part) for part in parts if _clean_author_name(part)]


def _name_matches(name: str, candidates: list[str]) -> bool:
    normalized = _normalize_name(name)
    if not normalized:
        return False
    for candidate in candidates:
        candidate_norm = _normalize_name(candidate)
        if not candidate_norm:
            continue
        if normalized == candidate_norm or normalized in candidate_norm or candidate_norm in normalized:
            return True
    return False


def _normalize_name(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


def _affiliation_lines(lines: list[str], author_line: str) -> list[str]:
    result: list[str] = []
    seen_author_line = not author_line
    for line in lines:
        if author_line and line.strip() == author_line.strip():
            seen_author_line = True
            continue
        if not seen_author_line:
            continue
        if EMAIL_RE.search(line) or CORRESPONDING_RE.search(line) or EQUAL_RE.search(line):
            continue
        if re.match(r"^\s*(?:\d{1,2}|[*,#†‡])[\s.)-]+", line) or AFFILIATION_WORD_RE.search(line):
            if not _looks_like_author_line(line):
                result.append(line)
    return result


def _last_corresponding_index(authors: list[dict[str, object]]) -> int | None:
    for index in range(len(authors) - 1, -1, -1):
        if authors[index].get("corresponding"):
            return index
    return None


def _signoff_contact(signoff_author: str, affiliations_text: str, emails: list[str]) -> str:
    parts = []
    if affiliations_text:
        parts.append(affiliations_text.splitlines()[-1])
    if emails:
        parts.append(emails[-1])
    return "; ".join(part for part in parts if part)
