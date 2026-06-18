from __future__ import annotations

import unittest

from manuscript_tool.prompt import build_cover_letter_prompt, build_review_prompt


class PromptTests(unittest.TestCase):
    def test_guideline_url_replaces_full_guideline_text(self) -> None:
        long_guideline = "A" * 20_000
        prompt = build_review_prompt(
            "Example Journal",
            long_guideline,
            {
                "title_page": ["Title", "Authors"],
                "abstract": ["Abstract", "Background text."],
                "keywords": ["Keywords: test"],
                "declarations": [],
                "protected_items": [],
            },
            "https://example.org/author-guidelines",
        )

        self.assertIn("用户提供的优先 URL：https://example.org/author-guidelines", prompt)
        self.assertIn("请优先打开并解析该 URL", prompt)
        self.assertIn('"guideline_source"', prompt)
        self.assertLess(len(prompt), 8_000)
        self.assertNotIn("A" * 5_000, prompt)
        self.assertNotIn("...[truncated for prompt length]...", prompt)
        self.assertIn("以上为节选", prompt)

    def test_review_prompt_searches_guidelines_when_no_source_is_available(self) -> None:
        prompt = build_review_prompt("Example Journal", "", {}, "")

        self.assertIn("请先联网检索目标期刊官方 author guidelines", prompt)
        self.assertIn("access_status", prompt)

    def test_guideline_text_is_kept_as_excerpt_when_no_url_is_available(self) -> None:
        guideline = "Requires structured abstract."
        prompt = build_review_prompt("Example Journal", guideline, {}, "")

        self.assertIn("用户未提供 URL，但提供了指南文本或摘录", prompt)
        self.assertIn(guideline, prompt)

    def test_cover_letter_prompt_contains_required_constraints(self) -> None:
        prompt = build_cover_letter_prompt(
            "Example Journal",
            "",
            {
                "title_page": ["Clinical Study Title", "Corresponding author: Jane Smith, Example Hospital, jane@example.org"],
                "abstract": ["Abstract", "Objective: To evaluate an intervention.", "Conclusion: The findings were clinically relevant."],
                "paragraphs": [
                    {"text": "Methods"},
                    {"text": "This was a retrospective single-center cohort study."},
                    {"text": "Results"},
                    {"text": "Propensity score matching was performed."},
                    {"text": "Conclusion"},
                    {"text": "The study supports cautious interpretation."},
                ],
            },
            "",
        )

        self.assertIn("Example Journal", prompt)
        self.assertIn("cover letter", prompt)
        self.assertIn("约 200 English words", prompt)
        self.assertIn("不要插入引用文献", prompt)
        self.assertIn("不要使用破折号", prompt)
        self.assertIn("排名最末尾的通讯作者", prompt)
        self.assertIn("请自行检索官方 cover letter 或 author guidelines", prompt)
        self.assertIn("Propensity score matching was performed.", prompt)

    def test_cover_letter_prompt_prioritizes_user_guideline_url(self) -> None:
        prompt = build_cover_letter_prompt("Example Journal", "Cover letter required.", {}, "https://example.org/for-authors")

        self.assertIn("用户提供 URL：https://example.org/for-authors", prompt)
        self.assertIn("优先检查该 URL", prompt)

    def test_review_prompt_includes_confirmed_author_info(self) -> None:
        prompt = build_review_prompt(
            "Example Journal",
            "",
            {"title_page": ["A clinical title", "Wei Zhang, Li Wang"], "abstract": [], "keywords": [], "declarations": [], "protected_items": []},
            "",
            {
                "authors": [
                    {"name": "Wei Zhang", "affiliations": "1", "equal_first": True, "corresponding": False, "signoff": False},
                    {"name": "Li Wang", "affiliations": "2", "email": "li@example.org", "equal_first": True, "corresponding": True, "signoff": True},
                ],
                "affiliations_text": "1. Department A\n2. Department B",
                "signoff_author": "Li Wang",
                "signoff_contact": "Department B; li@example.org",
            },
        )

        self.assertIn("用户确认的作者信息", prompt)
        self.assertIn("Wei Zhang", prompt)
        self.assertIn("# equal first author", prompt)
        self.assertIn("* corresponding author", prompt)
        self.assertIn("Li Wang", prompt)
        self.assertIn("不要擅自改作者顺序", prompt)
        self.assertIn("title_page_author_marker", prompt)

    def test_review_prompt_marks_inferred_author_info_as_unconfirmed(self) -> None:
        prompt = build_review_prompt(
            "Example Journal",
            "",
            {"title_page": ["A clinical title", "Wei Zhang1*, Li Wang2"], "abstract": [], "keywords": [], "declarations": [], "protected_items": []},
            "",
            {
                "authors": [
                    {"name": "Wei Zhang", "affiliations": "1", "corresponding": True},
                    {"name": "Li Wang", "affiliations": "2"},
                ],
                "affiliations_text": "1. Department A\n2. Department B",
            },
            "inferred",
        )

        self.assertIn("本地工具自动抽取的作者候选信息", prompt)
        self.assertIn("尚未人工确认", prompt)
        self.assertIn("待确认线索", prompt)

    def test_cover_letter_prompt_uses_confirmed_signoff_info(self) -> None:
        prompt = build_cover_letter_prompt(
            "Example Journal",
            "",
            {},
            "",
            {
                "authors": [
                    {"name": "First Author", "affiliations": "1", "equal_first": False, "corresponding": False, "signoff": False},
                    {"name": "Last Corresponding", "affiliations": "2", "email": "last@example.org", "corresponding": True, "signoff": True},
                ],
                "affiliations_text": "2. Department of Surgery, Example Hospital",
                "signoff_author": "Last Corresponding",
                "signoff_contact": "Department of Surgery, Example Hospital; last@example.org",
            },
        )

        self.assertIn("Last Corresponding", prompt)
        self.assertIn("last@example.org", prompt)
        self.assertIn("Cover letter signoff override", prompt)
        self.assertIn("优先使用其中的通讯作者、落款作者、单位和邮箱", prompt)


if __name__ == "__main__":
    unittest.main()
