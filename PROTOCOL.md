# Pocket Printer protocol

From recordings of the official iPhone app, the printer's firmware and my own prints. One printer, model CINSEBGC,
firmware V1.02.14. The firmware calls this protocol V2. Anything I'm unsure of is marked as a guess.

## Bluetooth

The printer advertises as `Pocket Printer` and the last four digits of its address. It advertises service `FEE7` only,
so search by name: a scan for `FF00` finds nothing. It speaks both BLE and Bluetooth Classic, and the app uses BLE. No
pairing is needed.

Service `FF00`:

| characteristic | direction | use |
|---|---|---|
| `FF02` | write without response | requests |
| `FF01` | notify | replies and reports |
| `FF03` | notify | flow control |

The MTU is 185, so a write carries up to 182 bytes. Longer frames are split over several writes. Replies on `FF01` are
a byte stream: one notification can hold several frames or part of one.

`FF03` doesn't carry frames. On connecting it sends `01 07` and `02 b6 00`, then `01 01` after every write to `FF02`.
That reads as 7 credits, a maximum write of 182 bytes, and one credit back per write. In a recording of 1,078 writes
the app never had more than 7 outstanding. This client ignores `FF03` and waits 2 ms between writes, which has worked.

## Frames

Numbers are little-endian.

| offset | size | |
|---|---|---|
| 0 | 6 | `1B 1C 26 20 56 32` |
| 6 | 1 | class: 0 command, 2 image data, 3 handshake, 4 heartbeat |
| 7 | 1 | `14` request, `11` reply. The app's handshake and the printer's reports use `04`, the handshake reply `01` |
| 8 | 1 | sequence number, repeated in the reply |
| 9 | 2 | body length |
| 11 | 2 | `02 00` |
| 13 | 4 | CRC-32 of the body |
| 17 | 1 | sum of bytes 0 to 16, low 8 bits |
| 18 | | body |

The CRC is the usual reflected CRC-32 (polynomial `04C11DB7`, final XOR `FFFFFFFF`), but it starts from 0 instead of
`FFFFFFFF`.

The body of a command is text ending in `\r\n`, such as `getval power_info`. If there is data, it follows as two flag
bytes, a 2-byte length and the data. In a reply the first part repeats the command and the value is in the data. Other
classes have a plain body.

Values are ASCII `key:value` pairs separated by `;`. Some are percent-encoded, so `fetch%20paper`.

## Session

1. Subscribe to `FF01`.
2. Send the handshake, class 3:
   `print_phase:ON;ota_progress:ON;non_block:ON;device_status:ON;rfid_info:ON;heartbeat_timeout:2500`.
   The printer answers `01 00 46 00` and then
   `status:47000handshake%20ok;id:1;support:mileage_auth%2Cprint_transform`. `46` is the length of the text.
3. Send the heartbeat `id:1`, class 4, more often than every 2.5 seconds. The reply is four zero bytes.

After the handshake the printer sends reports without being asked: `report device_status`, `report power_info`,
`report rfid_info` and `report print_phase`.

## Reading

| request | reply |
|---|---|
| `getval printer_version` | `V1.02.14` |
| `getval device_status` | `work_status:00000idle;err:...` |
| `getval power_info` | `charging:OFF;battery_level:99` |
| `getval printer_counter` | `print_pages_total:4;print_pages:4`, both lifetime counts |
| `getval rfid_info` | `uid:...;pid:...;mod:...;max_len:10;len:6` |
| `getval pack_length` | 4096, as 4 bytes |
| `getval print_offset_x` | 0, as bytes |
| `getval print_offset_y` | 36, as bytes. Probably the pixels lost at the top of the sheet |
| `getval print_margin_location` | 1, as bytes. Meaning unknown |
| `getkey` with data `01 01 00 20` | the serial number, 32 bytes |

In `rfid_info`, `len` is the number of prints left and `max_len` is what the cartridge started with. `pid` is the type
of paper: `CINSEBGH` on a blank cartridge and `INSTA` on one with a printed footer.

The battery level can drop to 0 just after a print and come back a moment later.

### Status

| text | meaning |
|---|---|
| `work_status:00000idle` | ready |
| `work_status:00001printing` | printing |
| `work_status:00009selftest` | seen once on connecting, gone within 22 seconds |
| `err:11006fetch paper` | take the sheet out |
| `err:10030forbid print cause charging` | it won't print while charging |
| `err:20002Ribbon cassette ran out` | the cartridge is empty |
| `err:1100` | seen for a moment after `job_complete` |

`err` can hold several codes separated by commas.

## Printing a photo

Each photo is its own job, also in a batch.

1. `getval pack_length` gives 4096.
2. `setval file_info` with data `md5:<hex>;length:<bytes>;crc:<number>;type:print;name:task_file;task_id:<number>`.
   `crc` is the CRC above, over the JPEG, in decimal.
3. Send the JPEG in class 2 frames. Each body is the offset (4 bytes), the length (4 bytes) and up to 4084 bytes of the
   file. Wait for the reply with the same sequence number before sending the next. Its body is the chunk's offset and a
   zero byte.
4. `do job_complete` with data `job_id:<task_id>`. The app sends it after the print is finished. Sending it right after
   the last chunk also works.
5. Read `device_status` until it says `fetch paper`.

The printer starts about 0.3 seconds after the last chunk, before `job_complete`, and finishes the sheet without a
connection. Resending a photo after its last chunk can print it twice.

Send one frame at a time. If a heartbeat lands between the pieces of a chunk, the printer loses its place, stops
replying and drops the connection.

### Progress

`report print_phase` gives the pass. Seconds are from the last chunk, for the first sheet I recorded:

| type | pass | seconds |
|---|---|---|
| `01025` | preheat | 9 |
| `01022` | yellow | 16 |
| `01021` | magenta | 31 |
| `01020` | cyan | 46 |
| `01024` | overcoat | 61 |
| `01002` | done | 70 |

The second sheet had no preheat and took 66 seconds. There is nothing finer than the pass.

When the sheet is done the printer says it's idle for about 1.3 seconds before it says `fetch paper`. Wait for the
second one, or the next photo goes out while the sheet is still in the slot.

## The image

A baseline JPEG, RGB, 640x860. It covers the 53 x 71 mm printable area at about 12 pixels per mm. The paper itself is
longer, with a blank part at the bottom.

The printer starts from the bottom edge, so turn the image 180 degrees. About 3 mm is lost at the top of the finished
sheet. For an even border, add that much to the top one.
