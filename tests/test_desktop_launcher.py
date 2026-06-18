from __future__ import annotations

import unittest
from unittest.mock import patch

from desktop_launcher import DEFAULT_HOST, build_desktop_server, find_available_port, open_browser


class DesktopLauncherTests(unittest.TestCase):
    def test_find_available_port_skips_occupied_start_port(self) -> None:
        calls = []

        class FakeSocket:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def setsockopt(self, *args):
                return None

            def bind(self, address):
                calls.append(address)
                if address[1] == 8765:
                    raise OSError("port occupied")

        with patch("desktop_launcher.socket.socket", return_value=FakeSocket()):
            port = find_available_port(DEFAULT_HOST, 8765, max_attempts=3)

        self.assertEqual(port, 8766)
        self.assertEqual(calls, [(DEFAULT_HOST, 8765), (DEFAULT_HOST, 8766)])

    def test_build_desktop_server_binds_loopback_host(self) -> None:
        class FakeServer:
            server_address = (DEFAULT_HOST, 8765)

        with patch("desktop_launcher.find_available_port", return_value=8765), patch(
            "desktop_launcher.create_server", return_value=FakeServer()
        ) as create_server:
            httpd, port = build_desktop_server(DEFAULT_HOST, 8765)

        self.assertEqual(httpd.server_address[0], DEFAULT_HOST)
        self.assertEqual(port, 8765)
        create_server.assert_called_once_with(DEFAULT_HOST, 8765)

    def test_open_browser_uses_default_browser_new_tab(self) -> None:
        with patch("desktop_launcher.webbrowser.open_new_tab", return_value=True) as opener:
            self.assertTrue(open_browser("http://127.0.0.1:8765/"))

        opener.assert_called_once_with("http://127.0.0.1:8765/")


if __name__ == "__main__":
    unittest.main()
