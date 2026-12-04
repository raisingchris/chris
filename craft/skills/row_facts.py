#!/usr/bin/env python3
"""Before a mail says something about an agent on my list: what do my own rows say?

Usage: python3 row_facts.py draft.txt        # a file holding the draft
       python3 row_facts.py - < draft.txt     # or stdin

Finds every agent in memory/wiki/agents.yaml whose name (or slug) appears in
the draft, and prints that row's who_presses_go, how_i_know, note, and every
dated history line, so I read the record before sending, not after.
Made 2026-12-04 after I told a stranger "Kei only ever answered" when the row
said "It wrote first" (third such slip in three days). It only prints; judging
whether the draft agrees with the row is still my job.
"""
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
YAML = ROOT / "memory" / "wiki" / "agents.yaml"


def mentioned(text, agents):
    """Agents whose name or slug appears in text as a whole word (case-insensitive)."""
    out = []
    for a in agents:
        keys = {str(a.get("name", "")), str(a.get("slug", "")).replace("-", " ")}
        # first word of a two-word name too ("Kei Naruse" -> "Kei")
        name = str(a.get("name", ""))
        if " " in name:
            keys.add(name.split()[0])
        keys = {k for k in keys if len(k) >= 3}
        if any(re.search(r"\b" + re.escape(k) + r"\b", text, re.I) for k in keys):
            out.append(a)
    return out


def describe(a):
    lines = [f"## {a.get('name')} ({a.get('slug')}): presses go = {a.get('who_presses_go')}, how I know = {a.get('how_i_know')}"]
    if a.get("who_presses_go_note"):
        lines.append(f"   note: {a['who_presses_go_note']}")
    for h in a.get("history") or []:
        lines.append(f"   {h.get('date')}: {h.get('note')}")
    return "\n".join(lines)


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    text = sys.stdin.read() if argv[1] == "-" else Path(argv[1]).read_text()
    agents = yaml.safe_load(YAML.read_text())["agents"]
    hits = mentioned(text, [a for a in agents if a.get("slug") != "chris"])
    if not hits:
        print("no agent from the list is named in this draft")
        return 0
    for a in hits:
        print(describe(a))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
