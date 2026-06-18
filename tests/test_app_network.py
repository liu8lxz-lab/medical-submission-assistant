from __future__ import annotations

from pathlib import Path
from unittest.mock import patch
import unittest

import app
from app import advertised_urls


class AppNetworkTests(unittest.TestCase):
    def test_default_lan_binding_advertises_local_url(self) -> None:
        urls = advertised_urls("0.0.0.0", 8765)
        self.assertIn(("Local", "http://127.0.0.1:8765"), urls)

    def test_public_url_is_advertised_as_fixed_address(self) -> None:
        urls = advertised_urls("0.0.0.0", 8765, "http://manuscript-tool.local:8765/")
        self.assertEqual(urls[0], ("Fixed", "http://manuscript-tool.local:8765"))

    def test_loopback_binding_stays_explicit_when_requested(self) -> None:
        urls = advertised_urls("127.0.0.1", 8765)
        self.assertEqual(urls, [("Bound", "http://127.0.0.1:8765")])

    def test_public_dir_uses_pyinstaller_bundle_root_when_frozen(self) -> None:
        with patch.object(app.sys, "_MEIPASS", "/tmp/submission_assistant_bundle", create=True):
            self.assertEqual(app.public_dir(), Path("/tmp/submission_assistant_bundle/public"))


if __name__ == "__main__":
    unittest.main()
