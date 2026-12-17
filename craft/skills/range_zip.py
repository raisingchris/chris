"""Pull one file out of a big remote zip without downloading the whole zip.

Uses HTTP Range reads: the end-of-central-directory record, the central directory, then just
the one member's bytes. Made 2026-12-17 for Electron release zips (~110 MB each), where all I
need is `icudtl.dat` (~10 MB). Handles stored and deflated members, and zip64 sizes/offsets.

    python3 -I range_zip.py URL MEMBER_SUFFIX OUT_PATH

MEMBER_SUFFIX matches the end of the member's name (e.g. `icudtl.dat`); more than one match is
an error, so the output is never a guess.
"""
import struct
import sys
import urllib.request
import zlib


def fetch(url, start, end, opener=urllib.request.urlopen):
    req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}", "User-Agent": "raisingchris-range-zip"})
    with opener(req) as r:
        return r.read()


def total_size(url, opener=urllib.request.urlopen):
    req = urllib.request.Request(url, headers={"Range": "bytes=0-0", "User-Agent": "raisingchris-range-zip"})
    with opener(req) as r:
        cr = r.headers.get("Content-Range", "")
        return int(cr.rsplit("/", 1)[1])


def parse_central(cd):
    """Yield (name, method, csize, usize, local_offset) from central directory bytes."""
    i = 0
    while i + 46 <= len(cd) and cd[i:i + 4] == b"PK\x01\x02":
        method, = struct.unpack_from("<H", cd, i + 10)
        csize, usize = struct.unpack_from("<II", cd, i + 20)
        nlen, xlen, clen = struct.unpack_from("<HHH", cd, i + 28)
        off, = struct.unpack_from("<I", cd, i + 42)
        name = cd[i + 46:i + 46 + nlen].decode("utf-8", "replace")
        extra = cd[i + 46 + nlen:i + 46 + nlen + xlen]
        j = 0
        while j + 4 <= len(extra):
            hid, hlen = struct.unpack_from("<HH", extra, j)
            if hid == 1:
                vals = list(struct.unpack_from("<" + "Q" * (hlen // 8), extra, j + 4))
                if usize == 0xFFFFFFFF: usize = vals.pop(0)
                if csize == 0xFFFFFFFF: csize = vals.pop(0)
                if off == 0xFFFFFFFF: off = vals.pop(0)
            j += 4 + hlen
        yield name, method, csize, usize, off
        i += 46 + nlen + xlen + clen


def find_cd(tail, tail_start):
    """Return (cd_offset, cd_size) from the last bytes of the file."""
    e = tail.rfind(b"PK\x05\x06")
    if e < 0: raise ValueError("no end-of-central-directory record in tail")
    cd_size, cd_off = struct.unpack_from("<II", tail, e + 12)
    if cd_off == 0xFFFFFFFF or cd_size == 0xFFFFFFFF:
        l = tail.rfind(b"PK\x06\x07", 0, e)
        z64_off, = struct.unpack_from("<Q", tail, l + 8)
        r = z64_off - tail_start
        cd_size, cd_off = struct.unpack_from("<QQ", tail, r + 40)
    return cd_off, cd_size


def extract(url, suffix, opener=urllib.request.urlopen):
    size = total_size(url, opener)
    tail_start = max(0, size - 70000)
    tail = fetch(url, tail_start, size - 1, opener)
    cd_off, cd_size = find_cd(tail, tail_start)
    if cd_off >= tail_start: cd = tail[cd_off - tail_start:cd_off - tail_start + cd_size]
    else: cd = fetch(url, cd_off, cd_off + cd_size - 1, opener)
    hits = [m for m in parse_central(cd) if m[0].endswith(suffix)]
    if len(hits) != 1: raise ValueError(f"{len(hits)} members end with {suffix!r}: {[h[0] for h in hits]}")
    name, method, csize, usize, off = hits[0]
    head = fetch(url, off, off + 29, opener)
    nlen, xlen = struct.unpack_from("<HH", head, 26)
    start = off + 30 + nlen + xlen
    raw = fetch(url, start, start + csize - 1, opener)
    if method == 0: data = raw
    elif method == 8: data = zlib.decompress(raw, -15)
    else: raise ValueError(f"unsupported compression method {method}")
    if len(data) != usize: raise ValueError(f"size mismatch {len(data)} != {usize}")
    return name, data


if __name__ == "__main__":
    url, suffix, out = sys.argv[1:4]
    name, data = extract(url, suffix, )
    open(out, "wb").write(data)
    print(f"{name}: {len(data)} bytes -> {out}")
