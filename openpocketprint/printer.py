"""Talk to the printer over BLE: read its status and print photos.

The printer starts by itself about 0.3 s after it has the last chunk of a photo. Sending
that photo again after this point can print it twice, so a photo is only retried while its
last chunk hasn't gone out.
"""
from __future__ import annotations

import asyncio
import random
import re
from collections.abc import Callable
from urllib.parse import unquote

from bleak import BleakClient, BleakScanner

from . import frame as F
from . import job

NAME = "Pocket Printer"
WRITE = "0000ff02-0000-1000-8000-00805f9b34fb"
NOTIFY = "0000ff01-0000-1000-8000-00805f9b34fb"


class PrintError(RuntimeError):
    """The print stopped and trying again won't help."""


class TransferError(PrintError):
    """The photo didn't fully reach the printer, so it can be sent again."""


class OutcomeUnknown(PrintError):
    """The photo was fully sent but we lost track of it. Look at the printer before resending."""


def fields(text: str) -> dict[str, str]:
    """Split "charging:OFF;battery_level:99". Some values are percent-encoded."""
    pairs = (part.partition(":") for part in text.split(";") if ":" in part)
    return {key.strip(): unquote(value) for key, _, value in pairs}


def parse_status(text: str) -> dict:
    """"work_status:00001printing;err:..." becomes {"code": 1, "phase": "printing", "err": "..."}.
    err can hold several codes separated by commas."""
    values = fields(text)
    match = re.match(r"(\d+)(.*)", values.get("work_status", ""))
    return {"code": int(match[1]) if match else None,
            "phase": match[2].strip() if match else "",
            "err": values.get("err", "")}


async def find(timeout: float = 20):
    """The first printer found. Matches on the name because FF00 isn't advertised."""
    return await BleakScanner.find_device_by_filter(
        lambda device, adv: (adv.local_name or device.name or "").startswith(NAME), timeout)


class Printer:
    ATTEMPTS = 3
    RECONNECT_DELAY = 2.0
    READY_POLL = 0.5
    POLL = 1.0
    ACK_TIMEOUT = 15.0
    READY_TIMEOUT = 300.0
    PAPER_TIMEOUT = 900.0    # time to pull the previous sheet
    PAPER_GRACE = 5.0        # "fetch paper" comes about 1.3 s after the printer goes idle
    START_GRACE = 15.0
    PRINT_TIMEOUT = 360.0

    def __init__(self, device, log: Callable[[str], None] = print) -> None:
        self.device = device
        self.log = log
        self.client = None
        self._seq = 0
        self._write_size = 20
        self._write_lock = asyncio.Lock()
        self._inbox: asyncio.Queue[F.Frame] = asyncio.Queue()
        self._heartbeat_task = None
        self._committed = False   # the last chunk of the current photo has gone out

    async def __aenter__(self):
        try:
            await self.connect()
        except BaseException:
            await self.close()
            raise
        return self

    async def __aexit__(self, *_):
        await self.close()

    # connection

    async def connect(self) -> None:
        self._inbox = inbox = asyncio.Queue()
        reader = F.FrameReader()

        def received(_sender, data):
            for frame in reader.feed(bytes(data)):
                inbox.put_nowait(frame)

        self.client = BleakClient(self.device)
        await self.client.connect()
        backend = getattr(self.client, "_backend", None)
        if hasattr(backend, "_acquire_mtu"):   # BlueZ reports 23 until asked
            try:
                await backend._acquire_mtu()
            except Exception as e:
                self.log(f"couldn't read the MTU, sending will be slow: {e!r}")
        self._write_size = max(20, self.client.mtu_size - 3)
        await self.client.start_notify(NOTIFY, received)
        await self._send(job.handshake(self._next_seq()))
        await self._wait_for(lambda f: b"handshake" in (f.raw or b""), 6)
        self._heartbeat_task = asyncio.create_task(self._heartbeat())

    async def close(self) -> None:
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            self._heartbeat_task = None
        if self.client:
            try:
                await self.client.disconnect()
            except Exception:
                pass

    def _next_seq(self) -> int:
        self._seq = (self._seq + 1) & 0xFF
        return self._seq

    async def _send(self, frame: F.Frame) -> None:
        data = frame.encode()
        # A heartbeat landing in the middle of a chunk makes the printer lose its place and
        # the transfer stalls, so a frame has to go out whole.
        async with self._write_lock:
            for i in range(0, len(data), self._write_size):
                await self.client.write_gatt_char(WRITE, data[i:i + self._write_size], response=False)
                await asyncio.sleep(0.002)

    async def _wait_for(self, wanted: Callable[[F.Frame], bool], timeout: float) -> F.Frame:
        async with asyncio.timeout(timeout):
            while True:
                frame = await self._inbox.get()
                if wanted(frame):
                    return frame

    async def _request(self, frame: F.Frame, timeout: float = 6) -> F.Frame:
        await self._send(frame)
        return await self._wait_for(
            lambda f: f.flags == F.RESPONSE and f.text == frame.text, timeout)

    async def _heartbeat(self) -> None:
        """The handshake sets a 2.5 s timeout, so one a second leaves some room."""
        while True:
            await asyncio.sleep(1)
            try:
                await self._send(job.heartbeat(self._next_seq()))
            except Exception:
                return

    # reading

    async def get(self, key: str, timeout: float = 5) -> F.Frame:
        return await self._request(job.getval(key, self._next_seq()), timeout)

    async def status(self, timeout: float = 5) -> dict:
        return parse_status((await self.get("device_status", timeout)).value)

    async def info(self) -> dict:
        power = fields((await self.get("power_info")).value)
        cartridge = fields((await self.get("rfid_info")).value)
        counter = fields((await self.get("printer_counter")).value)
        return {
            "firmware": (await self.get("printer_version")).value,
            "battery": int(power.get("battery_level", 0)),
            "charging": power.get("charging") == "ON",
            "left": int(cartridge["len"]) if "len" in cartridge else None,
            "capacity": int(cartridge["max_len"]) if "max_len" in cartridge else None,
            "printed": int(counter.get("print_pages_total", 0)),
            "status": await self.status(),
        }

    # printing

    async def print_photos(self, jpegs: list[bytes]) -> None:
        """Print each JPEG on its own sheet. They must be 640x860, see imaging.prepare."""
        left = (await self.info())["left"]
        if left is not None and left < len(jpegs):
            raise PrintError(f"the cartridge has {left} prints left and you asked for {len(jpegs)}")
        for n, jpeg in enumerate(jpegs, 1):
            self.log(f"photo {n} of {len(jpegs)}")
            await self._deliver(jpeg)
            await self._watch_sheet()

    async def _deliver(self, jpeg: bytes) -> None:
        self._committed = False
        for attempt in range(1, self.ATTEMPTS + 1):
            try:
                if attempt > 1:
                    await self.connect()
                await self._wait_until_ready()
                await self._send_photo(jpeg)
                return
            except Exception as e:
                if self._committed:
                    self.log(f"sent, then: {e!r}. Checking the printer, not resending")
                    return
                can_retry = isinstance(e, TransferError) or not isinstance(e, PrintError)
                if not can_retry or attempt == self.ATTEMPTS:
                    raise
                self.log(f"attempt {attempt} failed: {e!r}. Reconnecting")
                await self.close()
                await asyncio.sleep(self.RECONNECT_DELAY)

    async def _wait_until_ready(self) -> None:
        loop = asyncio.get_running_loop()
        start = loop.time()
        asked = False
        while True:
            status = await self.status()
            err, waited = status["err"], loop.time() - start
            if "ran out" in err:
                raise PrintError(f"the cartridge is empty ({err})")
            if "forbid" in err:
                raise PrintError(f"the printer won't print while charging, unplug it ({err})")
            if "fetch paper" in err:
                if not asked:
                    self.log("  take the finished sheet out")
                    asked = True
                if waited > self.PAPER_TIMEOUT:
                    raise PrintError("the finished sheet is still in the printer")
            elif status["code"] == 0:
                return
            elif waited > self.READY_TIMEOUT:
                raise PrintError(f"the printer is still busy ({status})")
            await asyncio.sleep(self.READY_POLL)

    async def _send_photo(self, jpeg: bytes) -> None:
        task_id = random.randint(1, 0x7FFFFFFF)
        pack_length = int.from_bytes(((await self.get("pack_length")).extra or b"")[:4], "little")
        await self._request(job.file_info(jpeg, task_id, self._next_seq()))

        bodies = list(job.chunks(jpeg, pack_length or 4096))
        for n, body in enumerate(bodies, 1):
            seq = self._next_seq()
            if n == len(bodies):
                self._committed = True   # before the write: a write that fails may still arrive
            await self._send(F.Frame(raw=body, cls=F.DATA, seq=seq))
            try:
                await self._wait_for(
                    lambda f: f.cls == F.DATA and f.flags == F.RESPONSE and f.seq == seq,
                    self.ACK_TIMEOUT)
            except TimeoutError:
                raise TransferError(f"no reply to chunk {n} of {len(bodies)}") from None
        self.log(f"  sent {len(jpeg)} bytes")
        await self._request(job.job_complete(task_id, self._next_seq()))

    async def _watch_sheet(self) -> None:
        """Follow a sent photo until its sheet is out. Reconnects if it has to, never resends."""
        loop = asyncio.get_running_loop()
        start = loop.time()
        last = idle_since = None
        started = lost = False
        while loop.time() - start < self.PRINT_TIMEOUT:
            try:
                if lost:
                    await self.close()
                    await asyncio.sleep(self.RECONNECT_DELAY)
                    await self.connect()
                    lost = False
                status = await self.status(timeout=3)
            except TimeoutError:         # it often doesn't answer while printing
                lost = lost or not self.client.is_connected
                await asyncio.sleep(self.POLL)
                continue
            except Exception as e:
                self.log(f"  lost the printer ({e!r}), reconnecting to check on it")
                lost = True
                continue

            err, now = status["err"], loop.time()
            if status != last:
                self.log(f"  {status['phase'] or status['code']}" + (f" ({err})" if err else ""))
                last = status
            if "fetch paper" in err:
                return
            if "fail" in err or "error" in err:
                raise PrintError(f"the print failed ({err})")
            if status["code"] == 1:
                started, idle_since = True, None
            elif status["code"] == 0:
                idle_since = idle_since or now
                if "forbid" in err or ("ran out" in err and not started):
                    raise PrintError(f"the print stopped ({err})")
                if started and now - idle_since > self.PAPER_GRACE:
                    return               # the sheet was pulled before we saw "fetch paper"
                if not started and now - idle_since > self.START_GRACE:
                    break
            await asyncio.sleep(self.POLL)
        raise OutcomeUnknown("the photo was sent but the printer never said what happened to it")
