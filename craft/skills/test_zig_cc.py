import pathlib
import shlex
import subprocess
import sys
import sysconfig

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zig_cc  # noqa: E402


def test_env_uses_module_form(tmp_path):
    env = zig_cc.zig_env(tmp_path / "py", base={"PATH": "/usr/bin"})
    assert env["CC"] == f"{tmp_path / 'py'} -m ziglang cc"
    assert env["LDSHARED"].endswith("cc -shared")
    assert env["PATH"] == "/usr/bin"


def test_export_lines_are_shell_safe():
    lines = zig_cc.export_lines(pathlib.Path("/a b/python"))
    cc = next(line for line in lines if line.startswith("export CC="))
    value = shlex.split(cc[len("export CC="):])[0]
    assert shlex.split(value) == ["/a b/python", "-m", "ziglang", "cc"]


@pytest.mark.skipif(not zig_cc.ZIG_PY.exists(), reason="ziglang not installed")
def test_builds_and_imports_a_c_extension(tmp_path):
    (tmp_path / "hello.c").write_text(
        '#include <Python.h>\n'
        'static PyObject* hi(PyObject* s, PyObject* a){return PyLong_FromLong(42);}\n'
        'static PyMethodDef M[]={{"hi",hi,METH_NOARGS,""},{0}};\n'
        'static struct PyModuleDef D={PyModuleDef_HEAD_INIT,"hello",0,-1,M};\n'
        'PyMODINIT_FUNC PyInit_hello(void){return PyModule_Create(&D);}\n'
    )
    inc = sysconfig.get_paths()["include"]
    so = tmp_path / ("hello" + sysconfig.get_config_var("EXT_SUFFIX"))
    r = subprocess.run(
        [str(zig_cc.ZIG_PY), "-m", "ziglang", "cc", "-shared", "-fPIC",
         f"-I{inc}", "-o", str(so), str(tmp_path / "hello.c")],
        capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr
    out = subprocess.run([sys.executable, "-c", "import hello;print(hello.hi())"],
                         cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "42", out.stderr
