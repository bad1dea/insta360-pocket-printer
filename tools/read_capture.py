"""List the printer's frames in an Apple PacketLogger capture of the Insta360 app.

    python tools/read_capture.py capture.pklg

To record one, install Apple's Bluetooth logging profile on the iPhone, connect it over
USB and run: idevicebtlogger -f packetlogger capture.pklg

Captures contain your printer's serial, its address and the photos you print. Serials and
cartridge ids are hidden in the output here, but don't share the file itself.
"""
import re
import sys
from pathlib import Path

from openpocketprint.frame import DATA, FrameReader

ATT = 0x0004
WRITES, NOTIFICATIONS = (0x12, 0x52), (0x1B,)
REQUESTS, REPLIES = 0x03, 0x05   # handles of FF02 and FF01


def acl_packets(data):
    """(sent by the phone, packet) for each ACL record."""
    pos = 0
    while pos + 13 <= len(data):
        length = int.from_bytes(data[pos:pos + 4], "big")
        kind, packet = data[pos + 12], data[pos + 13:pos + 4 + length]
        if kind in (0x02, 0x03) and len(packet) >= 4:
            yield kind == 0x02, packet
        pos += 4 + length


def att_values(data):
    """(sent, opcode, handle, value) with fragments put back together."""
    partial = {}
    for sent, packet in acl_packets(data):
        header = int.from_bytes(packet[:2], "little")
        key, first = (sent, header & 0xFFF), (header >> 12) & 3 != 1
        if first:
            partial[key] = b""
        elif key not in partial:
            continue
        partial[key] += packet[4:]
        buf = partial[key]
        if len(buf) < 4 or len(buf) < 4 + int.from_bytes(buf[:2], "little"):
            continue
        del partial[key]
        if int.from_bytes(buf[2:4], "little") == ATT and len(buf) >= 7:
            yield sent, buf[4], int.from_bytes(buf[5:7], "little"), buf[7:]


def frames(data):
    readers = {True: FrameReader(), False: FrameReader()}
    for sent, opcode, handle, value in att_values(data):
        if (opcode in WRITES and handle == REQUESTS) if sent else (
                opcode in NOTIFICATIONS and handle == REPLIES):
            for frame in readers[sent].feed(value):
                yield sent, frame


def describe(frame):
    if frame.cls == DATA:
        return f"image data, {len(frame.raw)} bytes"
    if frame.raw is not None:
        return repr(frame.raw.decode("latin1"))
    if frame.text == "getkey":
        return "getkey (hidden)" if frame.extra else "getkey"
    text = re.sub(r"\b(uid|mod|md5):[^;]*", r"\1:(hidden)", (frame.extra or b"").decode("latin1"))
    return f"{frame.text} {text!r}" if text else frame.text


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    for sent, frame in frames(Path(sys.argv[1]).read_bytes()):
        print("app    " if sent else "printer", f"{frame.seq:3}", describe(frame))
