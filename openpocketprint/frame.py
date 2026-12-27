"""Encode and decode the printer's frames. PROTOCOL.md has the layout."""
from __future__ import annotations

from dataclasses import dataclass

PREAMBLE = bytes.fromhex("1b1c26205632")
HEADER_LEN = 12
OVERHEAD = len(PREAMBLE) + HEADER_LEN

REQUEST = 0x14
RESPONSE = 0x11

COMMAND = 0x00
DATA = 0x02
HANDSHAKE = 0x03
HEARTBEAT = 0x04


class FrameError(ValueError):
    pass


def _crc_table():
    for n in range(256):
        for _ in range(8):
            n = (n >> 1) ^ 0xEDB88320 if n & 1 else n >> 1
        yield n


_CRC = list(_crc_table())


def crc32(data: bytes) -> int:
    """CRC-32 as usual except that it starts from 0, so zlib.crc32(data) won't match."""
    crc = 0
    for byte in data:
        crc = (crc >> 8) ^ _CRC[(crc ^ byte) & 0xFF]
    return crc ^ 0xFFFFFFFF


@dataclass
class Frame:
    """A command has text ("getval power_info") and maybe extra bytes, where replies
    carry their value. The other classes only have a raw body."""

    text: str = ""
    extra: bytes | None = None   # None: no extra block. b"": an empty one, which the printer does send
    raw: bytes | None = None
    cls: int = COMMAND
    flags: int = REQUEST
    seq: int = 0
    tail: bytes = b"\0\0"        # two bytes before the length of the extra block

    @property
    def value(self) -> str:
        return (self.extra or b"").split(b"\0", 1)[0].decode("ascii", "replace")

    def body(self) -> bytes:
        if self.raw is not None:
            return self.raw
        body = self.text.encode("ascii") + b"\r\n"
        if self.extra is not None:
            body += self.tail + len(self.extra).to_bytes(2, "little") + self.extra
        return body

    def encode(self) -> bytes:
        body = self.body()
        head = PREAMBLE + bytes([self.cls, self.flags, self.seq & 0xFF])
        head += len(body).to_bytes(2, "little") + b"\x02\x00" + crc32(body).to_bytes(4, "little")
        return head + bytes([sum(head) & 0xFF]) + body


def decode(data: bytes) -> Frame:
    if len(data) < OVERHEAD or not data.startswith(PREAMBLE):
        raise FrameError("not a frame")
    head, body = data[:OVERHEAD], data[OVERHEAD:]
    if sum(head[:-1]) & 0xFF != head[-1]:
        raise FrameError("bad header checksum")
    if len(body) != int.from_bytes(head[9:11], "little"):
        raise FrameError("wrong length")
    if crc32(body) != int.from_bytes(head[13:17], "little"):
        raise FrameError("bad body CRC")

    frame = Frame(cls=head[6], flags=head[7], seq=head[8])
    text, newline, rest = body.partition(b"\r\n")
    if frame.cls != COMMAND or not newline:
        frame.raw = body
        return frame
    frame.text = text.decode("ascii", "replace")
    if len(rest) >= 4:
        frame.tail = rest[:2]
        frame.extra = rest[4:4 + int.from_bytes(rest[2:4], "little")]
    return frame


class FrameReader:
    """Cuts frames out of the notification stream. One notification can hold several
    frames or part of one."""

    def __init__(self) -> None:
        self._buf = b""

    def feed(self, data: bytes) -> list[Frame]:
        self._buf += data
        frames = []
        while True:
            start = self._buf.find(PREAMBLE)
            if start < 0:
                self._buf = self._buf[-(len(PREAMBLE) - 1):]
                return frames
            self._buf = self._buf[start:]
            if len(self._buf) < OVERHEAD:
                return frames
            if sum(self._buf[:OVERHEAD - 1]) & 0xFF != self._buf[OVERHEAD - 1]:
                self._buf = self._buf[1:]   # not a header, look for the next one
                continue
            end = OVERHEAD + int.from_bytes(self._buf[9:11], "little")
            if len(self._buf) < end:
                return frames
            try:
                frames.append(decode(self._buf[:end]))
                self._buf = self._buf[end:]
            except FrameError:
                self._buf = self._buf[1:]
