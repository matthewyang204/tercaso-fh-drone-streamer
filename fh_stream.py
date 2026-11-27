"""Parser for FH Dev62's 44-byte framed TCP video stream."""

from __future__ import annotations

import struct


HEADER_SIZE = 0x2C
MAX_FRAME_SIZE = 8 * 1024 * 1024
FRAME_MARKERS = {0xA0, 0xA1, 0xA2, 0xA4, 0xA5}


class FhFrameParser:
    """Turn arbitrarily chunked TCP data into encoded frame payloads.

    Dev62_GetOneFrame in libFHDEV_Net.so searches for 00 00 01 followed by
    one of the known frame markers, reads the payload length at byte 16, and
    removes a 44-byte FH frame header before invoking the app callback.
    """

    def __init__(self):
        self.buffer = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        self.buffer.extend(data)
        frames: list[bytes] = []
        while True:
            start = self._find_header()
            if start < 0:
                # Preserve a possible partial 00 00 01 marker at chunk end.
                keep = min(len(self.buffer), 3)
                if len(self.buffer) > keep:
                    del self.buffer[:-keep]
                break
            if start:
                del self.buffer[:start]
            if len(self.buffer) < HEADER_SIZE:
                break
            frame_len = struct.unpack_from("<I", self.buffer, 16)[0]
            if frame_len <= 0 or frame_len > MAX_FRAME_SIZE:
                # Resynchronize one byte after a bogus candidate header.
                del self.buffer[0]
                continue
            total = HEADER_SIZE + frame_len
            if len(self.buffer) < total:
                break
            frames.append(bytes(self.buffer[HEADER_SIZE:total]))
            del self.buffer[:total]
        if len(self.buffer) > MAX_FRAME_SIZE + HEADER_SIZE:
            raise ValueError("FH stream parser buffer exceeded frame limit")
        return frames

    def _find_header(self) -> int:
        limit = len(self.buffer) - 3
        for pos in range(max(0, limit)):
            if (self.buffer[pos:pos + 3] == b"\x00\x00\x01"
                    and self.buffer[pos + 3] in FRAME_MARKERS):
                return pos
        return -1
