#!/usr/bin/env python3
"""Extract a strict JSON payload from a web AI review response."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


FENCE_RE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)


def extract_json_text(text: str) -> str:
    candidates = [text.strip()]
    candidates.extend(match.group(1).strip() for match in FENCE_RE.finditer(text))
    candidates.extend(_balanced_json_candidates(text))
    errors: list[str] = []
    for candidate in candidates:
        if not candidate:
            continue
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError as exc:
            errors.append(f"{exc.msg} at {exc.lineno}:{exc.colno}")
            continue
        return json.dumps(value, ensure_ascii=False, indent=2)
    detail = "; ".join(errors[:3]) if errors else "no JSON-looking object or array found"
    raise ValueError(f"Could not extract valid JSON: {detail}")


def _balanced_json_candidates(text: str) -> list[str]:
    candidates: list[str] = []
    for opener, closer in (("{", "}"), ("[", "]")):
        starts = [index for index, char in enumerate(text) if char == opener]
        for start in starts:
            candidate = _scan_balanced(text, start, opener, closer)
            if candidate:
                candidates.append(candidate)
    return sorted(candidates, key=len, reverse=True)


def _scan_balanced(text: str, start: int, opener: str, closer: str) -> str:
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return text[start : index + 1].strip()
    return ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Raw web AI response text file.")
    parser.add_argument("--output", required=True, help="Path for extracted strict JSON.")
    args = parser.parse_args(argv)

    input_path = Path(args.input)
    output_path = Path(args.output)
    text = input_path.read_text(encoding="utf-8")
    try:
        extracted = extract_json_text(text)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(extracted + "\n", encoding="utf-8")
    print(str(output_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
