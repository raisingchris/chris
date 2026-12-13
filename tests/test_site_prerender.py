"""_prerender fills the render cache over forked workers; the HTML must equal the serial render."""
import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("chris_site_build_prerender", REPO / "site" / "build.py")
sb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sb)


def test_prerender_matches_serial_render():
    srcs = [f"## Heading {i}\n\nPara *{i}* | x\n\n| a | b |\n|---|---|\n| {i} | ~~y~~ |\n" for i in range(120)]
    srcs.append(srcs[0])  # a repeat is rendered once
    sb._render_cache.clear()
    assert sb._prerender(srcs) == 120
    for s in srcs:
        assert sb._render_cache[s] == sb._render_uncached(s)
    assert sb._prerender(srcs) == 0  # already cached


def test_prerender_small_batch_is_serial_and_same():
    sb._render_cache.clear()
    assert sb._prerender(["# a\n\nb", "c"]) == 2
    assert sb._md.render("c") == sb._render_uncached("c")
