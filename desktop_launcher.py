#!/usr/bin/env python3
"""Windows desktop launcher for the submission assistant."""

from __future__ import annotations

import os
import socket
import webbrowser
from http.server import ThreadingHTTPServer

from app import create_server, print_server_banner


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_PORT_ATTEMPTS = 50


def find_available_port(host: str = DEFAULT_HOST, start_port: int = DEFAULT_PORT, max_attempts: int = MAX_PORT_ATTEMPTS) -> int:
    if start_port <= 0:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((host, 0))
            return int(probe.getsockname()[1])
    for port in range(start_port, start_port + max_attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((host, port))
            except OSError:
                continue
        return port
    raise RuntimeError(f"No available localhost port found from {start_port} to {start_port + max_attempts - 1}.")


def open_browser(url: str) -> bool:
    try:
        return bool(webbrowser.open_new_tab(url))
    except Exception:
        return False


def build_desktop_server(host: str = DEFAULT_HOST, start_port: int = DEFAULT_PORT) -> tuple[ThreadingHTTPServer, int]:
    if start_port <= 0:
        httpd = create_server(host, 0)
        return httpd, int(httpd.server_address[1])
    port = find_available_port(host, start_port)
    try:
        return create_server(host, port), port
    except OSError:
        for candidate in range(port + 1, start_port + MAX_PORT_ATTEMPTS):
            try:
                return create_server(host, candidate), candidate
            except OSError:
                continue
        raise


def main() -> None:
    host = os.environ.get("APP_HOST", DEFAULT_HOST)
    start_port = int(os.environ.get("APP_PORT", str(DEFAULT_PORT)))
    httpd, port = build_desktop_server(host, start_port)
    url = f"http://{host}:{port}/"
    print_server_banner(host, port, url)
    print("Browser URL:", url)
    print("Close this window or press Ctrl+C to stop the application.")
    if not open_browser(url):
        print("Could not open the browser automatically. Please open the URL above manually.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
