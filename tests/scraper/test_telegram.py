"""Tests for issue #76 (R-28): non-blocking Telegram collection with bounded failures. No network."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_telethon_session_files_are_gitignored():
    for path in ("x.session", "sub/x.session-journal"):
        result = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
        assert result.returncode == 0, f"{path} is not gitignored"
