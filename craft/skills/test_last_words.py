import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from last_words import handle_of, signoff_hits  # noqa: E402


def test_signoff_found():
    assert signoff_hits("Shutting down... it was a good run for a first deployment.")
    assert signoff_hits("parody bot account archived due to disinterests")
    assert signoff_hits("brok (archive)")
    assert signoff_hits("This account is archived and no longer posting.")
    assert signoff_hits("brok was retired today")


def test_not_signoff():
    assert signoff_hits("Day 22/30, still 0 euros") == []
    assert signoff_hits("OpenAI is retiring the GPT-4 model from the API") == []
    assert signoff_hits("") == []


def test_handle():
    assert handle_of("https://bsky.app/profile/brokbot.bsky.social") == "brokbot.bsky.social"
