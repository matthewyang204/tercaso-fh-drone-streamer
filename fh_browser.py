"""Serve FH H.264 frames to browsers as a low-latency MJPEG stream."""

from __future__ import annotations

import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MjpegOutput:
    def __init__(self, ffmpeg: str, host: str = "127.0.0.1", port: int = 8090):
        executable = shutil.which(ffmpeg)
        if not executable:
            raise RuntimeError("ffmpeg is required for browser mode")
        self._condition = threading.Condition()
        self._frame: bytes | None = None
        self._frame_number = 0
        self._closed = False
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, _format, *_args):
                return

            def do_GET(self):
                if self.path in ("/", "/index.html"):
                    body = ("<!doctype html><meta name='viewport' content='width=device-width'>"
                            "<title>FH FPV</title><style>body{margin:0;background:#111;color:#eee;"
                            "font:14px sans-serif}img{display:block;width:100vw;height:auto}"
                            "p{padding:0 12px}</style><img src='/stream.mjpg'>"
                            "<p>Live FH FPV</p>").encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path != "/stream.mjpg":
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.send_header("Pragma", "no-cache")
                self.send_header("Connection", "close")
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()
                last_number = -1
                try:
                    while True:
                        with owner._condition:
                            owner._condition.wait_for(
                                lambda: owner._closed or owner._frame_number != last_number,
                                timeout=10.0,
                            )
                            if owner._closed:
                                return
                            jpeg = owner._frame
                            last_number = owner._frame_number
                        if jpeg is None:
                            continue
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n")
                        self.wfile.write(f"Content-Length: {len(jpeg)}\r\n\r\n".encode("ascii"))
                        self.wfile.write(jpeg + b"\r\n")
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

        self.server = ThreadingHTTPServer((host, port), Handler)
        self.server.daemon_threads = True
        self.host, self.port = self.server.server_address[:2]
        self._server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._server_thread.start()
        self.process = subprocess.Popen(
            [executable, "-hide_banner", "-loglevel", "error", "-fflags", "nobuffer",
             "-flags", "low_delay", "-f", "h264", "-i", "pipe:0", "-an",
             "-q:v", "5", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            bufsize=0,
        )
        self._reader_thread = threading.Thread(target=self._read_jpegs, daemon=True)
        self._reader_thread.start()

    @property
    def url(self) -> str:
        host = "127.0.0.1" if self.host == "0.0.0.0" else self.host
        return f"http://{host}:{self.port}/"

    def write_h264(self, frame: bytes) -> None:
        if self.process.poll() is not None or self.process.stdin is None:
            raise RuntimeError("ffmpeg exited while browser stream was active")
        self.process.stdin.write(frame)

    def _publish(self, jpeg: bytes) -> None:
        with self._condition:
            self._frame = jpeg
            self._frame_number += 1
            self._condition.notify_all()

    def _read_jpegs(self) -> None:
        assert self.process.stdout is not None
        pending = bytearray()
        while True:
            chunk = self.process.stdout.read(64 * 1024)
            if not chunk:
                return
            pending.extend(chunk)
            while True:
                start = pending.find(b"\xff\xd8")
                if start < 0:
                    pending[:] = pending[-1:]
                    break
                end = pending.find(b"\xff\xd9", start + 2)
                if end < 0:
                    if start:
                        del pending[:start]
                    break
                self._publish(bytes(pending[start:end + 2]))
                del pending[:end + 2]

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()
        if self.process.stdin:
            try:
                self.process.stdin.close()
            except OSError:
                pass
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.server.shutdown()
        self.server.server_close()
