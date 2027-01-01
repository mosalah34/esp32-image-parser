import hashlib

import pytest

from esp_image import (
    DIGEST_BYTES,
    MAGIC,
    ImageError,
    Segment,
    build,
    checksum_of,
    parse,
)

SEGMENTS = [(0x3F400020, b"\x01\x02\x03\x04"), (0x400D0020, bytes(range(20)))]


def sample(**kwargs):
    settings = {"entry_point": 0x400D0020}
    settings.update(kwargs)
    return build(SEGMENTS, **settings)


def test_a_built_image_parses_back():
    image = parse(sample())
    assert image.segment_count == 2
    assert image.entry_point == 0x400D0020
    assert [segment.load_address for segment in image.segments] == [0x3F400020, 0x400D0020]
    assert [segment.size for segment in image.segments] == [4, 20]
    assert image.payload_bytes == 24
    assert image.hash_appended is True
    assert len(image.digest) == DIGEST_BYTES


def test_the_header_starts_with_the_magic_and_the_segment_count():
    raw = sample()
    assert raw[0] == MAGIC
    assert raw[1] == 2
    assert len(raw) % 16 == 0


def test_the_flash_byte_holds_size_and_frequency():
    image = parse(sample(flash_mode=0, flash_size=3, flash_frequency=0))
    assert image.flash_mode_name == "QIO"
    assert image.flash_size_name == "8MB"
    assert image.flash_frequency_name == "40MHz"


def test_the_chip_id_and_revisions_survive():
    image = parse(sample(chip_id=9, min_revision=100, max_revision=399))
    assert image.chip_id == 9
    assert image.min_revision == 100
    assert image.max_revision == 399


def test_the_checksum_is_the_xor_of_the_segment_bytes_from_the_seed():
    segments = [Segment(0x1000, b"\x01\x02"), Segment(0x2000, b"\x03")]
    expected = 0xEF ^ 0x01 ^ 0x02 ^ 0x03
    assert checksum_of(segments) == expected


def test_an_image_without_a_digest_is_shorter_and_parses():
    with_hash = sample()
    without = sample(hash_appended=False)
    assert len(without) == len(with_hash) - DIGEST_BYTES
    image = parse(without)
    assert image.hash_appended is False
    assert image.digest == b""


def test_a_wrong_magic_is_refused():
    raw = bytearray(sample())
    raw[0] = 0x00
    with pytest.raises(ImageError):
        parse(bytes(raw))


def test_a_truncated_image_is_refused():
    raw = sample()
    with pytest.raises(ImageError):
        parse(raw[:20])


def test_a_corrupted_segment_byte_breaks_the_checksum():
    raw = bytearray(sample())
    raw[34] ^= 0xFF
    with pytest.raises(ImageError) as caught:
        parse(bytes(raw))
    assert "checksum" in str(caught.value)


def test_a_changed_header_breaks_the_digest():
    raw = bytearray(sample())
    raw[5] ^= 0x01                      # a byte of the entry point
    with pytest.raises(ImageError) as caught:
        parse(bytes(raw))
    assert "digest" in str(caught.value)


def test_non_zero_padding_is_refused():
    raw = bytearray(sample(hash_appended=False))
    raw[-2] = 0x7F                      # the byte before the checksum
    with pytest.raises(ImageError) as caught:
        parse(bytes(raw))
    assert "padding" in str(caught.value)


def test_a_segment_that_runs_past_the_end_is_refused():
    raw = bytearray(sample())
    raw[24 + 4:24 + 8] = (500).to_bytes(4, "little")   # first segment size
    with pytest.raises(ImageError):
        parse(bytes(raw))


def test_a_segment_count_of_zero_is_refused():
    raw = bytearray(sample())
    raw[1] = 0
    with pytest.raises(ImageError):
        parse(bytes(raw))


def test_building_with_no_segments_is_refused():
    with pytest.raises(ImageError):
        build([], entry_point=0x400D0020)


def test_building_with_an_empty_segment_is_refused():
    with pytest.raises(ImageError):
        build([(0x1000, b"")], entry_point=0x400D0020)


def test_building_with_an_unknown_flash_mode_is_refused():
    with pytest.raises(ImageError):
        build(SEGMENTS, entry_point=0x400D0020, flash_mode=9)


def test_the_digest_covers_everything_before_it():
    raw = sample()
    body = raw[:-DIGEST_BYTES]
    assert hashlib.sha256(body).digest() == raw[-DIGEST_BYTES:]


def test_describe_shows_the_fields():
    described = parse(sample()).describe()
    assert described["segments"] == 2
    assert described["flash_mode"] == "DIO"
    assert described["entry_point"] == "0x400D0020"
    assert described["hash_appended"] is True


def test_an_image_with_the_largest_entry_point_parses():
    image = parse(build(SEGMENTS, entry_point=0xFFFFFFFF))
    assert image.entry_point == 0xFFFFFFFF


def test_a_single_segment_image_parses():
    image = parse(build([(0x1000, b"\xAA" * 100)], entry_point=0x1000))
    assert image.segment_count == 1
    assert image.segments[0].size == 100
