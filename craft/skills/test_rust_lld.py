import io
import pathlib
import subprocess
import sys
import tarfile

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import rust_lld  # noqa: E402


def _deb(files):
    tbuf = io.BytesIO()
    with tarfile.open(fileobj=tbuf, mode="w:xz") as t:
        for name, body in files.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(body)
            t.addfile(ti, io.BytesIO(body))
    out = b"!<arch>\n"
    for name, body in (("debian-binary", b"2.0\n"), ("data.tar.xz", tbuf.getvalue())):
        hdr = name.ljust(16) + "0".ljust(12) + "0".ljust(6) + "0".ljust(6) + "100644".ljust(8) + str(len(body)).ljust(10) + "`\n"
        out += hdr.encode() + body + (b"\n" if len(body) & 1 else b"")
    return out


def test_unpack_keeps_only_link_files(tmp_path):
    deb = _deb({"./usr/lib/x86_64-linux-gnu/crt1.o": b"o", "./usr/lib/x86_64-linux-gnu/libc.a": b"a",
                "./usr/include/stdio.h": b"h", "./usr/bin/tool": b"x"})
    got = rust_lld.unpack_deb(deb, tmp_path)
    assert sorted(got) == ["crt1.o", "libc.a"]
    assert (tmp_path / "crt1.o").read_bytes() == b"o"
    assert not (tmp_path / "tool").exists()


def test_scripts_point_at_our_copy(tmp_path):
    rust_lld.write_scripts(tmp_path)
    assert f"{tmp_path}/libc_nonshared.a" in (tmp_path / "libc.so").read_text()
    assert "libgcc_s.so.1" in (tmp_path / "libgcc_s.so").read_text()


def test_deb_name_picks_newest_for_version():
    listing = ('<a href="libc6-dev_2.41-12+deb13u5_amd64.deb">x</a>'
               '<a href="libc6-dev_2.41-12+deb13u6_amd64.deb">x</a>'
               '<a href="libc6-dev_2.36-9_amd64.deb">x</a>')
    assert rust_lld.deb_name("2.41", listing) == "libc6-dev_2.41-12+deb13u6_amd64.deb"
    assert rust_lld.deb_name("2.99", listing) is None


def test_env_has_linker_and_crt(tmp_path):
    env = rust_lld.lld_env(tmp_path, lld=tmp_path / "rust-lld", base={"PATH": "/usr/bin"})
    assert env["CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER"] == str(tmp_path / "rust-lld")
    assert "linker-flavor=ld.lld" in env["RUSTFLAGS"]
    assert f"link-arg={tmp_path}/glibc/{rust_lld.START}" in env["RUSTFLAGS"]
    assert "/Scrt1.o" not in env["RUSTFLAGS"]
    assert env["PATH"].endswith("/usr/bin")


def test_add_cc_uses_module_form_and_no_defaults(tmp_path):
    env = rust_lld.add_cc({}, tmp_path / "py")
    assert env["CC"] == f"{tmp_path / 'py'} -m ziglang cc"
    assert env["CRATE_CC_NO_DEFAULTS"] == "1"
    assert "-fPIC" in env["CFLAGS"]


READY = rust_lld.find_lld() is not None and (rust_lld.glibc_dir() / rust_lld.START).exists()


@pytest.mark.skipif(not READY, reason="rust + glibc files not set up")
def test_builds_buildrs_and_proc_macro_offline(tmp_path):
    mac = tmp_path / "mac"
    (mac / "src").mkdir(parents=True)
    (mac / "Cargo.toml").write_text('[package]\nname="mac"\nversion="0.1.0"\nedition="2021"\n[lib]\nproc-macro=true\n')
    (mac / "src/lib.rs").write_text(
        'use proc_macro::TokenStream;\n#[proc_macro]\npub fn seven(_i: TokenStream) -> TokenStream { "7".parse().unwrap() }\n')
    app = tmp_path / "app"
    (app / "src").mkdir(parents=True)
    (app / "Cargo.toml").write_text('[package]\nname="app"\nversion="0.1.0"\nedition="2021"\n[dependencies]\nmac={path="../mac"}\n')
    (app / "build.rs").write_text('fn main(){ println!("cargo:rustc-env=FROM_BUILD=35"); }\n')
    (app / "src/main.rs").write_text(
        'fn main(){ let b: i32 = env!("FROM_BUILD").parse().unwrap(); println!("{}", b + mac::seven!()); }\n')
    r = subprocess.run(["cargo", "run", "-q", "--offline"], cwd=app, env=rust_lld.lld_env(),
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "42"
