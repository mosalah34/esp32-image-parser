"""ESP32 firmware images.

``parse`` reads an image and checks its header, its segments, the XOR checksum and
the SHA256 digest. ``build`` produces an image from segment data, which is what
the tests and the demo use. ``Image.describe`` gives a dictionary of the header
fields for a log line or a summary table.

Pure Python, no dependencies, no serial port and no esptool.
"""

from .image import (
    CHECKSUM_SEED,
    DIGEST_BYTES,
    EXTENDED_HEADER_BYTES,
    FLASH_FREQUENCIES,
    FLASH_MODES,
    FLASH_SIZES,
    HEADER_BYTES,
    MAGIC,
    MAX_SEGMENTS,
    Image,
    ImageError,
    Segment,
    build,
    checksum_of,
    parse,
)

__all__ = [
    "CHECKSUM_SEED",
    "DIGEST_BYTES",
    "EXTENDED_HEADER_BYTES",
    "FLASH_FREQUENCIES",
    "FLASH_MODES",
    "FLASH_SIZES",
    "HEADER_BYTES",
    "MAGIC",
    "MAX_SEGMENTS",
    "Image",
    "ImageError",
    "Segment",
    "build",
    "checksum_of",
    "parse",
]

__version__ = "0.1.0"
