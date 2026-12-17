import io
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(__file__))
import range_zip


class FakeResp(io.BytesIO):
    def __init__(self, data, headers):
        super().__init__(data)
        self.headers = headers

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def make_opener(blob):
    def opener(req):
        a, b = req.headers["Range"].split("=")[1].split("-")
        a, b = int(a), int(b)
        return FakeResp(blob[a:b + 1], {"Content-Range": f"bytes {a}-{b}/{len(blob)}"})
    return opener


def test_extracts_deflated_and_stored_member():
    buf = io.BytesIO()
    payload = os.urandom(5000) + b"x" * 50000
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("electron/LICENSE", b"hello", compress_type=zipfile.ZIP_STORED)
        z.writestr("icudtl.dat", payload, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("other.bin", os.urandom(100000), compress_type=zipfile.ZIP_STORED)
    op = make_opener(buf.getvalue())
    name, data = range_zip.extract("http://x/z.zip", "icudtl.dat", opener=op)
    assert name == "icudtl.dat" and data == payload
    name, data = range_zip.extract("http://x/z.zip", "LICENSE", opener=op)
    assert data == b"hello"


def test_ambiguous_suffix_is_an_error():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a/x.dat", b"1")
        z.writestr("b/x.dat", b"2")
    try:
        range_zip.extract("http://x/z.zip", "x.dat", opener=make_opener(buf.getvalue()))
    except ValueError as e:
        assert "2 members" in str(e)
    else:
        raise AssertionError("expected ValueError")
