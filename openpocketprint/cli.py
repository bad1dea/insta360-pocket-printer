from __future__ import annotations

import argparse
import asyncio
import sys
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile

from bleak.exc import BleakError

from . import imaging
from .printer import OutcomeUnknown, Printer, PrintError, find


def show(info: dict) -> None:
    status = info["status"]
    print(f"firmware   {info['firmware']}")
    print(f"battery    {info['battery']}%{', charging' if info['charging'] else ''}")
    print(f"cartridge  {info['left']} of {info['capacity']} prints left")
    print(f"printed    {info['printed']} so far")
    print(f"status     {status['phase'] or status['code']} {status['err']}".rstrip())


async def device(args):
    if args.address:
        return args.address
    print("looking for a printer...")
    found = await find()
    if not found:
        raise PrintError("no printer found. Is it on, and disconnected from the phone?")
    return found


async def status(args) -> None:
    async with Printer(await device(args)) as printer:
        show(await printer.info())


async def ask(question: str) -> str:
    """input() in a thread, so the heartbeat keeps the link up while you think."""
    loop = asyncio.get_running_loop()
    answer = loop.create_future()

    def read():
        try:
            text = input(question)
        except EOFError:
            text = ""
        loop.call_soon_threadsafe(answer.set_result, text)

    threading.Thread(target=read, daemon=True).start()
    return await answer


def prepare(args, path: str, preview: bool = False) -> bytes:
    return imaging.prepare(path, layout=args.layout, profile=args.profile, fit=args.fit,
                           rotate=args.rotate, zoom=args.zoom, pan=args.pan, preview=preview)


async def preview(args) -> None:
    output = Path(args.out)
    if output.exists() and output.samefile(args.photo):
        raise PrintError("choose a preview output different from the input photo")
    jpeg = prepare(args, args.photo, preview=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as temporary:
        staged = Path(temporary.name)
        try:
            temporary.write(jpeg)
            temporary.close()
            staged.replace(output)
        finally:
            staged.unlink(missing_ok=True)
    print(f"wrote {args.out}")


async def print_photos(args) -> None:
    jpegs = [prepare(args, path) for path in args.photos]
    async with Printer(await device(args)) as printer:
        show(await printer.info())
        question = f"print {len(jpegs)} {'sheet' if len(jpegs) == 1 else 'sheets'}? [y/N] "
        if (await ask(question)).strip().lower() not in ("y", "yes"):
            print("nothing printed")
            return
        await printer.print_photos(jpegs)
    print("done")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="openpocketprint", description="Print to the Insta360 Pocket Printer.")
    commands = p.add_subparsers(required=True, metavar="command")

    address = argparse.ArgumentParser(add_help=False)
    address.add_argument("--address", help="skip the search and connect to this Bluetooth address")

    look = argparse.ArgumentParser(add_help=False)
    look.add_argument("--layout", choices=imaging.LAYOUTS, default="frameless")
    look.add_argument("--profile", choices=imaging.PROFILES, default="original")
    look.add_argument("--fit", action="store_true", help="show the whole photo on white instead of cropping")
    look.add_argument("--rotate", type=float, default=0, metavar="DEGREES", help="clockwise")
    look.add_argument("--zoom", type=float, default=1, help="1 or more")
    look.add_argument("--pan", type=float, nargs=2, default=(0, 0), metavar=("X", "Y"), help="-1 to 1")

    c = commands.add_parser("status", parents=[address], help="battery, prints left, firmware")
    c.set_defaults(run=status)
    c = commands.add_parser("preview", parents=[look], help="save the finished sheet as a JPEG")
    c.add_argument("photo")
    c.add_argument("out")
    c.set_defaults(run=preview)
    c = commands.add_parser("print", parents=[address, look], help="print photos, one per sheet")
    c.add_argument("photos", nargs="+")
    c.set_defaults(run=print_photos)
    return p


def main() -> None:
    args = parser().parse_args()
    try:
        asyncio.run(args.run(args))
    except OutcomeUnknown as e:
        sys.exit(f"{e}. Look at the printer before printing it again.")
    except (PrintError, BleakError, OSError) as e:
        sys.exit(f"error: {e or type(e).__name__}")
    except KeyboardInterrupt:
        sys.exit("stopped. A photo that was already sent will still print.")


if __name__ == "__main__":
    main()
