from __future__ import annotations

import socket
import threading
from typing import Any

from waitress import create_server


def pick_free_port(host: str) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


class LocalServer:
    def __init__(self, app: Any, host: str = "127.0.0.1", port: int = 0) -> None:
        self.host = host
        self.port = port or pick_free_port(host)
        self.url = f"http://{self.host}:{self.port}"
        try:
            self._server = create_server(app, host=self.host, port=self.port)
        except OSError:
            if port == 0:
                raise
            self.port = pick_free_port(host)
            self.url = f"http://{self.host}:{self.port}"
            self._server = create_server(app, host=self.host, port=self.port)
        self._thread = threading.Thread(target=self._server.run, name="local-server", daemon=True)
        self._stopped = threading.Event()

    def start(self) -> None:
        self._thread.start()

    def wait(self) -> None:
        try:
            while self._thread.is_alive():
                self._thread.join(0.2)
        finally:
            self._stopped.set()

    def stop(self) -> None:
        self._server.close()
        self._stopped.set()
