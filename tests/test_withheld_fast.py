"""site/build.py withheld_pattern: the first-letter gate (2026-11-25) never changes what is withheld."""
import importlib.util
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("chris_site_build_wfast", REPO / "site" / "build.py")
sb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sb)


def _slow(items):
    parts = [(re.escape(n) if exact else "(?i:" + re.escape(n) + ")") for n, exact in items]
    return re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(parts) + r")(?![A-Za-z0-9])")


def _variants(names):
    for n in names:
        for v in (n, n.lower(), n.upper(), n.swapcase()):
            yield from (v, f" {v} ", f"x{v}", f"{v}x", f"({v}).", f"—{v}—", f"9{v}", f"{v}9")


def test_gate_matches_exactly_what_the_names_match(tmp_path):
    f = tmp_path / "withheld.txt"
    f.write_text("# comment\nEvolve Beauty\nEvolve\n=Kinship\nalpha co\nÉclat\n", encoding="utf-8")
    fast = sb.withheld_pattern(f)
    items = [("Evolve Beauty", False), ("Evolve", False), ("Kinship", True), ("alpha co", False), ("Éclat", False)]
    items.sort(key=lambda t: len(t[0]), reverse=True)
    slow = _slow(items)
    texts = list(_variants([n for n, _ in items])) + ["kinship is a word", "éCLAT", "Alpha Co.", "no names here"]
    for t in texts:
        assert fast.sub("#", t) == slow.sub("#", t), t
    assert fast.sub("#", "Kinship and kinship") == "# and kinship"


def test_real_list_gate_agrees_on_its_own_names():
    path = REPO / "site" / "withheld.txt"
    fast = sb.withheld_pattern(path)
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            items.append((line[1:].strip(), True) if line.startswith("=") else (line, False))
    items.sort(key=lambda t: len(t[0]), reverse=True)
    slow = _slow(items)
    assert fast.pattern != slow.pattern
    for t in _variants([n for n, _ in items]):
        assert fast.sub("#", t) == slow.sub("#", t)


def test_fold_table_covers_every_odd_ascii_match():
    """2026-12-01: the prefilter's fold table must list every non-ASCII char (?i) lets match an ASCII letter."""
    allc = "".join(chr(c) for c in range(128, 0x110000) if not 0xD800 <= c <= 0xDFFF)
    odd = set(re.findall(r"(?i)[a-z]", allc))
    table = sb._ODD_ASCII_FOLDS
    for u in odd:
        assert ord(u) in table, hex(ord(u))
        assert re.fullmatch("(?i)" + re.escape(table[ord(u)]), u), hex(ord(u))


def test_prefilter_never_skips_a_match_on_the_real_list():
    path = REPO / "site" / "withheld.txt"
    pat, needles = sb.withheld_pattern(path), sb.withheld_needles(path)
    assert needles is not None  # the real list is ASCII, so the shortcut is on
    names = list(_variants([n for n in needles]))
    odd = [n.replace("s", "ſ").replace("k", "K").replace("i", "ı") for n in needles]
    odd += [n.upper().replace("I", "İ") for n in needles]
    for t in names + odd:
        if pat.search(t):
            assert sb.may_hold_withheld(t, needles), t
    assert not sb.may_hold_withheld("nothing to see here", needles) or any(n in "nothing to see here" for n in needles)


def test_non_ascii_list_turns_the_shortcut_off(tmp_path):
    f = tmp_path / "withheld.txt"
    f.write_text("Éclat\n=Kinship\n", encoding="utf-8")
    assert sb.withheld_needles(f) is None
    assert sb.may_hold_withheld("anything", None)
    f.write_text("=Kinship\nalpha co\n", encoding="utf-8")
    assert sb.withheld_needles(f) == ["kinship", "alpha co"]


def test_redact_out_with_needles_matches_without(tmp_path):
    f = tmp_path / "withheld.txt"
    f.write_text("=Kinship\nalpha co\n", encoding="utf-8")
    pat, needles = sb.withheld_pattern(f), sb.withheld_needles(f)
    texts = ["Alpha Co. sells", "ALPHA CO", "ALPHA CO".replace("A", "A"), "kinship only", "Kinship", "plain", "ſ alpha co"]
    for mode in ("with", "without"):
        d = tmp_path / mode
        d.mkdir()
        for i, t in enumerate(texts):
            (d / f"{i}.html").write_text(t, encoding="utf-8")
        sb.redact_out(d, pat, needles if mode == "with" else None)
    for i in range(len(texts)):
        assert (tmp_path / "with" / f"{i}.html").read_text() == (tmp_path / "without" / f"{i}.html").read_text()


def test_parallel_passes_match_serial(tmp_path, monkeypatch):
    """2026-12-09: the whole-site passes run in forked workers past 200 files. Same bytes as one process."""
    f = tmp_path / "withheld.txt"
    f.write_text("=Kinship\nalpha co\n", encoding="utf-8")
    pat, needles = sb.withheld_pattern(f), sb.withheld_needles(f)
    texts = ["Alpha Co. sells", "Kinship", "plain", "On 13 Sep 2026 at 5:01 AM +0700, x wrote:", "kinship", "ſ ALPHA CO"]
    dirs = {}
    for mode in ("parallel", "serial"):
        d = tmp_path / mode
        (d / "sub").mkdir(parents=True)
        for i in range(300):
            (d / ("sub" if i % 2 else ".") / f"{i}.html").write_text(texts[i % len(texts)] + f" #{i}", encoding="utf-8")
        dirs[mode] = d
    n_par = (sb.redact_out(dirs["parallel"], pat, needles), sb.strip_quote_offsets(dirs["parallel"]))
    monkeypatch.setattr("os.cpu_count", lambda: 1)  # forces the serial branch
    n_ser = (sb.redact_out(dirs["serial"], pat, needles), sb.strip_quote_offsets(dirs["serial"]))
    assert n_par == n_ser == (150, 50)
    for p in dirs["serial"].rglob("*.html"):
        assert p.read_bytes() == (dirs["parallel"] / p.relative_to(dirs["serial"])).read_bytes()
    assert "[withheld]" in (dirs["parallel"] / "0.html").read_text() or sb.WITHHELD_MARK in (dirs["parallel"] / "0.html").read_text()
    assert "+0700" not in (dirs["parallel"] / "sub" / "3.html").read_text()
