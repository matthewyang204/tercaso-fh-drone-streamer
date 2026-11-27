"""FH control-channel message construction and session setup."""

from __future__ import annotations

import socket
import struct

from fh_crypto import recv_message, seal


HEADER_LEN = 0x51  # g_ucHeadLen in libFHDEV_Net.so
MAX_REPLY = 0x1052  # g_iNetMsgLen in libFHDEV_Net.so


def command_packet(opcode: int, username: str, password: str, *,
                   param7: int, param8: int, param9: int = 0,
                   param10: int = 0, response_tag: int = 0,
                   payload: bytes = b"") -> bytes:
    """Build the fixed 0x51-byte SDK command header and its payload.

    Field offsets and the trailing one-byte length adjustment follow NC() in
    the decompiled FHDEV_Net library.
    """
    if len(payload) > MAX_REPLY - HEADER_LEN - 1:
        raise ValueError("FH command payload is too large")
    packet = bytearray(HEADER_LEN + 1 + len(payload))
    packet[0:5] = bytes((opcode & 0xFF, HEADER_LEN, param9 & 0xFF,
                         param7 & 0xFF, param8 & 0xFF))
    packet[10:42] = _fixed_ascii(username, 32)
    packet[42:78] = _fixed_ascii(password, 36)
    packet[78] = response_tag & 0xFF
    struct.pack_into("<H", packet, 79, len(payload) + 1)
    packet[81] = param10 & 0xFF
    packet[82:] = payload
    return bytes(packet)


def parse_reply(packet: bytes, *, param7: int, param8: int) -> bytes:
    # Some FH acknowledgements stop at the 0x51-byte fixed header and encode
    # an empty data section as length zero. The SDK accepts these replies.
    if len(packet) < HEADER_LEN:
        raise ValueError(f"short FH reply ({len(packet)} bytes)")
    if packet[3] != (param7 & 0xFF) or packet[4] != ((param8 + 1) & 0xFF):
        raise ValueError("FH reply command/channel does not match request")
    status = packet[5]
    if status:
        raise RuntimeError(f"FH device returned command status 0x{status:02x}")
    length = struct.unpack_from("<H", packet, 79)[0]
    if len(packet) == HEADER_LEN and length <= 1:
        return b""
    if length < 1 or HEADER_LEN + length > len(packet):
        raise ValueError("invalid FH reply payload length")
    # The first payload byte is the param10/tag slot at byte 81.
    return packet[82:HEADER_LEN + length]


def _fixed_ascii(value: str, size: int) -> bytes:
    encoded = value.encode("ascii")
    if len(encoded) >= size:
        raise ValueError(f"FH credential exceeds {size - 1} ASCII bytes")
    return encoded.ljust(size, b"\0")


class FhControl:
    """Login and request the FH real-time video stream without native code."""

    def __init__(self, ip: str, port: int, username: str, password: str,
                 aes_key: str, timeout: float = 5.0, device_type: int = 9):
        self.ip, self.port = ip, port
        self.username, self.password = username, password
        self.key = aes_key.encode("ascii")
        self.timeout = timeout
        self.device_type = device_type
        self.reported_device_type: int | None = None
        self.sock: socket.socket | None = None

    def login(self) -> None:
        self.sock = socket.create_connection((self.ip, self.port), self.timeout)
        self.sock.settimeout(self.timeout)
        request = command_packet(0xFF, self.username, self.password,
                                 param7=1, param8=1)
        self.sock.sendall(seal(request, self.key))
        reply = parse_reply(recv_message(self.sock, self.key), param7=1, param8=1)
        # The device's reported type selects its native handler in the app.
        # Keep it for diagnostics; the CLI type option controls the handler
        # used for preview commands (8=Dev62, 9=Dev83).
        self.reported_device_type = reply[0] if reply else None

    def request_preview(self, stream_socket: socket.socket, *, encoder_id: int,
                        transport_mode: int = 0,
                        blocked: int = 1) -> None:
        if self.sock is None:
            raise RuntimeError("login before requesting preview")
        # Dev62's real-play handler sends an 11-byte open-stream body. Bytes
        # 5..8 carry the receiving socket handle (the app uses its OS fd).
        payload = bytearray(11)
        payload[0] = encoder_id & 0xFF
        payload[1] = 1
        struct.pack_into("<H", payload, 2, transport_mode & 0xFFFF)
        struct.pack_into("<I", payload, 6, stream_socket.fileno() & 0xFFFFFFFF)
        payload[10] = blocked & 0xFF
        request = command_packet(self.device_type, self.username, self.password,
                                 param7=4, param8=1, payload=bytes(payload))
        # The SDK sends this command on the just-opened stream socket itself;
        # after its encrypted acknowledgement, the same socket switches to
        # the raw FH frame stream.
        stream_socket.settimeout(self.timeout)
        stream_socket.sendall(seal(request, self.key))
        parse_reply(recv_message(stream_socket, self.key), param7=4, param8=1)

    def stop_preview(self, stream_socket: socket.socket) -> None:
        if self.sock is None:
            return
        request = command_packet(self.device_type, self.username, self.password,
                                 param7=4, param8=3,
                                 payload=struct.pack("<I", stream_socket.fileno() & 0xFFFFFFFF))
        self.sock.sendall(seal(request, self.key))
        parse_reply(recv_message(self.sock, self.key), param7=4, param8=3)

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            finally:
                self.sock = None
