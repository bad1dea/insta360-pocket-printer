# Research notes

How I worked out [the protocol](../PROTOCOL.md), what turned out to be wrong, and what's still open. All of it is from
my own printer in December 2026. The recordings and firmware aren't here: the recordings contain serials and photos,
and the firmware isn't mine to publish.

## Order of work

1. Scanned for the printer and read its Bluetooth services. It has BLE, Classic serial ports and an Apple accessory
   channel, which didn't say which one the app uses.
2. Read the firmware from the printer. It runs Linux on an Allwinner chip, and one program does all the work. Ghidra
   gave the frame layout, the header checksum, the command names and the status texts.
3. Recorded the iPhone app connecting and reading the status, without printing. That showed it uses BLE and corrected
   the frame layout.
4. Recorded the app printing two photos. That gave the print job, and both JPEGs came out of the recording intact.
5. Printed from Linux.

## What the firmware got me wrong

- A function is called `prt_v2_crc16_check`, but the check is a CRC-32.
- I expected values in the text part of a reply. They're in the data after it.
- I took `print_pages` for the pages left. It's a lifetime count. The prints left are in the cartridge's `rfid_info`.

And two I got wrong from the recordings:

- Some replies seemed to fail their CRC. I had joined `FF01` and `FF03` into one stream, and the flow control bytes
  ended up inside frames. On `FF01` alone all of them pass.
- `rfid_info` `len` looked like prints used. It counts down.

## Transfers that stalled

Early prints stopped at a random chunk and lost the connection. The heartbeat and the image were being written at the
same time, and a heartbeat could land in the middle of a chunk. Sending one frame at a time fixed it.

## Colour

A photo sent as it is prints close to how it looks on screen. Brightening it first washed it out.

I printed a sheet with colour patches and six versions of one photo (`tools/test_sheet.py`) and photographed it in good
light. Greys sent as 142 measured about 180, skin came out light and slightly pink, and blacks were fine. Version 5 was
the closest and is now `--profile match`. The camera does its own processing, so these numbers only rank the versions.

## Compared with other Insta360 devices

I read these projects first, in case the printer shared a protocol with them. It doesn't.

| project | device | service | frame starts with |
|---|---|---|---|
| [insta360-toast-protocol](https://github.com/wangzexi/insta360-toast-protocol) | Toast e-paper display | `CE80`, then Wi-Fi | `FE EF 01` |
| [action-multicam-remote](https://github.com/dstrat28/action-multicam-remote) | cameras | `CE80` and `BE80` | several formats |
| this one | Pocket Printer | `FF00` | `1B 1C 26 20 56 32` |

Toast's `CE80` and the camera remote's `CE80` have the same number and different commands, so don't send one device's
commands to another because the numbers match.

## Still open

- What `print_margin_location` does, and whether `print_offset_y` can be changed.
- Whether `FF03` is flow control as I read it. It fits both recordings, but I haven't tried running it out of credits.
- `support:print_transform` in the handshake reply. It might let the printer do the rotation.
- Whether other firmware versions or cartridge types behave the same.
- The rest of the error codes.
