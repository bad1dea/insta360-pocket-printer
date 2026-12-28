# Insta360 Pocket Printer

Print to the Insta360 Pocket Printer from a computer, over Bluetooth, without the Insta360 app. A small Python
command line tool, plus notes on the protocol the printer speaks. Not affiliated with Insta360.

I also made an iPhone and iPad app for the same printer, called Frameout. How I figured all of this out is
[in this note](https://decompile.rs/notes/i-just-wanted-to-print-a-photo/).

## Printing

Needs Python 3.11, [uv](https://docs.astral.sh/uv/) and Bluetooth. Turn the printer on, run it on battery (it refuses
to print while charging) and disconnect it from the phone app first.

```sh
uv run openpocketprint status
uv run openpocketprint preview photo.jpg sheet.jpg --layout border
uv run openpocketprint print photo.jpg --layout border
```

`print` shows the battery and how many prints the cartridge has left, then asks before it uses paper. Give it several
photos to get a sheet each. A sheet takes about 70 seconds, and the printer waits for you to take it before it starts
the next one.

`--layout` is `frameless`, `border` (2.5 mm all round) or `notes` (a blank strip at the bottom to write on). `--fit`
shows the whole photo instead of cropping it. `--rotate`, `--zoom` and `--pan` move the crop, and `preview` saves the
result without a printer. `--profile match` corrects for the printer making mid-tones too bright. I tuned it on one
photo and one cartridge, so it's off by default.

On Linux my adapter would only connect once Bluetooth Classic was off:

```sh
sudo btmgmt bredr off     # "on" to put it back
```

## If the connection drops

The printer starts on its own once it has the last piece of a photo, so sending that photo again can print it twice.
The tool only resends a photo whose last piece hasn't gone out. After that it reconnects and watches the status, and
if it can't tell what happened it says so and stops.

## What's been tested

Everything here comes from one printer (model CINSEBGC, firmware V1.02.14) and two kinds of cartridge.

- It prints real photos from Linux. I haven't cut the connection in the middle of a real print since rewriting the
  resend and reconnect parts, so those have only run against the fake printer in `tests/`.
- Decoding and encoding match the official app: all 384 frames in two recordings of it come out byte for byte the same.
- I haven't tried it on macOS or Windows. bleak supports both.

It doesn't update firmware, rename the printer or touch cartridge authorization.

## Layout

- `openpocketprint/frame.py`: the frame format.
- `openpocketprint/job.py`: the messages in a print job.
- `openpocketprint/printer.py`: the Bluetooth connection, status and printing.
- `openpocketprint/imaging.py`: turns a photo into the 640x860 JPEG the printer takes.
- `tools/read_capture.py`: lists the printer's frames in an iPhone Bluetooth recording.
- `tools/test_sheet.py`: makes a colour test sheet.
- [PROTOCOL.md](PROTOCOL.md): how the printer talks.
- [docs/research-notes.md](docs/research-notes.md): how I worked it out, and what I still don't know.

`uv run pytest` runs the tests. They don't need a printer.

## License

MIT, see LICENSE.
