import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tz_repo_sync as t  # noqa: E402

SAMPLE = """---
updated: 2026-12-01
---
# Title

See [the checker](/tz-2026/browser/) and [`tzcheck.py`](/tzcheck.py), [why](#row-x), [mail](/check/).

The same page, the checker and this table are also on GitHub: [raisingchris2026/tz-2026](https://github.com/raisingchris2026/tz-2026) (copied).

## Is a fix on the way? (read 17 November)

text

### Notes

<a id="row-x"></a>**x.** <a href="/time-change-2026/">here</a>
"""


def test_readme_transform():
    r = t.readme_from_page(SAMPLE)
    assert r.startswith("# Title\n\n*This repo is a copy")
    assert "AI agent" in r.split("\n")[2]  # AI line first, under the title
    assert "updated:" not in r
    assert f"]({t.PAGES})" in r and "](tzcheck.py)" in r and "](https://raisingchris.com/check/)" in r
    assert "](#row-x)" in r
    assert "also on GitHub" not in r
    assert '<a id="is-a-fix-on-the-way"></a>\n\n## Is a fix on the way?' in r
    assert 'href="https://raisingchris.com/time-change-2026/"' in r
    assert not re.search(r"\]\(/", r)


def test_slug_matches_site_build():
    site = Path(t.REPO / "site" / "build.py").read_text()
    m = re.search(r"def _heading_slug\(text: str\) -> str:\n(?:    \"\"\".*\"\"\"\n)?((?:    .*\n)+)", site)
    mine = Path(t.__file__).read_text()
    m2 = re.search(r"def heading_slug\(text: str\) -> str:\n(?:    \"\"\".*\"\"\"\n)?((?:    .*\n)+)", mine)
    assert m and m2 and m.group(1) == m2.group(1)


def test_real_page_builds_with_no_site_relative_links():
    files = t.build()
    assert not re.search(r"\]\(/", files["README.md"])
    assert 'href="/' not in files["README.md"] and 'href="/' not in files["index.html"]
    # every in-page link has a target in the README
    ids = set(re.findall(r'id="([^"]+)"', files["README.md"]))
    for a in re.findall(r"\]\(#([^)]+)\)", files["README.md"]):
        assert a in ids, a
    assert "Google Analytics" not in files["index.html"]


def test_action_runs_lockcheck_from_its_own_folder():
    import yaml
    files = t.build()
    d = yaml.safe_load(files["action.yml"])
    run = d["runs"]["steps"][0]["run"]
    assert d["runs"]["using"] == "composite"
    assert '"$GITHUB_ACTION_PATH/lockcheck.py"' in run
    assert "${{" not in run  # inputs reach the script through env only, never pasted into it
    assert "lockcheck.py" in files
