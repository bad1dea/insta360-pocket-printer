import asyncio

import pytest
from fake_printer import IDLE, FakePrinter

from openpocketprint import printer as P

JPEG = bytes(i * 7 & 255 for i in range(10000))   # three chunks


class FastPrinter(P.Printer):
    RECONNECT_DELAY = READY_POLL = POLL = 0.001
    PAPER_GRACE = START_GRACE = 0.1
    PRINT_TIMEOUT = 5

    async def _wait_for(self, wanted, timeout):
        return await super()._wait_for(wanted, min(timeout, 0.2))


@pytest.fixture
def run(monkeypatch):
    def run(fake, photos=1):
        async def go():
            async with FastPrinter("fake", log=lambda _: None) as printer:
                await printer.print_photos([JPEG] * photos)
        monkeypatch.setattr(P, "BleakClient", fake.client)
        asyncio.run(asyncio.wait_for(go(), 20))
    return run


def test_one_sheet_per_photo(run):
    fake = FakePrinter()
    run(fake, photos=3)
    assert (fake.uploads, fake.printed) == (3, 3)
    assert not fake.sent_onto_a_sheet


@pytest.mark.parametrize("fault", ["drop_after_last_chunk", "drop_while_printing", "reject_job_complete"])
def test_a_sent_photo_is_never_resent(run, fault):
    fake = FakePrinter(**{fault: True})
    run(fake)
    assert (fake.uploads, fake.printed) == (1, 1)


def test_an_interrupted_upload_is_retried(run):
    fake = FakePrinter(drop_at_chunk=1)
    run(fake)
    assert (fake.uploads, fake.printed) == (2, 1)


def test_unknown_outcome(run):
    fake = FakePrinter(never_start=True)
    with pytest.raises(P.OutcomeUnknown):
        run(fake)
    assert fake.uploads == 1


def test_failed_print_stops_the_batch(run):
    fake = FakePrinter(fail_mid_print=True)
    with pytest.raises(P.PrintError, match="failed"):
        run(fake, photos=2)
    assert fake.uploads == 1


@pytest.mark.parametrize("err, message", [
    ("10030forbid%20print%20cause%20charging", "charging"),
    ("20002Ribbon%20cassette%20ran%20out%2C10030forbid", "empty"),
])
def test_refusals_are_not_retried(run, err, message):
    fake = FakePrinter()
    fake.states = [f"{IDLE};err:{err}"]
    with pytest.raises(P.PrintError, match=message):
        run(fake)
    assert (fake.uploads, fake.connections) == (0, 1)


def test_not_enough_prints_left(run):
    fake = FakePrinter(left=1)
    with pytest.raises(P.PrintError, match="1 prints left"):
        run(fake, photos=2)
    assert fake.uploads == 0


def test_answering_no_prints_nothing(monkeypatch, tmp_path):
    from PIL import Image

    from openpocketprint import cli
    fake = FakePrinter()
    photo = tmp_path / "photo.png"
    Image.new("RGB", (100, 100)).save(photo)
    monkeypatch.setattr(P, "BleakClient", fake.client)
    monkeypatch.setattr("builtins.input", lambda _: "")
    monkeypatch.setattr("sys.argv", ["openpocketprint", "print", "--address", "fake", str(photo)])
    cli.main()
    assert (fake.connections, fake.uploads) == (1, 0)


def test_parse_status():
    assert P.parse_status("work_status:00000idle;err:20002Ribbon%20cassette%20ran%20out%2C10030forbid") == {
        "code": 0, "phase": "idle", "err": "20002Ribbon cassette ran out,10030forbid"}
    assert P.parse_status("") == {"code": None, "phase": "", "err": ""}
