from __future__ import annotations

import unittest

from manuscript_tool.authors import has_author_info, infer_author_info


class AuthorExtractionTests(unittest.TestCase):
    def test_infers_authors_affiliations_and_signoff_from_title_page(self) -> None:
        info = infer_author_info(
            {
                "title_page": [
                    "Clinical Study Title",
                    "Wei Zhang1#, Min Liu2#, Qiang Chen1*",
                    "1 Department of Surgery, Example Hospital, Shanghai, China",
                    "2 Department of Oncology, Example University, Shanghai, China",
                    "Corresponding author: Qiang Chen, qiang@example.org",
                    "Wei Zhang and Min Liu contributed equally to this work.",
                ]
            }
        )

        self.assertTrue(has_author_info(info))
        self.assertEqual([item["name"] for item in info["authors"]], ["Wei Zhang", "Min Liu", "Qiang Chen"])
        self.assertTrue(info["authors"][0]["equal_first"])
        self.assertTrue(info["authors"][1]["equal_first"])
        self.assertTrue(info["authors"][2]["corresponding"])
        self.assertTrue(info["authors"][2]["signoff"])
        self.assertEqual(info["authors"][2]["email"], "qiang@example.org")
        self.assertIn("Department of Surgery", info["affiliations_text"])
        self.assertEqual(info["signoff_author"], "Qiang Chen")

    def test_returns_empty_when_no_title_page_author_signal(self) -> None:
        info = infer_author_info({"title_page": ["A short title without author metadata"]})

        self.assertFalse(has_author_info(info))


if __name__ == "__main__":
    unittest.main()
