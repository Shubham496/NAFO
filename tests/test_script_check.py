"""Unit tests for Task 14.3: ``python -m src.patch_helper script check``."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from src.patch_helper import main as patch_main
from src.schemas import (
    EpisodeScript,
    ScriptBeat,
    StoriesBundle,
    StoryItem,
    StorySourceRef,
)
from src.script_check import check_script_package, format_script_check


def _write_episode(
    ep_dir: Path,
    *,
    beat_narration: str = "RBI ne 1200 crore rupaye ka naya fund announce kiya hai.",
    on_screen_text: str = "RBI Announces Rs 1,200 Crore Fund",
    english_text: str = "RBI launched a 1,200 crore fund with 999 crore unverified.",
    stat_value: str | None = "1,200 Cr",
    source_full_text: str = (
        "The Reserve Bank of India approved a 1,200 crore liquidity fund on Friday."
    ),
) -> None:
    ep_dir.mkdir(parents=True, exist_ok=True)
    bundle = StoriesBundle(
        run_date=date(2027, 1, 1),
        cutoff_utc=datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc),
        stories=[
            StoryItem(
                id="s1_rbi",
                title="RBI liquidity fund",
                summary_text=source_full_text,
                source_name="The Hindu",
                url="https://example.com/rbi",
                published_at=datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc),
            )
        ],
    )
    script = EpisodeScript(
        run_date=date(2027, 1, 1),
        approved=False,
        language_mode="hinglish_audio_en_text",
        episode_title="Test Script Check",
        stories_used=[
            StorySourceRef(
                story_id="s1_rbi",
                title="RBI liquidity fund",
                source_name="The Hindu",
                url="https://example.com/rbi",
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                story_id="s1_rbi",
                section="story",
                chapter_title="RBI Fund",
                narration=beat_narration,
                on_screen_text=on_screen_text,
                english_text=english_text,
                visual_type="stat_card" if stat_value else "stock_photo",
                visual_query="Reserve Bank of India Mumbai",
                stat_value=stat_value,
                stat_label="Liquidity Fund" if stat_value else None,
                on_screen_source="Source: The Hindu",
                source_url="https://example.com/rbi",
            )
        ],
    )
    (ep_dir / "stories.json").write_text(bundle.model_dump_json(), encoding="utf-8")
    (ep_dir / "script.json").write_text(script.model_dump_json(), encoding="utf-8")


def test_script_check_pairs_numbers_and_flags_unverified(tmp_path: Path) -> None:
    ep_dir = tmp_path / "ep"
    _write_episode(ep_dir)

    report = check_script_package(ep_dir)
    assert report["passed"] is True
    assert report["grounding_errors"] == []
    assert report["hinglish_errors"] == []
    assert report["devanagari_on_screen"] == []
    matched_claims = [m["claim"] for m in report["matched_claims"]]
    assert any("1200" in c or "1,200" in c for c in matched_claims)
    unverified_claims = [u["claim"] for u in report["unverified_numbers"]]
    assert any("999" in c for c in unverified_claims)

    md = format_script_check(report)
    assert "PASS" in md
    assert "999" in md
    assert "Reserve Bank of India approved" in md


def test_script_check_catches_hinglish_devanagari_and_hook(tmp_path: Path) -> None:
    ep_dir = tmp_path / "ep_bad"
    _write_episode(
        ep_dir,
        beat_narration="This is purely English narration without Hindi markers.",
        on_screen_text=(
            "आरबीआई This very long headline definitely exceeds ten words limit now"
        ),
        english_text="Pure English summary line.",
        stat_value=None,
    )

    report = check_script_package(ep_dir)
    assert report["passed"] is False
    assert len(report["hinglish_errors"]) == 1
    assert "beat_00.on_screen_text" in report["devanagari_on_screen"]
    assert len(report["hook_warnings"]) == 1


def test_patch_helper_script_check_cli_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ep_dir = tmp_path / "ep_cli"
    _write_episode(ep_dir, english_text="RBI launched a 1,200 crore fund.")

    rc = patch_main(["script", "check", "--output-dir", str(ep_dir), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True
    assert payload["unverified_numbers"] == []
