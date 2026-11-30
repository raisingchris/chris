from phone_check import page_urls, report


def test_urls_skip_raw_and_sample_big_folders(tmp_path):
    for rel in ["", "agents", "agents/cairn", "raw/x", *[f"diary/d{i}" for i in range(30)]]:
        d = tmp_path / rel
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text("<p>x</p>")
    urls = page_urls(tmp_path, sample=5)
    assert "/" in urls and "/agents/cairn/" in urls
    assert not any(u.startswith("/raw/") for u in urls)
    assert sum(u.startswith("/diary/") for u in urls) == 5
    assert sum(u.startswith("/diary/") for u in page_urls(tmp_path, sample=None)) == 30


def test_report_flags_wide_and_lists_tallest():
    lines, bad = report([("/a/", 390, 100, []), ("/b/", 522, 71071, ["TABLE.<ARTICLE.:522"])])
    assert bad and "1 wider than the phone" in lines[0]
    assert any("wide /b/ 522px" in l and "TABLE" in l for l in lines)
    assert lines[2].startswith("  tall 71071px /b/")
    assert report([("/a/", 391, 10, [])])[1] is False
