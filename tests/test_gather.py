"""Unit tests for Stage 1 news gatherer (`src.gather`)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import yaml

from src.config_loader import (
    ChannelConfig,
    EnvSettings,
    PronunciationConfig,
    SourcesConfig,
    AppConfig,
    default_project_root,
)
from src.gather import (
    cluster_and_rank_stories,
    gather_news,
    parse_entry_timestamp,
    strip_html_text,
)
from src.schemas import StoriesBundle, StoryItem


def _make_test_config(tmp_path: Path) -> AppConfig:
    root = default_project_root()
    ch_raw = yaml.safe_load((root / "config" / "channel.yaml").read_text("utf-8"))
    pr_raw = (root / "config" / "pronunciation.json").read_text("utf-8")
    sources_raw = {
        "sources": [
            {
                "name": "Feed Alpha",
                "url": "https://alpha.example.com/rss.xml",
                "category": "india",
                "trust_tier": 1,
                "enabled": True,
            },
            {
                "name": "Feed Beta",
                "url": "https://beta.example.com/rss.xml",
                "category": "tech",
                "trust_tier": 2,
                "enabled": True,
            },
            {
                "name": "Feed Disabled",
                "url": "https://disabled.example.com/rss.xml",
                "category": "tech",
                "trust_tier": 1,
                "enabled": False,
            },
        ],
        "filtering": {
            "max_age_hours": 24,
            "dedup_similarity_threshold": 0.65,
            "blocked_keywords": ["celebrity", "sponsored", "horoscope"],
        },
    }
    return AppConfig(
        project_root=tmp_path,
        env=EnvSettings(_env_file=None),
        channel=ChannelConfig.model_validate(ch_raw),
        sources=SourcesConfig.model_validate(sources_raw),
        pronunciation=PronunciationConfig.model_validate_json(pr_raw),
    )


def test_strip_html_and_parse_timestamps() -> None:
    """HTML tags, scripts, and images are stripped; timestamps normalize to UTC."""
    cleaned = strip_html_text(
        '<p>Hello <b>World</b></p><img src="https://x/a.jpg"/>'
        "<script>alert(1)</script>"
    )
    assert cleaned == "Hello World"

    dt = parse_entry_timestamp({"published": "Wed, 16 Dec 2026 16:00:00 +0530"})
    assert dt == datetime(2026, 12, 16, 10, 30, tzinfo=timezone.utc)

    dt_iso = parse_entry_timestamp({"updated": "2026-12-16T10:30:00Z"})
    assert dt_iso == datetime(2026, 12, 16, 10, 30, tzinfo=timezone.utc)


def test_cluster_and_rank_deduplicates_and_prefers_corroboration() -> None:
    """Similar headlines cluster together and multi-source tier-1 stories rank top."""
    now = datetime(2026, 12, 16, 18, 0, tzinfo=timezone.utc)
    items = [
        StoryItem(
            id="s_tier2",
            title="India and European Union sign mega free trade deal in Brussels",
            source_name="Feed Beta",
            url="https://beta.example.com/eu-trade",
            published_at=now - timedelta(hours=1),
            category="economy",
            trust_tier=2,
            summary_text="Short summary.",
        ),
        StoryItem(
            id="s_tier1",
            title="India and European Union sign mega free trade deal",
            source_name="Feed Alpha",
            url="https://alpha.example.com/eu-trade",
            published_at=now - timedelta(hours=2),
            category="india",
            trust_tier=1,
            summary_text="Longer authoritative summary with $138B trade details.",
        ),
        StoryItem(
            id="s_solo_low",
            title="Local council approves new water pipeline project",
            source_name="Feed Beta",
            url="https://beta.example.com/water",
            published_at=now - timedelta(hours=1),
            category="india",
            trust_tier=3,
            summary_text="Pipeline update.",
        ),
    ]

    ranked = cluster_and_rank_stories(items, similarity_threshold=0.65, now_utc=now)
    assert len(ranked) == 2
    assert ranked[0].id == "s_tier1"
    assert [str(u) for u in ranked[0].cluster_sources] == [
        "https://beta.example.com/eu-trade"
    ]
    assert "Longer authoritative summary" in ranked[0].summary_text


def test_gather_news_filters_24h_blocked_and_writes_stories_json(
    tmp_path: Path,
) -> None:
    """End-to-end gather_news enforces 24h cutoff, blocked keywords, and JSON output."""
    cfg = _make_test_config(tmp_path)
    now = datetime(2026, 12, 16, 12, 30, tzinfo=timezone.utc)  # 18:00 IST

    fresh_rfc = "Wed, 16 Dec 2026 10:00:00 +0000"
    old_rfc = "Tue, 15 Dec 2026 09:00:00 +0000"  # >24h old

    alpha_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Alpha</title>
      <item>
        <title>Punalur 150-year hanging bridge awaits conservation</title>
        <link>https://alpha.example.com/punalur</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>&lt;img src="bad.jpg"/&gt;Kerala bridge update.</description>
      </item>
      <item>
        <title>Celebrity wedding photos go viral</title>
        <link>https://alpha.example.com/celeb</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Celebrity gossip update.</description>
      </item>
      <item>
        <title>Stale bridge report from yesterday</title>
        <link>https://alpha.example.com/old</link>
        <pubDate>{old_rfc}</pubDate>
        <description>Old news.</description>
      </item>
    </channel></rss>"""

    beta_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Beta</title>
      <item>
        <title>Kerala Punalur hanging bridge conservation begins</title>
        <link>https://beta.example.com/punalur</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Detailed engineering summary for Punalur bridge.</description>
      </item>
      <item>
        <title>Nvidia reports equipment financing facility</title>
        <link>https://beta.example.com/nvidia</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Tech finance details.</description>
      </item>
    </channel></rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "alpha.example.com":
            return httpx.Response(200, text=alpha_rss)
        if request.url.host == "beta.example.com":
            return httpx.Response(200, text=beta_rss)
        raise AssertionError(f"Disabled feed should not be called: {request.url}")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        bundle, out_path = gather_news(
            cfg,
            now_utc=now,
            http_client=client,
            fetch_full_text=False,
        )

    assert out_path == tmp_path / "output" / "2026-12-16" / "stories.json"
    assert out_path.is_file()
    reloaded = StoriesBundle.model_validate_json(out_path.read_text("utf-8"))
    assert reloaded.run_date == date(2026, 12, 16)
    assert reloaded.cutoff_utc == now - timedelta(hours=24)

    titles = [s.title for s in reloaded.stories]
    assert len(titles) == 2
    assert any("Punalur" in t for t in titles)
    assert any("Nvidia" in t for t in titles)
    assert all("Celebrity" not in t and "Stale" not in t for t in titles)

    punalur = next(s for s in reloaded.stories if "Punalur" in s.title)
    assert len(punalur.cluster_sources) == 1
    assert "bad.jpg" not in punalur.summary_text


@pytest.mark.parametrize("tz_name", ["Asia/Kolkata", "UTC"])
def test_gather_news_respects_timezone_run_date(tmp_path: Path, tz_name: str) -> None:
    """run_date reflects the channel timezone rather than naive UTC date."""
    cfg = _make_test_config(tmp_path)
    cfg.channel.channel.timezone = tz_name
    # 2026-12-16 20:00 UTC is 2026-12-17 01:30 IST
    now = datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc)
    empty_rss = "<rss version='2.0'><channel><title>Empty</title></channel></rss>"
    transport = httpx.MockTransport(lambda _: httpx.Response(200, text=empty_rss))
    with httpx.Client(transport=transport) as client:
        bundle, _ = gather_news(cfg, now_utc=now, http_client=client)

    expected = date(2026, 12, 17) if tz_name == "Asia/Kolkata" else date(2026, 12, 16)
    assert bundle.run_date == expected
