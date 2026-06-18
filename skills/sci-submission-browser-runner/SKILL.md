---
name: sci-submission-browser-runner
description: Semi-automate the local SCI manuscript submission assistant through a browser-based AI. Use when Codex should upload a .docx manuscript to the local tool, generate the journal review prompt, help run that prompt in a logged-in web AI session with explicit confirmation before transmitting medical files, extract the returned JSON, and paste it back into the local manuscript tool for parsing.
---

# SCI Submission Browser Runner

## Purpose

Run the local manuscript submission assistant and a web AI session as a confirmed, semi-automated workflow. This skill is for the user's own machine only. It relies on the local app at `http://127.0.0.1:8765/`, the Browser plugin, and the user's existing web AI login state.

## Required Inputs

- Manuscript `.docx` absolute path.
- Target journal name.
- Optional author guidelines URL, guidelines excerpt, or guidelines PDF.
- Optional web AI URL. If absent, use the already-open logged-in AI tab or ask the user to open one.

## Safety Rules

- Never upload or send a medical manuscript to the web AI without explicit user confirmation immediately before the action.
- Do not save or reuse web AI credentials.
- Do not bypass model selection. Ask the user to confirm the web AI page is set to `5.5 thinking / 深入`; if labels differ, let the user select the intended deep-thinking model manually.
- Do not auto-select clean edits, do not click the local tool's Word generation button, and do not modify figure/table, reference, or supplemental-material content.
- Use `http://127.0.0.1:8765/`, not `file://.../public/index.html`.

## Workflow

1. Verify the local app:
   - Check `http://127.0.0.1:8765/`.
   - If unavailable, ask the user to start the local app, or start it only if the user explicitly authorizes that in the current turn.
2. Open the local app in the in-app browser.
3. Fill the local form:
   - Upload the manuscript to `#manuscript`.
   - Fill `#journal`.
   - Fill `#guideline-url` and `#guideline-text` only when provided.
   - Submit with “抽取稿件并生成提示词”.
4. Read `#prompt-output`.
   - Confirm it is non-empty and mentions the target journal.
   - Leave `#cover-letter-prompt-output` alone unless the user specifically asks to run the cover letter prompt too.
5. Open or switch to the web AI page.
   - Ask the user to manually confirm the selected model is `5.5 thinking / 深入`.
   - State the exact manuscript path and destination before upload.
   - Wait for explicit user confirmation before attaching the Word file or pressing send.
6. Submit to the web AI:
   - Attach the same `.docx` manuscript.
   - Paste the review prompt.
   - Send only after the confirmation above.
7. Capture the AI result:
   - Prefer the latest assistant response copy button.
   - Fallback: read the latest response text from the DOM.
   - Final fallback: ask the user to copy the response text to the clipboard.
   - Save the raw response under `/private/tmp/sci_submission_browser_runner/`.
8. Extract JSON:
   - Run `scripts/extract_review_json.py --input RAW_TXT --output EXTRACTED_JSON`.
   - The script accepts pure JSON, fenced JSON, and JSON embedded in surrounding prose.
   - If extraction fails, show the error and keep the raw text for manual repair.
9. Paste back into the local app:
   - Return to `http://127.0.0.1:8765/`.
   - Fill `#ai-json` with the extracted JSON.
   - Click `#normalize-button`.
   - Verify the parsed count or suggestions table appears.
10. Stop at the suggestions list. Tell the user to review and tick allowed clean edits manually.

## Browser Notes

- Use the Browser plugin skill before controlling the in-app browser.
- For local app selectors, prefer stable IDs: `#manuscript`, `#journal`, `#guideline-url`, `#guideline-text`, `#prompt-output`, `#ai-json`, and `#normalize-button`.
- Web AI UI selectors are not stable. Prefer visible labels and user confirmation over brittle hard-coded selectors.

## JSON Extraction Script

Use:

```bash
python3 /Users/a682/.codex/skills/sci-submission-browser-runner/scripts/extract_review_json.py \
  --input "/private/tmp/sci_submission_browser_runner/raw_response.txt" \
  --output "/private/tmp/sci_submission_browser_runner/extracted_review.json"
```

If the skill is being tested from the project checkout before installation, use the same script path under `skills/sci-submission-browser-runner/scripts/`.
