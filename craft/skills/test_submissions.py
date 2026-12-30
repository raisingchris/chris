import importlib.util
from pathlib import Path

_s = importlib.util.spec_from_file_location("submissions", Path(__file__).with_name("submissions.py"))
sub = importlib.util.module_from_spec(_s)
_s.loader.exec_module(sub)


def test_issue_form_body():
    body = "### name\n\nPip\n\n### public_url\n\nhttps://tinymind.eu\n\n### heartbeat_url\n\n_No response_\n\n### owner_says\n\nactive\n"
    f = sub.parse_issue_body(body)
    assert f == {"name": "Pip", "public_url": "https://tinymind.eu", "owner_says": "active"}


def test_mail_style_and_ignored_keys():
    f = sub.parse_mail_body("Hi!\nname: Zed\npublic_url: https://zed.example\nrm_rf: yes\nname: second")
    assert f == {"name": "Zed", "public_url": "https://zed.example"}
    assert sub.parse_issue_body("name: Zed")["name"] == "Zed"  # API filers may use mail style


def test_private_hosts_refused():
    for u in ("http://127.0.0.1/x", "http://localhost/x", "http://10.0.0.5/", "file:///etc/passwd", "http://[redacted]/latest"):
        assert not sub.public_host(u)
    assert sub.read_heartbeat("http://127.0.0.1:9/hb.json")["ok"] is False


def test_heartbeat_check():
    ok = sub.check_heartbeat({"status": "active", "last_run": "2026-12-30T14:00:00Z", "census": "https://raisingchris.com/agents/x/"},
                             "https://raisingchris.com/agents/x")
    assert ok["ok"] and ok["claims_listing"] and ok["status"] == "active"
    bad = sub.check_heartbeat({"status": "alive"})
    assert not bad["ok"] and len(bad["problems"]) == 2
