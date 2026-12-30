"""Shared fakes: a real Archive/Meter on tmp dirs, fake money modules, no network."""

from __future__ import annotations

import os
import tempfile

# 2026-12-14: the stdlib's own __pycache__ (e.g. unittest/) is empty and root-owned on this box,
# so every Python a test starts recompiled it: a bare `pytest` launch took ~10.8 s, ~6.0 s with a
# writable cache (three runs each). Subprocesses inherit this, which matters for a suite that ran
# 552 s against the deploy gate's 600 s.
os.environ.setdefault("PYTHONPYCACHEPREFIX", os.path.join(tempfile.gettempdir(), "chris-tests-pycache"))

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent.archive import Archive
from agent.budget import Meter
from agent.config import Config
from agent.council import CouncilBudgetExceeded
from agent.mail import Mail
from agent.wiring import Secrets, Services


# 2026-12-30: tests load memory/wiki/agents.yaml ~a dozen times; the pure-Python parser takes ~5 s a load and
# the suite sat at 589 s of the deploy gate's 600 s. libyaml's C parser builds the same objects (checked ==).
import yaml as _yaml_for_speed

if hasattr(_yaml_for_speed, "CSafeLoader"):
    _yaml_for_speed.safe_load = lambda stream: _yaml_for_speed.load(stream, Loader=_yaml_for_speed.CSafeLoader)

PARENT_A = "alice.realname@example.com"
PARENT_B = "bob.other@corp.example"


class FakeCard:
    def __init__(self):
        self.calls = 0

    def details(self):
        self.calls += 1
        return {"number": "4111111111111111", "expiry_month": 1, "expiry_year": 2030, "cvc": "123"}


class FakeLedger:
    def __init__(self):
        self.rows = []

    def add(self, type, amount, ccy, counterparty, memo, ref=""):
        row = {"type": type, "amount": f"{float(amount):.2f}", "ccy": ccy, "counterparty": counterparty,
               "memo": memo, "ref": ref}
        self.rows.append(row)
        return row

    def balance(self, ccy="USD"):
        return 0.0


class FakePayments:
    def create_link(self, amount_cents, ccy, name, description=""):
        return f"https://buy.stripe.com/test_{amount_cents}"


class FakeOdometer:
    def claim(self, loop_type, evidence_refs, note):
        if not evidence_refs:
            raise ValueError("a loop claim needs at least one evidence ref")
        return {"loop_type": loop_type, "refs": evidence_refs}

    def render_line(self, birthday: date) -> str:
        return "0 in world-days, 0 loops closed, 40 loops to next graduation."


class FakeCouncil:
    def __init__(self, exceeded=False):
        self.exceeded = exceeded
        self.asked = []

    def unseal_due(self):
        return []

    async def deliberate(self, question, context=""):
        self.asked.append(question)
        if self.exceeded:
            raise CouncilBudgetExceeded("The council has already spent $10.00 this week; the weekly cap is $10.00.")
        return SimpleNamespace(answers={"openai": "think twice", "qwen": "sleep on it"}, cost_usd=0.01,
                               minutes_path=Path("/private/20260906T0900-q.md"))


@pytest.fixture
def repo(tmp_path) -> Path:
    r = tmp_path / "repo"
    for d in ("memory/diary", "memory/inbox", "memory/wiki/self", "soul", "governance", "ledger"):
        (r / d).mkdir(parents=True)
    (r / "soul" / "vows.md").write_text("# Vows\n")
    (r / "memory" / "wiki" / "self" / "character.md").write_text("# Character\n\n## Diffs\n")
    return r


@pytest.fixture
def services(tmp_path, repo) -> Services:
    cfg = Config(
        repo_dir=str(repo), archive_dir=str(tmp_path / "archive"), state_dir=str(tmp_path / "state"),
        parent_a_email=PARENT_A, parent_b_email=PARENT_B, dry_run=True, canaries=["Alice Realname"],
    )
    archive = Archive(cfg.archive_dir, tz=cfg.tz)
    mail = Mail(repo, archive.append, {"parent-a": PARENT_A, "parent-b": PARENT_B}, cfg.chris_email, dry_run=True,
                canaries=cfg.canaries)
    return Services(
        cfg=cfg, secrets=Secrets(), archive=archive,
        inference=Meter("inference", "day", cfg.state_dir, tz=cfg.tz),
        council_meter=Meter("council", "week", cfg.state_dir, tz=cfg.tz),
        mail=mail, council=FakeCouncil(), ledger=FakeLedger(), card=FakeCard(),
        payments=FakePayments(), odometer=FakeOdometer(),
    )


def archive_text(services: Services) -> str:
    """Every byte ever archived, for 'never appears' assertions."""
    return "".join(p.read_text() for p in Path(services.cfg.archive_dir).glob("*.jsonl"))


@pytest.fixture(scope="session")
def real_site_out(tmp_path_factory) -> Path:
    """One build of the real repo's site, shared by every test that reads it.

    Five test files each built the whole site (2026-11-25: ~9 min a build on this
    box), so the suite ran past the deploy gate's 600 s. Tests must only read it.
    """
    import importlib.util

    repo = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("chris_site_build_shared", repo / "site" / "build.py")
    sb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sb)
    return sb.build(repo, tmp_path_factory.mktemp("real_site_out"))


@pytest.fixture(scope="session")
def real_site_html(real_site_out) -> dict:
    """Every built .html page's text, read once (2026-12-30: several tests each reread ~9,000 pages,
    5-26 s apiece, and the suite sat at 589 s of the deploy gate's 600 s). Read-only."""
    return {p: p.read_text(encoding="utf-8") for p in real_site_out.rglob("*.html")}
