"""The frames that make up a print job, in the order they are sent."""
from __future__ import annotations

import hashlib
from collections.abc import Iterator

from . import frame as F

SUBSCRIBE = (b"print_phase:ON;ota_progress:ON;non_block:ON;device_status:ON;"
             b"rfid_info:ON;heartbeat_timeout:2500")


def handshake(seq: int) -> F.Frame:
    return F.Frame(raw=SUBSCRIBE, cls=F.HANDSHAKE, flags=0x04, seq=seq)


def heartbeat(seq: int) -> F.Frame:
    return F.Frame(raw=b"id:1", cls=F.HEARTBEAT, seq=seq)


def getval(key: str, seq: int) -> F.Frame:
    return F.Frame(f"getval {key}", seq=seq)


def file_info(jpeg: bytes, task_id: int, seq: int) -> F.Frame:
    extra = (f"md5:{hashlib.md5(jpeg).hexdigest()};length:{len(jpeg)};crc:{F.crc32(jpeg)};"
             f"type:print;name:task_file;task_id:{task_id}")
    return F.Frame("setval file_info", extra=extra.encode(), seq=seq)


def chunks(jpeg: bytes, pack_length: int = 4096) -> Iterator[bytes]:
    """Bodies of the image frames: offset, length, data. pack_length counts 12 bytes of
    overhead, so each carries 4084 bytes of the photo."""
    step = pack_length - 12
    for offset in range(0, len(jpeg), step):
        data = jpeg[offset:offset + step]
        yield offset.to_bytes(4, "little") + len(data).to_bytes(4, "little") + data


def job_complete(task_id: int, seq: int) -> F.Frame:
    return F.Frame("do job_complete", extra=f"job_id:{task_id}".encode(), seq=seq)
