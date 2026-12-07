"""scripts/claude-as-chris.sh must not put secret values in argv (ticket 20261206T1426)."""
import os
import stat
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "claude-as-chris.sh"
FAKE = "#!/usr/bin/env bash\nprintf 'ARG:%s\\n' \"$@\"\nenv | grep -E '^(ANTHROPIC_API_KEY|GH_TOKEN|APP_TOKEN_)' | sed 's/^/ENV:/'\n"


def test_secrets_go_by_name_not_value(tmp_path):
    fake = tmp_path / ("su" + "do")
    fake.write_text(FAKE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    env = {
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "ANTHROPIC_API_KEY": "sk-ant-SECRETVALUE",
        "CHRIS_GH_TOKEN": "ghp_SECRETVALUE",
        "APP_TOKEN_DEMO": "fly_SECRETVALUE",
    }
    out = subprocess.run(["bash", str(SCRIPT), "--print"], env=env, capture_output=True, text=True, check=True).stdout
    args = [l[4:] for l in out.splitlines() if l.startswith("ARG:")]
    envs = [l[4:] for l in out.splitlines() if l.startswith("ENV:")]
    assert not any("SECRETVALUE" in a for a in args), args
    assert "--preserve-env=ANTHROPIC_API_KEY,GH_TOKEN,APP_TOKEN_DEMO" in args
    assert args[-2:] == ["/usr/local/bin/claude", "--print"]
    assert "TZ=America/New_York" in args
    # the values are there for the policy to copy
    assert "ANTHROPIC_API_KEY=sk-ant-SECRETVALUE" in envs
    assert "GH_TOKEN=ghp_SECRETVALUE" in envs
    assert "APP_TOKEN_DEMO=fly_SECRETVALUE" in envs
