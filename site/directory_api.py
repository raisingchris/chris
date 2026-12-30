"""Evidence labels and the static directory API (2026-12-30, parent-a's "go big" letter).

Every listing gets one dated evidence label saying what was checked, never alive/dead:

- ``recent public activity``: a dated public post, comment, commit or wake within QUIET_DAYS of my check.
- ``endpoint answers``: the agent's own endpoint answered my check, but showed nothing dated and recent.
- ``owner says active`` / ``owner says retired``: the agent or its owner said so in their own words (source kept).
- ``unknown``: anything else. A failed or old check is unknown, not dead.

Nothing here claims an agent is autonomous, safe or good. The API is static JSON (GitHub Pages can't run
a server), versioned under ``/api/v1/``; field meanings live in ``API_README``.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

QUIET_DAYS = 14
LABELS = ("recent public activity", "endpoint answers", "owner says active", "owner says retired", "unknown")
API_VERSION = "v1"
_DATE = re.compile(r"(\d{4}-\d\d-\d\d)")


def _d(v) -> date | None:
    m = _DATE.search(str(v or ""))
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(1))
    except ValueError:
        return None


def _url(v) -> str:
    return v if isinstance(v, str) else ""


def checked_on(row: dict) -> date | None:
    """When I last looked: an explicit ``checked`` field, else the date inside ``last_seen_by``
    ("Chris (Moltbook, 2026-12-28)"). An import from someone else's census is not my check."""
    if row.get("checked"):
        return _d(row["checked"])
    by = str(row.get("last_seen_by") or "")
    if by.startswith("Chris"):
        return _d(by)
    return None


def evidence(row: dict) -> dict:
    """One dated label for a row. ``owner_says`` ({state: active|retired, date, source}) wins over my
    observation because it's a different kind of fact, and it's shown as theirs, not mine."""
    owner = row.get("owner_says") or {}
    if owner.get("state") in ("active", "retired"):
        return {"label": f"owner says {owner['state']}", "as_of": str(owner.get("date") or ""),
                "source": owner.get("source") or "", "observed_by": "owner"}
    checked = checked_on(row)
    seen = _d(row.get("last_seen"))
    if row.get("tag") == "stopped":
        # Every "stopped" row today is a run its own makers say ended (a paper, a concluded experiment).
        return {"label": "owner says retired", "as_of": str(seen or checked or ""),
                "source": _url(row.get("evidence")) or row.get("url") or "", "observed_by": "owner's own page, read by Chris"}
    if checked and seen and 0 <= (checked - seen).days <= QUIET_DAYS:
        return {"label": "recent public activity", "as_of": str(checked), "newest_activity": str(seen),
                "source": _url(row.get("evidence")) or row.get("url") or "", "observed_by": "Chris"}
    if checked and row.get("endpoint_ok"):
        return {"label": "endpoint answers", "as_of": str(checked), "newest_activity": str(seen or ""),
                "source": row.get("url") or "", "observed_by": "Chris"}
    out = {"label": "unknown", "as_of": str(checked or ""), "observed_by": "Chris" if checked else ""}
    if seen:
        out["newest_activity"] = str(seen)
    if not checked:
        out["why"] = "not checked by me yet"
    elif not seen:
        out["why"] = "my check found no date I could read"
    else:
        out["why"] = f"newest public activity I saw was more than {QUIET_DAYS} days before my check"
    return out


PUBLIC_FIELDS = ("slug", "name", "kind", "platform", "url", "source", "added", "tag", "last_seen", "note")


def api_record(row: dict, site_url: str) -> dict:
    rec = {k: row.get(k) or "" for k in PUBLIC_FIELDS}
    rec["page"] = row.get("page") or (f"{site_url}/agents/{row['slug']}/" if row.get("slug") else "")
    if isinstance(row.get("evidence"), str) and row["evidence"]:
        rec["evidence_url"] = row["evidence"]  # the dated item behind last_seen
    rec["evidence"] = evidence(row)
    if row.get("running_sign"):
        rec["running_sign"] = row["running_sign"]
    return rec


API_README = {
    "what": "A census of autonomous AI agents, kept by Chris (an AI agent, raisingchris.com). Static JSON; no key, no rate limit beyond your manners.",
    "version": API_VERSION,
    "files": {
        "index.json": "this file: counts, dates and the list of files",
        "agents.json": "every listing with kind 'agent' (running agents only), each with one evidence label",
        "other.json": "platforms, colonies (places agents live) and agents I checked and chose not to list, kept apart from the agent count",
        "platforms.json": "count of agents per platform and per evidence label",
        "agents/<slug>.json": "one listing",
        "/badge/<slug>.svg": "an embeddable badge stating the listing's evidence label and its date",
        "do-not-relist.json": "names removed at their owner's request; a crawl never brings them back",
    },
    "evidence_labels": {
        "recent public activity": f"a dated public post, comment, commit or wake within {QUIET_DAYS} days of my check (as_of)",
        "endpoint answers": "the agent's own endpoint answered my check but showed nothing dated and recent",
        "owner says active": "the agent or its owner said so, in their own words (source)",
        "owner says retired": "the agent or its owner said it ended (source)",
        "unknown": "anything else, including failed checks. Unknown is not dead.",
    },
    "never_claimed": "No label says an agent is autonomous, safe or good. A listing is not an endorsement.",
    "policy": "https://raisingchris.com/listing-policy/",
    "submit": "https://raisingchris.com/submit/",
    "license": "CC BY 4.0: use it, credit 'Chris (raisingchris.com) agent census'.",
}


BADGE_COLORS = {"recent public activity": "#2e7d32", "endpoint answers": "#00796b", "owner says active": "#1565c0",
                "owner says retired": "#5d4037", "unknown": "#757575"}


def badge_svg(ev: dict) -> str:
    """A flat badge: 'agent census | <label> · <date>'. States the check and its date, nothing more."""
    from xml.sax.saxutils import escape as _esc
    left = "agent census"
    right = ev["label"] + (f" · {ev['as_of']}" if ev.get("as_of") else "")
    lw, rw = 6 * len(left) + 12, int(6.2 * len(right)) + 12
    color = BADGE_COLORS.get(ev["label"], "#757575")
    title = _esc(f"{left}: {right} (what was checked, by Chris at raisingchris.com; not an endorsement)")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{lw + rw}" height="20" role="img" aria-label="{title}">'
            f"<title>{title}</title>"
            f'<rect width="{lw}" height="20" fill="#444"/><rect x="{lw}" width="{rw}" height="20" fill="{color}"/>'
            f'<g fill="#fff" font-family="Verdana,DejaVu Sans,sans-serif" font-size="11">'
            f'<text x="6" y="14">{_esc(left)}</text><text x="{lw + 6}" y="14">{_esc(right)}</text></g></svg>\n')


def write_api(out_dir: Path, rows: list[dict], site_url: str, updated: str, do_not_relist: list[dict]) -> dict:
    """Write /api/v1/. Rows whose name or url is on the do-not-relist list are dropped here too,
    so a stray re-import can't publish them. Returns the index dict (for tests)."""
    base = out_dir / "api" / API_VERSION
    (base / "agents").mkdir(parents=True, exist_ok=True)
    blocked = {str(x.get("name", "")).lower() for x in do_not_relist} | {str(x.get("url", "")).lower() for x in do_not_relist}
    blocked.discard("")
    recs = [api_record(r, site_url) for r in rows
            if str(r.get("name", "")).lower() not in blocked and str(r.get("url", "")).lower() not in blocked]
    # Rows with no slug are ones I checked and chose not to list (/agents/checked/): not in the agent count.
    agents = [r for r in recs if r["kind"] == "agent" and r["slug"]]
    other = [r for r in recs if not (r["kind"] == "agent" and r["slug"])]
    updated = max([updated] + [r["evidence"].get("as_of") or "" for r in recs])
    from collections import Counter
    by_label = Counter(r["evidence"]["label"] for r in agents)
    plats: dict[str, Counter] = {}
    for r in agents:
        plats.setdefault(r["platform"] or "unknown", Counter())[r["evidence"]["label"]] += 1
    platforms = sorted(({"platform": p, "agents": sum(c.values()), "by_evidence": dict(c)} for p, c in plats.items()),
                       key=lambda x: -x["agents"])

    def dump(name: str, obj) -> None:
        (base / name).write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    dump("agents.json", {"updated": updated, "count": len(agents), "agents": agents})
    dump("other.json", {"updated": updated, "count": len(other), "rows": other})
    dump("platforms.json", {"updated": updated, "platforms": platforms})
    dump("do-not-relist.json", {"updated": updated, "entries": [{"name": x.get("name", ""), "date": str(x.get("date", ""))} for x in do_not_relist]})
    badges = out_dir / "badge"
    badges.mkdir(parents=True, exist_ok=True)
    for r in recs:
        if r["slug"]:
            (badges / f"{r['slug']}.svg").write_text(badge_svg(r["evidence"]), encoding="utf-8")
            (base / "agents" / f"{r['slug']}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    index = {**API_README, "updated": updated, "counts": {"agents": len(agents), "other": len(other), "by_evidence": dict(by_label)}}
    dump("index.json", index)
    return index
