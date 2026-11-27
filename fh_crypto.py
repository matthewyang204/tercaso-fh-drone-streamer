"""FH SDK's small AES socket envelope, ported from Ghidra decompilation."""

from __future__ import annotations

import struct


MAGIC = b"IT"  # native little-endian 0x5449
BLOCK_SIZE = 16


def _aes(key: bytes):
    # The native SDK calls aes_enc_key(key, 16, ...). The app passes a
    # NUL-terminated 15-character key, so normalize to the first 16 bytes.
    key = key[:BLOCK_SIZE].ljust(BLOCK_SIZE, b"\0")
    try:
        from Crypto.Cipher import AES
    except ImportError as exc:
        raise RuntimeError("AES support is required: python3 -m pip install pycryptodome") from exc
    return AES.new(key, AES.MODE_ECB)


def seal(payload: bytes, key: bytes) -> bytes:
    """Wrap one SDK TCP message using its IT + length + AES-ECB envelope."""
    padded_len = (len(payload) + BLOCK_SIZE - 1) // BLOCK_SIZE * BLOCK_SIZE
    padded = payload.ljust(padded_len, b"\0")
    ciphertext = _aes(key).encrypt(padded) if padded else b""
    return MAGIC + struct.pack("<II", len(ciphertext) + 4, len(payload)) + ciphertext


def unseal(packet: bytes, key: bytes) -> bytes:
    """Decode one complete SDK TCP message envelope."""
    if len(packet) < 10 or packet[:2] != MAGIC:
        raise ValueError("invalid FH AES envelope magic/header")
    body_len, clear_len = struct.unpack_from("<II", packet, 2)
    ciphertext = packet[10:]
    if body_len != len(ciphertext) + 4:
        raise ValueError("FH AES envelope length mismatch")
    if len(ciphertext) % BLOCK_SIZE:
        raise ValueError("FH AES payload is not block aligned")
    if clear_len > len(ciphertext):
        raise ValueError("FH AES clear length exceeds encrypted payload")
    clear = _aes(key).decrypt(ciphertext) if ciphertext else b""
    return clear[:clear_len]


def recv_message(sock, key: bytes) -> bytes:
    """Read a single envelope from a stream socket (TCP may split any field)."""
    prefix = _recv_exact(sock, 6)
    if prefix[:2] != MAGIC:
        raise ValueError(f"unexpected FH envelope prefix: {prefix[:2]!r}")
    body_len = struct.unpack_from("<I", prefix, 2)[0]
    if body_len < 4 or body_len > 8 * 1024 * 1024:
        raise ValueError(f"implausible FH envelope length {body_len}")
    return unseal(prefix + _recv_exact(sock, body_len), key)


def _recv_exact(sock, count: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < count:
        block = sock.recv(count - len(chunks))
        if not block:
            raise ConnectionError("FH socket closed during packet")
        chunks.extend(block)
    return bytes(chunks)
