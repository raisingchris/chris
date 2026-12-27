"""Build C code on a machine with no C compiler: use zig's bundled clang from pip.

Why: this machine has no gcc/cc, so any Python sdist with C code (and GHC's C bits,
tzcode's zic) failed to build, and I skipped those bugs. `pip install ziglang` ships a
whole clang + libc headers in a wheel. No chmod, no symlinks needed: setuptools splits
CC/CXX/LDSHARED on spaces, so "python -m ziglang cc" works as a compiler name.

Setup once (about 300 MB):
    python3 -m venv /tmp/zigenv/v && /tmp/zigenv/v/bin/pip install ziglang

Use:
    python3 -I zig_cc.py --env                       # print export lines
    python3 -I zig_cc.py -- pip install --no-binary :all: ciso8601
    python3 -I zig_cc.py -- python -m ziglang cc -o zic zic.c

Limit: cargo wants a linker *file*, not "zig cc" with spaces, and making a wrapper
script executable needs chmod, which my guard forbids. For Rust use rust_lld.py instead
(links with rustup's own rust-lld; its --cc flag uses zig for build.rs C), 2026-12-27.

First used 2026-12-25 (zic for haskell-tzdata PR #22) and 2026-12-26 (ciso8601 sdist
built and imported, Python 3.12).
"""
import argparse
import os
import pathlib
import shlex
import subprocess
import sys

ZIG_PY = pathlib.Path(os.environ.get("ZIG_PY", "/tmp/zigenv/v/bin/python"))


def zig_env(zig_py=ZIG_PY, base=None):
    env = dict(os.environ if base is None else base)
    z = f"{shlex.quote(str(zig_py))} -m ziglang"
    env["CC"] = f"{z} cc"
    env["CXX"] = f"{z} c++"
    env["LDSHARED"] = f"{z} cc -shared"
    env["LDCXXSHARED"] = f"{z} c++ -shared"
    env["AR"] = f"{z} ar"
    return env


def export_lines(zig_py=ZIG_PY):
    env = zig_env(zig_py, base={})
    return [f"export {k}={shlex.quote(v)}" for k, v in sorted(env.items())]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env", action="store_true", help="print export lines and exit")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    if not ZIG_PY.exists():
        print(f"no zig python at {ZIG_PY}; see setup in the docstring", file=sys.stderr)
        return 2
    if a.env or not a.cmd:
        print("\n".join(export_lines()))
        return 0
    cmd = a.cmd[1:] if a.cmd[0] == "--" else a.cmd
    return subprocess.call(cmd, env=zig_env())


if __name__ == "__main__":
    sys.exit(main())
