"""Build an ESP32 firmware image, read it back, and show two bad ones refused.

The image here is synthetic: three segments of made-up bytes, built with the same
module that reads it. No compiler produced it, it is not a real application, and
nothing was flashed to a device. What is real is the format: the header, the
segments, the XOR checksum and the SHA256 digest all follow the esptool
documentation.

Run it to see the header fields, the segment table and the checks, and to see a
corrupted image and a truncated one rejected with the reason.
"""

import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from esp_image import ImageError, build, parse  # noqa: E402

SEGMENTS = [
    (0x3F400020, b"\x01\x02\x03\x04"),
    (0x400D0020, bytes(range(64))),
    (0x3FFB0000, bytes(range(16))),
]
ENTRY_POINT = 0x400D0020


def main() -> None:
    raw = build(SEGMENTS, entry_point=ENTRY_POINT, chip_id=0)
    image = parse(raw)

    print("synthetic image: %d segments, %d bytes on the flash" % (len(SEGMENTS), len(raw)))
    print()
    print("header")
    for key, value in image.describe().items():
        print("  %-16s %s" % (key, value))
    print()
    print("segments")
    print("  %-12s %-8s %-10s %s" % ("load", "size", "sha256", "first bytes"))
    for segment in image.segments:
        digest = hashlib.sha256(segment.data).hexdigest()[:12]
        head = segment.data[:8].hex(" ").upper()
        print("  0x%08X   %-8d %-10s %s" % (segment.load_address, segment.size, digest, head))
    print()
    print("checksum 0x%02X over %d payload bytes, digest %s"
          % (image.checksum, image.payload_bytes, image.digest.hex()[:16] + "..."))
    print()

    corrupted = bytearray(raw)
    corrupted[34] ^= 0xFF
    print("a byte flipped inside the first segment's data:")
    try:
        parse(bytes(corrupted))
    except ImageError as exc:
        print("  refused: %s" % exc)

    print()
    print("an image cut short at 60 of %d bytes:" % len(raw))
    try:
        parse(raw[:60])
    except ImageError as exc:
        print("  refused: %s" % exc)

    print()
    print("the digest covers the whole image, so a changed header byte fails too:")
    changed = bytearray(raw)
    changed[5] ^= 0x01
    try:
        parse(bytes(changed))
    except ImageError as exc:
        print("  refused: %s" % exc)


if __name__ == "__main__":
    main()
