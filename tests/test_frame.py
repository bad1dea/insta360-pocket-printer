import pytest

from openpocketprint import frame as F
from openpocketprint import job

# Sent and received by the official app, firmware V1.02.14
HANDSHAKE = bytes.fromhex(
    "1b1c26205632030401600002002372d610ea7072696e745f70686173653a4f4e3b6f74615f70726f67726573733a4f4e"
    "3b6e6f6e5f626c6f636b3a4f4e3b6465766963655f7374617475733a4f4e3b726669645f696e666f3a4f4e3b68656172"
    "74626561745f74696d656f75743a32353030")
HEARTBEAT = bytes.fromhex("1b1c2620563204140e04000200c9fa7882ee69643a31")
GET_POWER = bytes.fromhex("1b1c2620563200140613000200182d0f77ff67657476616c20706f7765725f696e666f0d0a")
POWER = bytes.fromhex(
    "1b1c26205632001106350002008e080e554c67657476616c20706f7765725f696e666f0d0a00001e006368617267696e"
    "673a4f46463b626174746572795f6c6576656c3a393900")
PACK_LENGTH = bytes.fromhex(
    "1b1c2620563200111a1c000200d9b2ba952867657476616c207061636b5f6c656e6774680d0a0100040000100000")
JOB_COMPLETE = bytes.fromhex(
    "1b1c26205632001452250002007f945be6e6646f206a6f625f636f6d706c6574650d0a000010006a6f625f69643a3935"
    "32343235353438")
FILE_INFO_REPLY = bytes.fromhex(
    "1b1c2620563200111b16000200c53d7bf7bd73657476616c2066696c655f696e666f0d0a00000000")
CAPTURED = [HANDSHAKE, HEARTBEAT, GET_POWER, POWER, PACK_LENGTH, JOB_COMPLETE, FILE_INFO_REPLY]


def test_builders_match_the_app():
    assert job.handshake(1).encode() == HANDSHAKE
    assert job.heartbeat(14).encode() == HEARTBEAT
    assert job.getval("power_info", 6).encode() == GET_POWER
    assert job.job_complete(952425548, 0x52).encode() == JOB_COMPLETE


@pytest.mark.parametrize("data", CAPTURED)
def test_captured_frames_encode_back(data):
    assert F.decode(data).encode() == data


def test_values_are_in_the_extra_block():
    assert F.decode(POWER).text == "getval power_info"
    assert F.decode(POWER).value == "charging:OFF;battery_level:99"
    assert int.from_bytes(F.decode(PACK_LENGTH).extra, "little") == 4096


@pytest.mark.parametrize("position", [0, 8, 17, 20, -1])
def test_damage_is_noticed(position):
    data = bytearray(POWER)
    data[position] ^= 0xFF
    with pytest.raises(F.FrameError):
        F.decode(bytes(data))


@pytest.mark.parametrize("size", [1, 7, 20, 182, 10000])
def test_reader_with_any_split(size):
    stream = b"junk" + b"".join(CAPTURED)
    reader, out = F.FrameReader(), []
    for i in range(0, len(stream), size):
        out += reader.feed(stream[i:i + size])
    assert [frame.encode() for frame in out] == CAPTURED


def test_reader_skips_a_damaged_frame():
    damaged = POWER[:-1] + b"x"
    assert [f.encode() for f in F.FrameReader().feed(damaged + HEARTBEAT)] == [HEARTBEAT]


def test_image_data_with_a_line_break_stays_raw():
    frame = F.Frame(raw=b"\0\0\0\0\x0a\0\0\0abc\r\nabc12", cls=F.DATA)
    assert F.decode(frame.encode()).raw == frame.raw


def test_chunks():
    jpeg = bytes(range(256)) * 40
    bodies = list(job.chunks(jpeg))
    assert [int.from_bytes(b[:4], "little") for b in bodies] == [0, 4084, 8168]
    assert [int.from_bytes(b[4:8], "little") for b in bodies] == [4084, 4084, 2072]
    assert b"".join(b[8:] for b in bodies) == jpeg
