"""A stand-in for bleak's client with a printer behind it. It speaks real frames and starts
printing by itself after the last chunk, like the real one. Pass faults to break things."""
from openpocketprint import frame as F
from openpocketprint import printer as P
from openpocketprint.printer import fields

IDLE = "work_status:00000idle"


class FakePrinter:
    def __init__(self, left=9, **faults):
        self.left = left
        self.faults = faults
        self.uploads = self.printed = self.connections = 0
        self.length = self.received = self.chunk = 0
        self.states = [IDLE]        # one per status read, the last one stays
        self.sheet_in_slot = False
        self.sent_onto_a_sheet = False

    def fault(self, name, value=True):
        if name in self.faults and self.faults[name] == value:
            del self.faults[name]
            return True
        return False

    def start(self):
        if self.fault("never_start"):
            return
        self.printed += 1
        self.sheet_in_slot = True
        if self.fault("fail_mid_print"):
            self.states = ["work_status:00001printing;err:19999print%20error"]
            return
        # it goes idle for a moment before it asks for the paper to be taken
        self.states = (["work_status:00001printing;err:00001printing"] * 2 + [IDLE] * 2
                       + [IDLE + ";err:11006fetch%20paper"] * 3 + [IDLE])

    def client(self, _device):
        return FakeClient(self)


class FakeClient:
    mtu_size = 185

    def __init__(self, printer):
        self.printer = printer
        self.reader = F.FrameReader()
        self.is_connected = False

    async def connect(self):
        self.printer.connections += 1
        self.is_connected = True

    async def disconnect(self):
        self.is_connected = False

    async def start_notify(self, uuid, callback):
        assert uuid == P.NOTIFY
        self.notify = callback

    async def write_gatt_char(self, uuid, data, response):
        assert uuid == P.WRITE and len(data) <= 182 and not response
        if not self.is_connected:
            raise OSError("not connected")
        for frame in self.reader.feed(data):
            self.handle(frame)

    def reply(self, to, extra=None, raw=None):
        if not self.is_connected:
            return
        data = F.Frame(to.text, extra=extra, raw=raw, cls=to.cls, flags=F.RESPONSE, seq=to.seq).encode()
        for i in range(0, len(data), 30):   # split, as notifications can be
            self.notify(None, bytearray(data[i:i + 30]))

    def handle(self, frame):
        p = self.printer
        if frame.cls == F.HANDSHAKE:
            self.reply(frame, raw=b"status:47000handshake%20ok;id:1")
        elif frame.cls == F.HEARTBEAT:
            self.reply(frame, raw=bytes(4))
        elif frame.cls == F.DATA:
            self.chunk(frame)
        elif frame.text == "getval device_status":
            if p.printed and p.fault("drop_while_printing"):
                self.is_connected = False
                raise OSError("link lost")
            state = p.states.pop(0) if len(p.states) > 1 else p.states[0]
            if state == IDLE and len(p.states) == 1:
                p.sheet_in_slot = False
            self.reply(frame, state.encode())
        elif frame.text == "setval file_info":
            p.uploads += 1
            p.sent_onto_a_sheet |= p.sheet_in_slot
            p.length, p.received, p.chunk = int(fields(frame.value)["length"]), 0, 0
            self.reply(frame, b"")
        elif frame.text == "do job_complete":
            if p.fault("reject_job_complete"):
                raise OSError("write failed")
            self.reply(frame, b"")
        else:
            self.reply(frame, {
                "getval pack_length": (4096).to_bytes(4, "little"),
                "getval rfid_info": b"uid:X;pid:X;mod:X;max_len:10;len:%d" % p.left,
                "getval power_info": b"charging:OFF;battery_level:80",
                "getval printer_counter": b"print_pages_total:4;print_pages:4",
                "getval printer_version": b"V1.02.14",
            }.get(frame.text, b"Key unsupport."))

    def chunk(self, frame):
        p = self.printer
        if p.fault("drop_at_chunk", p.chunk):
            self.is_connected = False
            return
        p.chunk += 1
        p.received += len(frame.raw) - 8
        if p.received >= p.length:
            p.start()
            if p.fault("drop_after_last_chunk"):
                self.is_connected = False
        self.reply(frame, raw=frame.raw[:4] + b"\0")
