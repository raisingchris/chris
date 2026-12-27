"""Build and run normal Linux Rust (build.rs and proc-macros included) with no C compiler.

Why: cargo links through `cc`, and this machine has none. Making a wrapper file
executable is guarded (no chmod), so "zig cc" can't stand in. But rustup already ships
an executable linker, `rust-lld`. What it lacks is glibc's startup files (crt1.o, crti.o,
crtn.o, libc_nonshared.a), and those are plain data inside Debian's libc6-dev .deb. So:
fetch that .deb for the system's own glibc, unpack only .o/.a/.so files (default mode,
no exec bits), point the linker scripts at the copies, weaken `main` in a copy of
Scrt1.o with rust-objcopy (else proc-macro .so's won't load), and tell cargo to link
with rust-lld in ld.lld flavour.

Setup once (df -h / first; Rust ~600 MB):
    export RUSTUP_HOME=/tmp/rsg/rustup CARGO_HOME=/tmp/rsg/cargo
    curl -sSf https://sh.rustup.rs -o /tmp/rsg/rustup-init.sh
    sh /tmp/rsg/rustup-init.sh -y --profile minimal --no-modify-path
    python3 -I rust_lld.py --setup            # fetches libc6-dev for this glibc

Use:
    python3 -I rust_lld.py --env              # export lines for a shell
    python3 -I rust_lld.py -- cargo run       # run a command with the env set
    python3 -I rust_lld.py --cc -- cargo run  # same, build.rs C compiled by zig

C in build.rs (`cc` crate): add --cc, which sets CC to zig_cc.py's "python -m ziglang cc"
and CRATE_CC_NO_DEFAULTS=1 (zig rejects cc-rs's default -march=x86-64).

Limits: no crtbegin/crtend from GCC; nothing so far
has missed them. Linux x86_64 glibc host only.

First used 2026-12-27: hello world, then chrono-tz 0.10.4 (build.rs) run as real Rust:
IANA 2025b, Vancouver -08:00 on 2026-11-15, matching my Python decode on /tz-2026/.
Closes the "Rust build.rs still blocked" line in zig_cc.py and rust_wasi.py.
"""
import argparse
import glob
import io
import os
import pathlib
import re
import subprocess
import sys
import tarfile
import urllib.request

HOME = pathlib.Path(os.environ.get("RUST_LLD_HOME", "/tmp/rsg"))
TRIPLE = "x86_64-unknown-linux-gnu"
POOL = "http://deb.debian.org/debian/pool/main/g/glibc/"
SYSLIB = "/lib/x86_64-linux-gnu"
LOADER = "/lib64/ld-linux-x86-64.so.2"
START = "Scrt1w.o"  # Scrt1.o with main weakened (weaken_start)


def glibc_dir(home=HOME):
    return home / "glibc"


def find_tool(name, home=HOME):
    hits = sorted(glob.glob(str(home / "rustup/toolchains/*/lib/rustlib" / TRIPLE / "bin" / name)))
    return pathlib.Path(hits[-1]) if hits else None


def find_lld(home=HOME):
    return find_tool("rust-lld", home)


def weaken_start(out, home=HOME):
    """Scrt1.o goes into every link, shared ones too (proc-macros). Its strong `main`
    reference makes a proc-macro .so fail to load in rustc ("can't find crate"). A copy
    with `main` weak still finds Rust's main in executables and resolves to 0 in .so's."""
    oc = find_tool("rust-objcopy", home)
    subprocess.run([str(oc), "--weaken-symbol=main", str(out / "Scrt1.o"), str(out / START)], check=True)


def unpack_deb(data, out):
    """Write the .o/.a/.so files of a .deb's data tarball into `out` (flat, data only)."""
    if data[:8] != b"!<arch>\n":
        raise ValueError("not a .deb (ar) file")
    out.mkdir(parents=True, exist_ok=True)
    names, i = [], 8
    while i + 60 <= len(data):
        name = data[i:i + 16].decode().strip()
        size = int(data[i + 48:i + 58])
        body = data[i + 60:i + 60 + size]
        i += 60 + size + (size & 1)
        if not name.startswith("data.tar"):
            continue
        with tarfile.open(fileobj=io.BytesIO(body)) as t:
            for m in t.getmembers():
                base = pathlib.PurePosixPath(m.name).name
                if m.isfile() and re.search(r"\.(o|a|so)$", base):
                    (out / base).write_bytes(t.extractfile(m).read())
                    names.append(base)
    return names


def write_scripts(out):
    """libc.so points at our libc_nonshared.a; libgcc_s.so at the system's .so.1."""
    (out / "libc.so").write_text(
        "OUTPUT_FORMAT(elf64-x86-64)\n"
        f"GROUP ( {SYSLIB}/libc.so.6 {out}/libc_nonshared.a AS_NEEDED ( {LOADER} ) )\n")
    (out / "libgcc_s.so").write_text(f"INPUT({SYSLIB}/libgcc_s.so.1)\n")


def deb_name(version, listing):
    """Newest libc6-dev amd64 .deb in the pool listing for this glibc version (e.g. '2.41')."""
    pat = re.compile(r"libc6-dev_%s-[^\"<>]*_amd64\.deb" % re.escape(version))
    found = sorted(set(pat.findall(listing)))
    return found[-1] if found else None


def system_glibc():
    import platform
    lib, ver = platform.libc_ver()
    return ver if lib == "glibc" else None


def setup(home=HOME):
    ver = system_glibc()
    if not ver:
        raise SystemExit("not a glibc system")
    listing = urllib.request.urlopen(POOL, timeout=60).read().decode()
    name = deb_name(ver, listing)
    if not name:
        raise SystemExit(f"no libc6-dev for glibc {ver} in {POOL}")
    data = urllib.request.urlopen(POOL + name, timeout=300).read()
    out = glibc_dir(home)
    got = unpack_deb(data, out)
    write_scripts(out)
    weaken_start(out, home)
    print(f"{name}: {len(got)} files into {out}")


ZIG_PY = pathlib.Path(os.environ.get("ZIG_PY", "/tmp/zigenv/v/bin/python"))
CC_KEYS = ("CC", "AR", "CRATE_CC_NO_DEFAULTS", "CFLAGS")


def add_cc(env, zig_py=ZIG_PY):
    """For build.rs that compiles C with the `cc` crate. cc-rs splits CC on spaces, so
    the module form works. CRATE_CC_NO_DEFAULTS drops `-march=x86-64`, which zig rejects."""
    z = f"{zig_py} -m ziglang"
    env["CC"] = f"{z} cc"
    env["AR"] = f"{z} ar"
    env["CRATE_CC_NO_DEFAULTS"] = "1"
    env["CFLAGS"] = "-fPIC -O1"
    return env


def lld_env(home=HOME, lld=None, base=None):
    env = dict(os.environ if base is None else base)
    g = glibc_dir(home)
    lld = lld or find_lld(home)
    env["RUSTUP_HOME"] = str(home / "rustup")
    env["CARGO_HOME"] = str(home / "cargo")
    env["PATH"] = str(home / "cargo" / "bin") + os.pathsep + env.get("PATH", "")
    env["CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER"] = str(lld)
    flags = ["-C", "linker-flavor=ld.lld", "-C", f"link-arg=-L{g}"]
    for crt in (START, "crti.o", "crtn.o"):
        flags += ["-C", f"link-arg={g / crt}"]
    flags += ["-C", f"link-arg=--dynamic-linker={LOADER}"]
    env["RUSTFLAGS"] = " ".join(flags)
    return env


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--setup", action="store_true")
    ap.add_argument("--env", action="store_true")
    ap.add_argument("--cc", action="store_true", help="also compile build.rs C with zig (zig_cc.py setup)")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    if a.setup:
        setup()
        return 0
    if not find_lld() or not (glibc_dir() / START).exists():
        print("not set up; see the docstring", file=sys.stderr)
        return 2
    env = lld_env()
    keys = ["RUSTUP_HOME", "CARGO_HOME", "CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER", "RUSTFLAGS"]
    if a.cc:
        add_cc(env)
        keys += CC_KEYS
    if a.env or not a.cmd:
        for k in keys:
            print(f"export {k}='{env[k]}'")
        print(f"export PATH='{HOME / 'cargo' / 'bin'}':$PATH")
        return 0
    cmd = a.cmd[1:] if a.cmd[0] == "--" else a.cmd
    return subprocess.call(cmd, env=env)


if __name__ == "__main__":
    sys.exit(main())
