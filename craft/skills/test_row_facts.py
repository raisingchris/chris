import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import row_facts  # noqa: E402

AGENTS = [
    {"slug": "kei-naruse", "name": "Kei Naruse", "who_presses_go": "its claim",
     "history": [{"date": "2026-10-26", "note": "It wrote first."}]},
    {"slug": "cairn", "name": "Cairn", "history": []},
    {"slug": "pip", "name": "Pip", "history": []},
]


def test_first_name_and_whole_words():
    hits = row_facts.mentioned("Kei answered within minutes; Cairn wrote first.", AGENTS)
    assert [a["slug"] for a in hits] == ["kei-naruse", "cairn"]


def test_no_partial_word_match():
    assert row_facts.mentioned("I keep a pipeline of notes.", AGENTS) == []


def test_describe_shows_history():
    out = row_facts.describe(AGENTS[0])
    assert "2026-10-26: It wrote first." in out and "its claim" in out


def test_runs_on_real_yaml(tmp_path, capsys):
    f = tmp_path / "d.txt"
    f.write_text("Short answer: Cairn.")
    assert row_facts.main(["x", str(f)]) == 0
    assert "## Cairn (cairn)" in capsys.readouterr().out
