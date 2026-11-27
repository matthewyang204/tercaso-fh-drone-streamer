"""Pure-Python FH session: control handshake plus framed TCP video."""

from __future__ import annotations

import socket
from collections.abc import Iterator

from fh_protocol import FhControl
from fh_stream import FhFrameParser


class FhClient:
    def __init__(self, ip: str, port: int, username: str, password: str,
                 aes_key: str, *, encoder_id: int = 2,
                 device_type: int = 9, timeout: float = 5.0,
                 idle_timeout: float = 15.0):
        self.control = FhControl(ip, port, username, password, aes_key, timeout, device_type)
        self.encoder_id = encoder_id
        self.timeout = timeout
        self.idle_timeout = idle_timeout
        self.stream_socket: socket.socket | None = None
        self.parser = FhFrameParser()

    def start(self) -> None:
        self.control.login()
        try:
            self.stream_socket = socket.create_connection(
                (self.control.ip, self.control.port), self.timeout)
            self.control.request_preview(self.stream_socket,
                                         encoder_id=self.encoder_id)
            self.stream_socket.settimeout(self.idle_timeout)
        except Exception:
            self.close()
            raise

    def frames(self) -> Iterator[bytes]:
        if self.stream_socket is None:
            raise RuntimeError("call start() before reading frames")
        while True:
            try:
                chunk = self.stream_socket.recv(64 * 1024)
            except socket.timeout as exc:
                raise ConnectionError(
                    f"no FH video data for {self.idle_timeout:g} seconds"
                ) from exc
            if not chunk:
                return
            yield from self.parser.feed(chunk)

    def close(self) -> None:
        if self.stream_socket is not None:
            try:
                self.control.stop_preview(self.stream_socket)
            except (OSError, ValueError, RuntimeError, TimeoutError):
                pass
            self.stream_socket.close()
            self.stream_socket = None
        self.control.close()
