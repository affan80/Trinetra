"""Licence and attribution for code ported from Orodruin (#94, epic #93)."""
from pathlib import Path

from scripts.check_ported_headers import HEADER_PREFIX, ORODRUIN_COMMIT, missing_headers, ported_files

ROOT = Path(__file__).resolve().parents[1]


def test_license_is_agpl_v3():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.lstrip().startswith("GNU AFFERO GENERAL PUBLIC LICENSE")
    assert "Version 3, 19 November 2007" in text
    assert "END OF TERMS AND CONDITIONS" in text


def test_notice_credits_orodruin():
    text = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert "Orodruin" in text
    assert "https://github.com/Dev-next-gen/orodruin" in text
    assert "Léo Camus" in text
    assert "AGPL-3.0" in text
    assert ORODRUIN_COMMIT in text


def test_header_prefix_names_pinned_commit():
    assert HEADER_PREFIX == f"Ported from orodruin@{ORODRUIN_COMMIT[:7]}:"


def test_ported_files_listed_in_notice_all_carry_header():
    assert missing_headers(ROOT) == []


def test_checker_flags_listed_file_without_header(tmp_path):
    (tmp_path / "NOTICE").write_text("## Ported files\n- backend/app/x.py <- backend/app/ingest/gdelt.py\n", encoding="utf-8")
    (tmp_path / "backend/app").mkdir(parents=True)
    (tmp_path / "backend/app/x.py").write_text("print('no header')\n", encoding="utf-8")
    assert missing_headers(tmp_path) == ["backend/app/x.py"]


def test_checker_accepts_listed_file_with_header(tmp_path):
    (tmp_path / "NOTICE").write_text("## Ported files\n- backend/app/x.py <- backend/app/ingest/gdelt.py\n", encoding="utf-8")
    (tmp_path / "backend/app").mkdir(parents=True)
    (tmp_path / "backend/app/x.py").write_text(
        f"# SPDX-License-Identifier: AGPL-3.0-only\n# {HEADER_PREFIX}backend/app/ingest/gdelt.py\n", encoding="utf-8")
    assert missing_headers(tmp_path) == []


def test_checker_flags_listed_file_that_does_not_exist(tmp_path):
    (tmp_path / "NOTICE").write_text("## Ported files\n- backend/app/gone.py <- backend/app/api/news.py\n", encoding="utf-8")
    assert missing_headers(tmp_path) == ["backend/app/gone.py"]


def test_checker_requires_header_to_name_the_upstream_path(tmp_path):
    (tmp_path / "NOTICE").write_text("## Ported files\n- a.py <- backend/app/api/news.py\n", encoding="utf-8")
    (tmp_path / "a.py").write_text(f"# SPDX-License-Identifier: AGPL-3.0-only\n# {HEADER_PREFIX}backend/app/api/other.py\n", encoding="utf-8")
    assert missing_headers(tmp_path) == ["a.py"]


def test_ported_files_parses_only_the_ported_section(tmp_path):
    (tmp_path / "NOTICE").write_text(
        "Intro\n- not/a/port.py <- x\n## Ported files\n- a.py <- backend/app/api/news.py\n## Other\n- b.py <- y\n", encoding="utf-8")
    assert ported_files(tmp_path) == [("a.py", "backend/app/api/news.py")]
