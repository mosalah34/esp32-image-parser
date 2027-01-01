"""The ESP32 firmware image format: read it, check it, and build one.

An image is what ``esptool elf2image`` writes and what the ROM bootloader reads
out of flash. The layout, from the esptool documentation:

* an 8 byte file header: magic ``0xE9``, segment count, SPI flash mode, a byte
  holding the flash size in its high nibble and the flash frequency in its low
  nibble, then the 4 byte entry point
* a 16 byte extended header: WP pin, three drive settings, the chip id, the
  minimum and maximum chip revision, four reserved bytes and a flag saying whether
  a SHA256 digest is appended
* the segments, each with a 4 byte load address, a 4 byte length and its data
* padding with zeros until one byte short of a multiple of 16, then the checksum:
  the XOR of every segment data byte, starting from ``0xEF``
* if the flag is set, the SHA256 of the image up to and including that checksum

Every multi-byte field is little-endian. ``parse`` reads an image and checks all
of that; ``build`` produces one, which is what the tests and the demo use.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

MAGIC = 0xE9
CHECKSUM_SEED = 0xEF
HEADER_BYTES = 8
EXTENDED_HEADER_BYTES = 16
SEGMENT_HEADER_BYTES = 8
DIGEST_BYTES = 32
MAX_SEGMENTS = 16

FLASH_MODES = {0: "QIO", 1: "QOUT", 2: "DIO", 3: "DOUT"}
FLASH_SIZES = {0: "1MB", 1: "2MB", 2: "4MB", 3: "8MB", 4: "16MB"}
FLASH_FREQUENCIES = {0: "40MHz", 1: "26MHz", 2: "20MHz", 0xF: "80MHz"}


class ImageError(ValueError):
    """Raised for a malformed image or a checksum that does not match."""


@dataclass
class Segment:
    """One segment of an image."""

    load_address: int
    data: bytes

    @property
    def size(self) -> int:
        return len(self.data)

    def __repr__(self) -> str:
        return "Segment(load=0x%08X, size=%d)" % (self.load_address, self.size)


@dataclass
class Image:
    """A parsed image."""

    segment_count: int
    flash_mode: int
    flash_size: int
    flash_frequency: int
    entry_point: int
    wp_pin: int
    drive_settings: bytes
    chip_id: int
    min_revision: int
    max_revision: int
    hash_appended: bool
    segments: List[Segment] = field(default_factory=list)
    checksum: int = 0
    digest: bytes = b""
    total_size: int = 0

    @property
    def flash_mode_name(self) -> str:
        return FLASH_MODES.get(self.flash_mode, "unknown (%d)" % self.flash_mode)

    @property
    def flash_size_name(self) -> str:
        return FLASH_SIZES.get(self.flash_size, "unknown (%d)" % self.flash_size)

    @property
    def flash_frequency_name(self) -> str:
        return FLASH_FREQUENCIES.get(
            self.flash_frequency, "unknown (%d)" % self.flash_frequency
        )

    @property
    def payload_bytes(self) -> int:
        return sum(segment.size for segment in self.segments)

    def describe(self) -> Dict[str, object]:
        return {
            "segments": self.segment_count,
            "flash_mode": self.flash_mode_name,
            "flash_size": self.flash_size_name,
            "flash_frequency": self.flash_frequency_name,
            "entry_point": "0x%08X" % self.entry_point,
            "chip_id": self.chip_id,
            "min_revision": self.min_revision,
            "max_revision": self.max_revision,
            "hash_appended": self.hash_appended,
            "checksum": "0x%02X" % self.checksum,
            "payload_bytes": self.payload_bytes,
            "total_size": self.total_size,
        }

    def __repr__(self) -> str:
        return "Image(segments=%d, entry=0x%08X, size=%d)" % (
            self.segment_count,
            self.entry_point,
            self.total_size,
        )


def checksum_of(segments: Sequence[Segment]) -> int:
    """The XOR of every segment data byte, starting from 0xEF."""
    value = CHECKSUM_SEED
    for segment in segments:
        for byte in segment.data:
            value ^= byte
    return value


def build(
    segments: Sequence[Tuple[int, bytes]],
    entry_point: int,
    chip_id: int = 0,
    flash_mode: int = 2,
    flash_size: int = 2,
    flash_frequency: int = 0xF,
    wp_pin: int = 0xEE,
    min_revision: int = 0,
    max_revision: int = 0xFFFF,
    hash_appended: bool = True,
) -> bytes:
    """Build an image from ``(load_address, data)`` pairs.

    The defaults describe a 4MB DIO image at 80MHz with a SHA256 digest, which is
    a common ESP32 application image. Nothing here talks to a device.
    """
    if not 1 <= len(segments) <= MAX_SEGMENTS:
        raise ImageError("an image carries 1..%d segments" % (MAX_SEGMENTS,))
    if not 0 <= entry_point <= 0xFFFFFFFF:
        raise ImageError("entry point out of range: %r" % (entry_point,))
    if flash_mode not in FLASH_MODES:
        raise ImageError("unknown SPI flash mode %r" % (flash_mode,))
    if flash_size not in FLASH_SIZES:
        raise ImageError("unknown SPI flash size %r" % (flash_size,))
    if flash_frequency not in FLASH_FREQUENCIES:
        raise ImageError("unknown SPI flash frequency %r" % (flash_frequency,))

    parts: List[Segment] = []
    for address, payload in segments:
        data = bytes(payload)
        if not 0 <= address <= 0xFFFFFFFF:
            raise ImageError("segment load address out of range: %r" % (address,))
        if len(data) == 0:
            raise ImageError("a segment needs at least one byte")
        parts.append(Segment(address, data))

    out = bytearray()
    out.append(MAGIC)
    out.append(len(parts))
    out.append(flash_mode)
    out.append(((flash_size & 0x0F) << 4) | (flash_frequency & 0x0F))
    out += entry_point.to_bytes(4, "little")

    out.append(wp_pin & 0xFF)
    out += bytes(3)                      # drive settings, left at zero here
    out += chip_id.to_bytes(2, "little")
    out.append(0)                        # deprecated single byte revision
    out += min_revision.to_bytes(2, "little")
    out += max_revision.to_bytes(2, "little")
    out += bytes(4)                      # reserved
    out.append(1 if hash_appended else 0)

    for segment in parts:
        out += segment.load_address.to_bytes(4, "little")
        out += segment.size.to_bytes(4, "little")
        out += segment.data

    # Pad with zeros until one byte short of a multiple of 16, then the checksum.
    while (len(out) + 1) % 16:
        out.append(0)
    out.append(checksum_of(parts))

    if hash_appended:
        out += hashlib.sha256(bytes(out)).digest()
    return bytes(out)


def parse(data: bytes) -> Image:
    """Parse an image and check its checksum and digest."""
    raw = bytes(data)
    if len(raw) < HEADER_BYTES + EXTENDED_HEADER_BYTES + 1:
        raise ImageError("an image is at least %d bytes, got %d"
                         % (HEADER_BYTES + EXTENDED_HEADER_BYTES + 1, len(raw)))
    if raw[0] != MAGIC:
        raise ImageError("magic byte is 0x%02X, expected 0x%02X" % (raw[0], MAGIC))

    segment_count = raw[1]
    if not 1 <= segment_count <= MAX_SEGMENTS:
        raise ImageError("segment count %d is outside 1..%d" % (segment_count, MAX_SEGMENTS))

    flash_mode = raw[2]
    size_and_freq = raw[3]
    flash_size = (size_and_freq >> 4) & 0x0F
    flash_frequency = size_and_freq & 0x0F
    entry_point = int.from_bytes(raw[4:8], "little")

    ext = raw[HEADER_BYTES:HEADER_BYTES + EXTENDED_HEADER_BYTES]
    wp_pin = ext[0]
    drive_settings = ext[1:4]
    chip_id = int.from_bytes(ext[4:6], "little")
    min_revision = int.from_bytes(ext[7:9], "little")
    max_revision = int.from_bytes(ext[9:11], "little")
    hash_appended = ext[15] == 1

    offset = HEADER_BYTES + EXTENDED_HEADER_BYTES
    segments: List[Segment] = []
    for index in range(segment_count):
        if offset + SEGMENT_HEADER_BYTES > len(raw):
            raise ImageError("segment %d starts past the end of the image" % (index,))
        address = int.from_bytes(raw[offset:offset + 4], "little")
        size = int.from_bytes(raw[offset + 4:offset + 8], "little")
        offset += SEGMENT_HEADER_BYTES
        if size == 0:
            raise ImageError("segment %d has no data" % (index,))
        if offset + size > len(raw):
            raise ImageError(
                "segment %d claims %d bytes but the image ends first" % (index, size)
            )
        segments.append(Segment(address, raw[offset:offset + size]))
        offset += size

    tail = raw[offset:]
    body_length = len(tail) - (DIGEST_BYTES if hash_appended else 0)
    if body_length < 1:
        raise ImageError("the image ends before its checksum")
    if (offset + body_length) % 16:
        raise ImageError(
            "padding brings the image up to the checksum to a multiple of 16 bytes; "
            "%d trailing bytes do not" % (body_length,)
        )
    body = tail[:body_length]
    if any(body[:-1]):
        raise ImageError("the padding before the checksum is not zero")

    stored = body[-1]
    computed = checksum_of(segments)
    if stored != computed:
        raise ImageError(
            "checksum is 0x%02X but the segment data gives 0x%02X" % (stored, computed)
        )

    digest = b""
    if hash_appended:
        digest = tail[body_length:]
        if len(digest) != DIGEST_BYTES:
            raise ImageError("the digest is %d bytes, expected %d" % (len(digest), DIGEST_BYTES))
        end = len(raw) - DIGEST_BYTES
        if hashlib.sha256(raw[:end]).digest() != digest:
            raise ImageError("the SHA256 digest does not match the image")

    return Image(
        segment_count=segment_count,
        flash_mode=flash_mode,
        flash_size=flash_size,
        flash_frequency=flash_frequency,
        entry_point=entry_point,
        wp_pin=wp_pin,
        drive_settings=drive_settings,
        chip_id=chip_id,
        min_revision=min_revision,
        max_revision=max_revision,
        hash_appended=hash_appended,
        segments=segments,
        checksum=stored,
        digest=digest,
        total_size=len(raw),
    )
