# esp32-image-parser

Read an ESP32 firmware image, check it, and build one.

An image is what `esptool elf2image` writes and what the ROM bootloader reads out
of flash: a header, an extended header, the segments, a padding, an XOR checksum
and optionally a SHA256 digest. This package parses that, verifies the checksum
and the digest, and reports the header fields and the segments. It also builds an
image from segment data, which is how the tests and the demo make one without a
compiler.

Pure Python, no dependencies, no serial port, no esptool.

## The format it implements

From the esptool documentation, "Firmware Image Format" for the ESP32
(<https://docs.espressif.com/projects/esptool/en/latest/esp32/advanced-topics/firmware-image-format.html>).
Every multi-byte field is little-endian.

**File header, 8 bytes**

| Byte | Meaning |
| --- | --- |
| 0 | magic, always `0xE9` |
| 1 | number of segments |
| 2 | SPI flash mode: 0 QIO, 1 QOUT, 2 DIO, 3 DOUT |
| 3 | high nibble flash size (0 = 1MB, 1 = 2MB, 2 = 4MB, 3 = 8MB, 4 = 16MB), low nibble frequency (0 = 40MHz, 1 = 26MHz, 2 = 20MHz, `0xF` = 80MHz) |
| 4-7 | entry point |

**Extended header, 16 bytes**

| Byte | Meaning |
| --- | --- |
| 0 | WP pin |
| 1-3 | drive settings for the SPI flash pins |
| 4-5 | chip id |
| 6 | minimum chip revision, deprecated single byte |
| 7-8 | minimum chip revision as `major * 100 + minor` |
| 9-10 | maximum chip revision as `major * 100 + minor` |
| 11-14 | reserved |
| 15 | 1 when a SHA256 digest is appended |

**Segments** are a 4 byte load address, a 4 byte length, then the data. **Footer:**
zero padding until the image up to the checksum is a multiple of 16 bytes, then
one byte holding the XOR of every segment data byte starting from `0xEF`. If the
extended header says so, the SHA256 of everything before it follows.

## Use

```python
from esp_image import ImageError, parse

raw = open("app.bin", "rb").read()
try:
    image = parse(raw)
except ImageError as exc:
    print("not a usable image:", exc)
else:
    print(image.describe())
    for segment in image.segments:
        print("0x%08X %d bytes" % (segment.load_address, segment.size))
```

`describe()` returns the segment count, the flash mode, size and frequency as
names, the entry point, the chip id, the revisions, the checksum, the payload
size and the total size.

## API

| Call | Meaning |
| --- | --- |
| `parse(data)` | Read an image and check it. Raises `ImageError` for a bad magic, a truncated file, a segment that runs past the end, non-zero padding, a checksum mismatch or a digest mismatch. |
| `build(segments, entry_point, ...)` | Build an image from `(load_address, data)` pairs, with the flash settings, chip id, revisions and digest flag as arguments. |
| `checksum_of(segments)` | The XOR checksum on its own. |
| `Image`, `Segment` | The parsed result: header fields, segments, checksum, digest, total size. |
| `ImageError` | A malformed image or a failed check. |

## Demo

`examples/demo.py` builds a three segment image, prints the header, the segment
table with a short hash of each segment, and the checksum and digest. Then it
shows a byte flipped inside a segment, an image cut short, and a changed header
byte all being refused with the reason. The image is synthetic: made-up bytes
built by this module, not a compiled application, and nothing is flashed.

```
python examples/demo.py
```

Output, identical on every run:

```
synthetic image: 3 segments, 176 bytes on the flash

header
  segments         3
  flash_mode       DIO
  flash_size       4MB
  flash_frequency  80MHz
  entry_point      0x400D0020
  chip_id          0
  min_revision     0
  max_revision     65535
  hash_appended    True
  checksum         0xEB
  payload_bytes    84
  total_size       176

segments
  load         size     sha256     first bytes
  0x3F400020   4        9f64a747e1b9 01 02 03 04
  0x400D0020   64       fdeab9acf371 00 01 02 03 04 05 06 07
  0x3FFB0000   16       be45cb2605bf 00 01 02 03 04 05 06 07

checksum 0xEB over 84 payload bytes, digest 2406784fb73fd465...

a byte flipped inside the first segment's data:
  refused: checksum is 0xEB but the segment data gives 0x14

an image cut short at 60 of 176 bytes:
  refused: segment 1 claims 64 bytes but the image ends first

the digest covers the whole image, so a changed header byte fails too:
  refused: the SHA256 digest does not match the image
```

## Tests

```
python -m pytest
```

20 tests: a build and parse round trip, the header fields, the flash mode, size
and frequency decoding, the chip id and revisions, the checksum definition, an
image without a digest, the largest entry point, a single segment image, and the
failure paths (wrong magic, truncation, a corrupted segment byte, a changed
header byte, non-zero padding, a segment that runs past the end, a segment count
of zero, and the build-side validations).

## Notes and limits

- The format follows the esptool documentation for the ESP32. Other chips share
  most of it but add their own fields, so an image for a newer part may carry
  values this parser reports as "unknown" rather than decoding them wrongly.
- Secure boot signatures appended after the digest are not parsed or checked. If
  you need to verify those, use esptool.
- Nothing here flashes, erases or talks to a device. It reads and builds bytes.
- The demo and the tests use synthetic images. This has not been run against a
  real `app.bin` from an ESP32 build, and nothing was flashed; the parsing is
  byte arithmetic checked against the documented layout on a desktop.
