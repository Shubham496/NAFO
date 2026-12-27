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


def test_gather_news_prioritizes_clean_indian_trends_and_drops_gossip(
    tmp_path: Path,
) -> None:
    """Clean Indian Twitter/Google trends boost matching stories & fetch news."""
    cfg = _make_test_config(tmp_path)
    cfg.sources = SourcesConfig.model_validate(
        {
            "sources": [
                {
                    "name": "Feed Alpha",
                    "url": "https://alpha.example.com/rss.xml",
                    "category": "india",
                    "trust_tier": 1,
                    "enabled": True,
                }
            ],
            "filtering": {
                "max_age_hours": 24,
                "dedup_similarity_threshold": 0.70,
                "blocked_keywords": ["celebrity", "bollywood", "gossip"],
            },
            "trends": {
                "enabled": True,
                "max_trends_per_source": 5,
                "max_news_queries": 3,
                "news_search_url_template": (
                    "https://news.example.com/search?q={query}"
                ),
                "sources": [
                    {
                        "name": "Global Trends",
                        "url": "https://trends.example.com/us",
                        "kind": "trends24",
                        "region": "US",
                        "priority": 1,
                        "enabled": True,
                    },
                    {
                        "name": "Twitter/X Trends - India",
                        "url": "https://trends.example.com/india",
                        "kind": "trends24",
                        "region": "IN",
                        "priority": 1,
                        "enabled": True,
                    },
                    {
                        "name": "Google Trends - India",
                        "url": "https://gtrends.example.com/rss?geo=IN",
                        "kind": "google_trends_rss",
                        "region": "IN",
                        "priority": 1,
                        "enabled": True,
                    },
                ],
            },
        }
    )

    now = datetime(2026, 12, 16, 12, 30, tzinfo=timezone.utc)
    fresh_rfc = "Wed, 16 Dec 2026 11:00:00 +0000"

    alpha_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Alpha</title>
      <item>
        <title>Routine port cargo update released</title>
        <link>https://alpha.example.com/port</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Standard cargo tonnage report.</description>
      </item>
      <item>
        <title>ISRO Gaganyaan heat shield test succeeds</title>
        <link>https://alpha.example.com/gaganyaan</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>ISRO Gaganyaan module passed recovery trials.</description>
      </item>
    </channel></rss>"""

    india_trends_html = """
    <ol class="trend-card__list">
      <li><a href="/t1">#BollywoodGossip</a></li>
      <li><a href="/t2">#IsroGaganyaan</a></li>
      <li><a href="/t3">#GoaLiberationDay</a></li>
    </ol>
    """
    us_trends_html = """
    <ol class="trend-card__list">
      <li><a href="/u1">Routine Port Cargo</a></li>
    </ol>
    """
    gtrends_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:ht="https://trends.google.com/trending/rss">
      <channel>
        <item>
          <title>Celebrity Wedding</title>
          <pubDate>{fresh_rfc}</pubDate>
        </item>
        <item>
          <title>RBI Digital Rupee</title>
          <pubDate>{fresh_rfc}</pubDate>
          <ht:news_item_title>RBI expands digital rupee pilot</ht:news_item_title>
          <ht:news_item_url>https://alpha.example.com/rbi-erupee</ht:news_item_url>
          <ht:news_item_source>Livemint</ht:news_item_source>
        </item>
      </channel>
    </rss>"""

    goa_search_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>President pays tribute on Goa Liberation Day - ThePrint</title>
        <link>https://theprint.example.com/goa-liberation-day</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Official Goa Liberation Day commemoration details.</description>
      </item>
    </channel></rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://alpha.example.com/rss.xml":
            return httpx.Response(200, text=alpha_rss)
        if url == "https://trends.example.com/india":
            return httpx.Response(200, text=india_trends_html)
        if url == "https://trends.example.com/us":
            return httpx.Response(200, text=us_trends_html)
        if url == "https://gtrends.example.com/rss?geo=IN":
            return httpx.Response(200, text=gtrends_rss)
        if "news.example.com/search" in url:
            return httpx.Response(200, text=goa_search_rss)
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        bundle, _ = gather_news(cfg, now_utc=now, http_client=client)

    titles = [s.title for s in bundle.stories]
    assert all("Bollywood" not in t and "Celebrity" not in t for t in titles)
    # Indian trending ISRO Gaganyaan story outranks US-trending port cargo story.
    gaganyaan = next(s for s in bundle.stories if "Gaganyaan" in s.title)
    port = next(s for s in bundle.stories if "port cargo" in s.title)
    assert gaganyaan.trending_region == "IN"
    assert port.trending_region == "US"
    assert bundle.stories.index(gaganyaan) < bundle.stories.index(port)
    # Uncovered Indian trends also brought in fact-grounded news stories.
    assert any("Goa Liberation Day" in t for t in titles)
    assert any("digital rupee" in t.lower() for t in titles)


def test_cross_day_dedup_skips_repeats_and_flags_updates(tmp_path: Path) -> None:
    """Prior-day repeats are dropped while genuine follow-ups set is_update=True."""
    from src.run_log import RunLogDB

    cfg = _make_test_config(tmp_path)
    db_path = tmp_path / "logs" / "run_logs.db"
    with RunLogDB(db_path) as db:
        db.upsert_published_story(
            episode_date="2026-12-26",
            story_id="prev_mine",
            url="https://alpha.example.com/mine-blast",
            title="Bengal mine blast rescue enters day 13, 20 feared trapped",
            source_name="Feed Alpha",
            summary_text="Rescue teams continue drilling with 20 workers trapped.",
            status="published",
            youtube_video_id="yt_prev",
        )
        db.upsert_published_story(
            episode_date="2026-12-26",
            story_id="prev_same",
            url="https://alpha.example.com/static-policy",
            title="Cabinet approves new solar grid guidelines",
            source_name="Feed Alpha",
            summary_text="Guidelines cover 5 states starting next quarter.",
            status="published",
        )
        db.upsert_published_story(
            episode_date="2026-12-26",
            story_id="prev_unuploaded_sel",
            url="https://alpha.example.com/unuploaded-selected",
            title="Railways launches new night express schedule",
            source_name="Feed Alpha",
            summary_text="Night express adds 4 new stops.",
            status="selected",
        )
        db.upsert_published_story(
            episode_date="2026-12-26",
            story_id="prev_unuploaded_app",
            url="https://alpha.example.com/unuploaded-approved",
            title="Ports authority upgrades cargo crane fleet",
            source_name="Feed Alpha",
            summary_text="Six cranes enter service this month.",
            status="approved",
        )
        db.upsert_published_story(
            episode_date="2026-12-26",
            story_id="prev_same_url",
            url="https://alpha.example.com/court-case",
            title="Court hears appeal in telecom licensing matter",
            source_name="Feed Alpha",
            summary_text="Hearing adjourned after preliminary arguments.",
            status="published",
            youtube_video_id="yt_case",
        )
        db.upsert_published_story(
            episode_date="2026-12-27",
            story_id="today_self",
            url="https://alpha.example.com/fresh-today",
            title="RBI keeps repo rate steady at 6.5 percent",
            source_name="Feed Alpha",
            summary_text="MPC voted unanimously to hold rates.",
            status="approved",
        )

    now = datetime(2026, 12, 27, 12, 30, tzinfo=timezone.utc)
    fresh_rfc = "Sun, 27 Dec 2026 10:00:00 +0000"
    rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Alpha</title>
      <item>
        <title>Cabinet approves new solar grid guidelines</title>
        <link>https://alpha.example.com/static-policy</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Guidelines cover 5 states starting next quarter.</description>
      </item>
      <item>
        <title>Bengal mine blast rescue enters day 14, 36 bodies recovered</title>
        <link>https://alpha.example.com/mine-blast-day14</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Rescue operation reached day 14 with 36 recovered.</description>
      </item>
      <item>
        <title>Railways launches new night express schedule</title>
        <link>https://alpha.example.com/unuploaded-selected</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Night express adds 4 new stops.</description>
      </item>
      <item>
        <title>Ports authority upgrades cargo crane fleet</title>
        <link>https://alpha.example.com/unuploaded-approved</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Six cranes enter service this month.</description>
      </item>
      <item>
        <title>Court verdict delivered in telecom licensing matter</title>
        <link>https://alpha.example.com/court-case</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Bench confirms licensing terms with no new penalty.</description>
      </item>
      <item>
        <title>RBI keeps repo rate steady at 6.5 percent</title>
        <link>https://alpha.example.com/fresh-today</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>MPC voted unanimously to hold rates.</description>
      </item>
    </channel></rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://alpha.example.com/rss.xml":
            return httpx.Response(200, text=rss_xml)
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        bundle, _ = gather_news(
            cfg, run_date=date(2026, 12, 27), now_utc=now, http_client=client
        )

    by_url = {str(s.url): s for s in bundle.stories}
    assert "https://alpha.example.com/static-policy" not in by_url
    assert by_url["https://alpha.example.com/mine-blast-day14"].is_update is True
    assert by_url["https://alpha.example.com/unuploaded-selected"].is_update is False
    assert by_url["https://alpha.example.com/unuploaded-approved"].is_update is False
    assert by_url["https://alpha.example.com/court-case"].is_update is True
    assert by_url["https://alpha.example.com/fresh-today"].is_update is False


def test_trends_filtering_blocks_fantasy_domains_and_non_latin(tmp_path: Path) -> None:
    """Task 8.2 drops non-Latin trends, birthday hashtags, fantasy sports & domains."""
    root = default_project_root()
    ch_raw = yaml.safe_load((root / "config" / "channel.yaml").read_text("utf-8"))
    pr_raw = (root / "config" / "pronunciation.json").read_text("utf-8")
    src_yaml = yaml.safe_load((root / "config" / "sources.yaml").read_text("utf-8"))
    src_yaml["sources"] = [
        {
            "name": "Feed Alpha",
            "url": "https://alpha.example.com/rss.xml",
            "category": "india",
            "trust_tier": 1,
            "enabled": True,
        }
    ]
    src_yaml["trends"]["sources"] = [
        {
            "name": "Twitter/X Trends - India",
            "url": "https://trends.example.com/india",
            "kind": "trends24",
            "region": "IN",
            "priority": 1,
            "enabled": True,
        },
        {
            "name": "Google Trends - India",
            "url": "https://gtrends.example.com/rss?geo=IN",
            "kind": "google_trends_rss",
            "region": "IN",
            "priority": 1,
            "enabled": True,
        },
    ]
    src_yaml["trends"][
        "news_search_url_template"
    ] = "https://news.google.com/rss/search?q={query}"
    cfg = AppConfig(
        project_root=tmp_path,
        env=EnvSettings(_env_file=None),
        channel=ChannelConfig.model_validate(ch_raw),
        sources=SourcesConfig.model_validate(src_yaml),
        pronunciation=PronunciationConfig.model_validate_json(pr_raw),
    )

    now = datetime(2026, 12, 27, 12, 30, tzinfo=timezone.utc)
    fresh_rfc = "Sun, 27 Dec 2026 10:00:00 +0000"
    alpha_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Alpha</title>
      <item>
        <title>Zepto Unpacked 2026 consumer trends report</title>
        <link>https://alpha.example.com/zepto</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>
          Users ordered birthday cakes and wished happy holidays.
        </description>
      </item>
    </channel></rss>"""
    trends_html = """<ol class="trend-card__list">
      <li><a href="/1">#HappyBirthdaySalmanKhan</a></li>
      <li><a href="/2">योगी आदित्यनाथ</a></li>
      <li><a href="/3">THU vs REN</a></li>
    </ol>"""
    gtrends_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:ht="https://trends.google.com/trending/rss"><channel>
      <item>
        <title>भविष्य</title>
        <pubDate>{fresh_rfc}</pubDate>
        <ht:news_item_title>जनसांख्यिकीय सुरक्षा लेख</ht:news_item_title>
        <ht:news_item_url>https://panchjanya.com/opinion</ht:news_item_url>
        <ht:news_item_source>Panchjanya</ht:news_item_source>
      </item>
      <item>
        <title>India Semiconductor Mission</title>
        <pubDate>{fresh_rfc}</pubDate>
        <ht:news_item_title>India clears new semiconductor fab</ht:news_item_title>
        <ht:news_item_url>https://www.livemint.com/tech/fab</ht:news_item_url>
        <ht:news_item_source>Livemint</ht:news_item_source>
      </item>
    </channel></rss>"""
    gnews_search_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>THU vs REN Dream11 Prediction Playing XI</title>
        <link>https://news.google.com/rss/articles/fantasy1</link>
        <source url="https://khelnow.com">Khel Now</source>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Fantasy match preview.</description>
      </item>
    </channel></rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        if u == "https://alpha.example.com/rss.xml":
            return httpx.Response(200, text=alpha_rss)
        if u == "https://trends.example.com/india":
            return httpx.Response(200, text=trends_html)
        if u == "https://gtrends.example.com/rss?geo=IN":
            return httpx.Response(200, text=gtrends_rss)
        if "news.google.com/rss/search" in u:
            return httpx.Response(200, text=gnews_search_rss)
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        bundle, _ = gather_news(
            cfg, run_date=date(2026, 12, 27), now_utc=now, http_client=client
        )

    titles = [s.title for s in bundle.stories]
    zepto = next(s for s in bundle.stories if "Zepto" in s.title)
    assert zepto.trending_topic is None
    assert not any("Dream11" in t for t in titles)
    assert not any("जनसांख्यिकीय" in t for t in titles)
    assert any("semiconductor fab" in t.lower() for t in titles)


def test_gather_news_parallel_fetches_and_deterministic_ranking(
    tmp_path: Path,
) -> None:
    """Parallel RSS/full-text fetches overlap safely and preserve ranking order."""
    import threading

    root = default_project_root()
    ch_raw = yaml.safe_load((root / "config" / "channel.yaml").read_text("utf-8"))
    pr_raw = (root / "config" / "pronunciation.json").read_text("utf-8")
    src_yaml = yaml.safe_load((root / "config" / "sources.yaml").read_text("utf-8"))
    src_yaml["sources"] = [
        {
            "name": "Feed A",
            "url": "https://a.example.com/rss.xml",
            "category": "india",
            "trust_tier": 1,
            "enabled": True,
        },
        {
            "name": "Feed B",
            "url": "https://b.example.com/rss.xml",
            "category": "tech",
            "trust_tier": 2,
            "enabled": True,
        },
    ]
    src_yaml["trends"]["sources"] = []
    cfg = AppConfig(
        project_root=tmp_path,
        env=EnvSettings(_env_file=None),
        channel=ChannelConfig.model_validate(ch_raw),
        sources=SourcesConfig.model_validate(src_yaml),
        pronunciation=PronunciationConfig.model_validate_json(pr_raw),
    )

    now = datetime(2026, 12, 27, 12, 30, tzinfo=timezone.utc)
    fresh_rfc = "Sun, 27 Dec 2026 10:00:00 +0000"
    feed_a = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>A</title>
      <item>
        <title>Port expansion approved in Gujarat</title>
        <link>https://a.example.com/port</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Short summary.</description>
      </item>
    </channel></rss>"""
    feed_b = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>B</title>
      <item>
        <title>New chip packaging plant announced</title>
        <link>https://b.example.com/chip</link>
        <pubDate>{fresh_rfc}</pubDate>
        <description>Short summary.</description>
      </item>
    </channel></rss>"""
    article_html = (
        "<html><body><article>"
        "<p>Verified detailed paragraph with substantial policy facts and "
        "timeline details exceeding the minimum threshold for extraction.</p>"
        "</article></body></html>"
    )
    rss_barrier = threading.Barrier(2, timeout=3.0)
    body_barrier = threading.Barrier(2, timeout=3.0)
    body_hits: dict[str, int] = {}
    hit_lock = threading.Lock()

    def _make_handler(use_barriers: bool):
        def handler(request: httpx.Request) -> httpx.Response:
            u = str(request.url)
            if u == "https://a.example.com/rss.xml":
                if use_barriers:
                    rss_barrier.wait()
                return httpx.Response(200, text=feed_a)
            if u == "https://b.example.com/rss.xml":
                if use_barriers:
                    rss_barrier.wait()
                return httpx.Response(200, text=feed_b)
            if u in {"https://a.example.com/port", "https://b.example.com/chip"}:
                with hit_lock:
                    body_hits[u] = body_hits.get(u, 0) + 1
                if use_barriers:
                    body_barrier.wait()
                return httpx.Response(200, text=article_html)
            return httpx.Response(404)

        return handler

    with httpx.Client(transport=httpx.MockTransport(_make_handler(True))) as client:
        par_bundle, _ = gather_news(
            cfg,
            run_date=date(2026, 12, 27),
            now_utc=now,
            http_client=client,
            fetch_full_text=True,
            max_workers=4,
        )
    assert body_hits == {
        "https://a.example.com/port": 1,
        "https://b.example.com/chip": 1,
    }
    assert all("substantial policy facts" in s.summary_text for s in par_bundle.stories)

    with httpx.Client(transport=httpx.MockTransport(_make_handler(False))) as client:
        seq_bundle, _ = gather_news(
            cfg,
            run_date=date(2026, 12, 27),
            now_utc=now,
            http_client=client,
            fetch_full_text=True,
            max_workers=1,
        )
    assert [s.id for s in par_bundle.stories] == [s.id for s in seq_bundle.stories]
    assert [s.summary_text for s in par_bundle.stories] == [
        s.summary_text for s in seq_bundle.stories
    ]
