# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""A compressed body of a few kilobytes does not unpack to more than the ceiling it is held to (GH-3340)."""

from __future__ import annotations

import bz2
import gzip
import tarfile
import tracemalloc
import zipfile
import zlib
from io import BytesIO

import pytest

from wetterdienst.exceptions import DownloadError
from wetterdienst.util import archive
from wetterdienst.util.archive import (
    MAX_UNPACKED_BYTES,
    bunzip2,
    gunzip,
    gunzip_lines,
    open_tar,
    open_zip,
    read_unpacked,
)
from wetterdienst.util.network import File

URL = "https://example.invalid/data/file.bin?token=SECRET"
#: the size of what the archives below unpack to, and the ceiling they are held to
SIZE = 2_000_000
LIMIT = 100_000
ZEROS = bytes(SIZE)


def _file(content: bytes) -> File:
    return File(url=URL, content=BytesIO(content), status=200)


def _zip(**members: bytes) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _tar(**members: bytes) -> bytes:
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, content in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, BytesIO(content))
    return buffer.getvalue()


def _refused(raised: pytest.ExceptionInfo[DownloadError]) -> None:
    """Check that the error names the file without its query, and says nothing of how the bomb was made."""
    assert raised.value.url == "https://example.invalid/data/file.bin"
    assert str(raised.value) == (
        "Failed to download https://example.invalid/data/file.bin: the file unpacks to more than the 0.09537 MB allowed"
    )
    assert "SECRET" not in str(raised.value)


def test_the_default_ceiling_is_a_gibibyte() -> None:
    """Ten times the largest table a provider serves unpacked, and held in memory whole."""
    assert MAX_UNPACKED_BYTES == 1024**3


def test_a_bz2_body_that_unpacks_past_the_ceiling_is_refused() -> None:
    """1 KB of bz2 is 2 MB here; the ceiling is hit while unpacking, not after."""
    packed = bz2.compress(ZEROS)
    assert len(packed) < 1000
    with pytest.raises(DownloadError) as raised:
        bunzip2(packed, url=URL, limit=LIMIT)
    _refused(raised)


def test_a_bz2_body_inside_the_ceiling_is_unpacked_as_bz2_decompress_does() -> None:
    """Exactly the ceiling is inside it; several streams are unpacked to the end; trailing bytes are not read."""
    one = bz2.compress(b"a" * 100)
    assert bunzip2(one, url=URL, limit=100) == b"a" * 100
    assert bunzip2(one + bz2.compress(b"b" * 50), url=URL, limit=150) == bz2.decompress(one) + b"b" * 50
    assert bunzip2(one + b"garbage", url=URL, limit=100) == b"a" * 100
    assert bunzip2(b"", url=URL, limit=100) == b""
    with pytest.raises(DownloadError):
        bunzip2(one + bz2.compress(b"b"), url=URL, limit=100)


def test_a_bz2_body_that_is_no_bz2_fails_as_it_did() -> None:
    """The errors swsmos catches to answer a body it cannot read are the errors of `bz2.decompress`."""
    packed = bz2.compress(b"a" * 1000)
    with pytest.raises(ValueError, match="end-of-stream"):
        bunzip2(packed[:-10], url=URL, limit=LIMIT)
    with pytest.raises(OSError, match="Invalid data stream"):
        bunzip2(b"not bz2 at all", url=URL, limit=LIMIT)


def test_a_gzip_body_that_unpacks_past_the_ceiling_is_refused() -> None:
    """The same for gzip."""
    packed = gzip.compress(ZEROS)
    assert len(packed) < 10_000
    with pytest.raises(DownloadError) as raised:
        gunzip(_file(packed), limit=LIMIT)
    _refused(raised)
    assert gunzip(_file(gzip.compress(b"abc")), limit=3) == b"abc"


def test_a_gzip_body_that_is_no_gzip_fails_as_it_did() -> None:
    """`BadGzipFile` is an `OSError`, as it was."""
    with pytest.raises(OSError, match="Not a gzipped file"):
        gunzip(_file(b"not gzip at all"), limit=LIMIT)


def test_a_failed_download_is_not_unpacked() -> None:
    """The failure a download stored is what is raised, as it is for a caller that reads `file.content`."""
    failure = ConnectionError("down")
    with pytest.raises(ConnectionError):
        gunzip(File(url=URL, content=failure, status=500), limit=LIMIT)


def test_a_stream_is_read_to_the_ceiling_and_no_further() -> None:
    """What `read_unpacked` hands back is at most the ceiling, whichever stream it is asked of."""
    assert read_unpacked(BytesIO(b"x" * 10), url=URL, limit=10) == b"x" * 10
    with pytest.raises(DownloadError):
        read_unpacked(BytesIO(b"x" * 11), url=URL, limit=10)


def test_a_zip_archive_that_unpacks_past_the_ceiling_is_refused_before_a_member_is_read() -> None:
    """The members claim their sizes in the archive's directory, and the sum of them is checked when it is opened."""
    packed = _zip(**{"produkt_a.txt": ZEROS})
    assert len(packed) < 10_000
    with pytest.raises(DownloadError) as raised:
        open_zip(_file(packed), limit=LIMIT)
    _refused(raised)


def test_a_zip_archive_of_many_members_is_held_to_the_sum() -> None:
    """Each member is small and the archive is not: the ceiling is for the archive, which is read whole."""
    packed = _zip(**{f"m{i}.txt": bytes(LIMIT // 4) for i in range(8)})
    with pytest.raises(DownloadError):
        open_zip(_file(packed), limit=LIMIT)
    zfs = open_zip(_file(packed), limit=LIMIT * 4)
    assert len(zfs.glob("*.txt")) == 8


def _lying_zip(real: int, claimed: int, compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    """Build a zip archive of one member of ``real`` zeros that claims ``claimed`` bytes, with the CRC of those."""
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", compression) as archive_:
        archive_.writestr("a.txt", bytes(real))
    packed = bytearray(buffer.getvalue())
    crc = zlib.crc32(bytes(claimed)).to_bytes(4, "little")
    local = packed.find(b"PK\x03\x04")
    directory = packed.find(b"PK\x01\x02")
    # the CRC and the sizes (compressed, then uncompressed) of the member: in its local header and in the directory
    for offset in (local + 14, directory + 16):
        packed[offset : offset + 4] = crc
    for offset in (local + 22, directory + 24):
        assert int.from_bytes(packed[offset : offset + 4], "little") == real
        packed[offset : offset + 4] = claimed.to_bytes(4, "little")
    return bytes(packed)


@pytest.mark.parametrize("compression", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_a_zip_member_that_is_not_deflated_is_refused(compression: int) -> None:
    """`zipfile` unpacks a bzip2 or LZMA member whole before it cuts it to its claim, so they are not read."""
    packed = _lying_zip(SIZE, 10, compression)
    with pytest.raises(DownloadError, match="compressed in a way that is not read"):
        open_zip(_file(packed), limit=LIMIT)


def test_a_zip_member_that_holds_more_than_it_claims_is_read_in_chunks() -> None:
    """A deflated member that claims 10 bytes and holds 50 MB is cut at its claim, with a chunk in memory."""
    packed = _lying_zip(50_000_000, 10)
    assert len(packed) < 100_000
    zfs = open_zip(_file(packed), limit=100)
    started = not tracemalloc.is_tracing()
    tracemalloc.start()
    tracemalloc.reset_peak()
    try:
        assert zfs.open("a.txt").read() == bytes(10)
        assert zfs.open("a.txt", "rb").read(2**31) == bytes(10)
        assert zfs.cat_file("a.txt") == bytes(10)
        assert zfs.open("a.txt", "r", encoding="ascii").read() == "\0" * 10
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        if started:
            tracemalloc.stop()
    assert peak < 20_000_000


def test_a_zip_member_is_read_in_the_sizes_it_is_asked_for() -> None:
    """The wrapper of a member is read as a file is: by size, to the end, and as a context."""
    zfs = open_zip(_file(_zip(**{"a.txt": b"0123456789"})), limit=100)
    with zfs.open("a.txt") as member:
        assert member.read(4) == b"0123"
        assert member.read() == b"456789"
        assert member.read() == b""
    big = _zip(**{"b.bin": bytes(3 * 1024 * 1024)})
    zfs_big = open_zip(_file(big), limit=4 * 1024 * 1024)  # held: it closes the archive when it is collected
    with zfs_big.open("b.bin") as member:
        assert len(member.read(1024 * 1024 + 1)) == 1024 * 1024 + 1
        assert len(member.read()) == 2 * 1024 * 1024 - 1


def test_a_stream_is_read_without_reserving_the_ceiling() -> None:
    """Asking a gzip stream for 2 GiB in one call reserves it; asking in chunks holds a chunk."""
    started = not tracemalloc.is_tracing()
    tracemalloc.start()
    tracemalloc.reset_peak()
    try:
        assert gunzip(_file(gzip.compress(b"abc")), limit=2 * 1024**3) == b"abc"
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        if started:
            tracemalloc.stop()
    assert peak < 20_000_000


def test_a_zip_archive_that_is_none_is_a_bad_zip_file_as_it_was() -> None:
    """`BadZipFile` is what the callers catch to say an archive is corrupted."""
    with pytest.raises(zipfile.BadZipFile):
        open_zip(_file(b"not a zip"), limit=LIMIT)


def test_a_tar_archive_that_holds_more_than_the_ceiling_is_refused() -> None:
    """The sizes of its members are in their headers."""
    packed = _tar(**{"a.bin": ZEROS})
    with pytest.raises(DownloadError) as raised:
        open_tar(BytesIO(packed), url=URL, limit=LIMIT)
    _refused(raised)
    tfs = open_tar(BytesIO(_tar(**{"a.bin": b"abc", "b.bin": b"def"})), url=URL, limit=6)
    assert sorted(tfs.glob("*")) == ["a.bin", "b.bin"]


def test_a_tar_archive_that_is_none_is_a_read_error_as_it_was() -> None:
    """The radar callers fall back to a plain gzip on `tarfile.ReadError`."""
    with pytest.raises(tarfile.ReadError):
        open_tar(BytesIO(b"x" * 2000), url=URL, limit=LIMIT)


def test_a_tar_archive_with_links_is_refused() -> None:
    """A link is read as the file it points to, so many links to one member would unpack to many times its size."""
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive_:
        info = tarfile.TarInfo("a.bin")
        info.size = 10
        archive_.addfile(info, BytesIO(bytes(10)))
        link = tarfile.TarInfo("b.bin")
        link.type = tarfile.LNKTYPE
        link.linkname = "a.bin"
        archive_.addfile(link)
    with pytest.raises(DownloadError, match="holds links"):
        open_tar(BytesIO(buffer.getvalue()), url=URL, limit=LIMIT)


def _gz_file(body: bytes) -> File:
    return File(url="https://example.org/a.csv.gz", content=BytesIO(gzip.compress(body)), status=200)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"a;b\n" + b"".join(b"%d;x\n" % number for number in range(1000)), id="lines"),
        pytest.param(b"a;b\n" + b"1;x\n" * 500 + b"2;y", id="no-last-line-end"),
        pytest.param(b"a;b\n" + b'1;"x\ny"\n' * 500, id="quoted-line-ends"),
        pytest.param(b"a;b\n", id="header-only"),
        pytest.param(b"a;b", id="header-without-line-end"),
        pytest.param(b"", id="empty"),
    ],
)
def test_gunzip_lines_gives_whole_lines_under_the_header(monkeypatch: pytest.MonkeyPatch, body: bytes) -> None:
    """The blocks, without the header of all but the first, are the file."""
    monkeypatch.setattr(archive, "_CHUNK", 7)
    blocks = list(gunzip_lines(_gz_file(body), block=64))
    header = body[: body.find(b"\n") + 1]
    assert all(block.startswith(header) for block in blocks)
    assert blocks[0] + b"".join(block[len(header) :] for block in blocks[1:]) == body
    assert all(block.count(b'"') % 2 == 0 for block in blocks)
    assert all(block.endswith(b"\n") for block in blocks[:-1])
    assert len(blocks) > 1 or len(body) < 200


def test_gunzip_lines_holds_the_whole_file_to_the_limit() -> None:
    """The ceiling is of the file and not of a block."""
    with pytest.raises(DownloadError, match="unpacks to more than"):
        list(gunzip_lines(_gz_file(b"a\n" + b"1\n" * 1000), limit=100, block=16))


def test_gunzip_lines_raises_on_a_file_that_is_cut_short() -> None:
    """As `gunzip` does."""
    file = _gz_file(b"a\n" + b"1\n" * 1000)
    file.content = BytesIO(file.content.getvalue()[:-12])
    with pytest.raises(EOFError):
        list(gunzip_lines(file, block=16))


def test_gunzip_lines_holds_a_file_with_an_unclosed_quote_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    """No line after the quote is a place to cut, so the file is given in one for the reader to refuse."""
    monkeypatch.setattr(archive, "_CHUNK", 7)
    body = b'a;b\n1;N"M\n' + b"2;x\n" * 500
    assert list(gunzip_lines(_gz_file(body), block=64)) == [body]
