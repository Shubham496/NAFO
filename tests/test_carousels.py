"""Unit tests for shared social_common helpers and standalone src.carousels."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
import subprocess
import sys

from PIL import Image
import pytest

from src.carousels import (
    CarouselDeck,
    CarouselDeckDraft,
    CarouselSlideDraft,
    generate_carousel_deck,
    generate_carousels,
    select_stories_for_carousels,
)
from src.config_loader import load_config
from src.schemas import StoriesBundle, StoryItem
from src.social_common import CarouselsExportReport, build_plain_hashtags


def _make_bundle(run_date: date = date(2027, 1, 2)) -> StoriesBundle:
    ts = datetime(2027, 1, 2, 10, 0, tzinfo=timezone.utc)
    return StoriesBundle(
        run_date=run_date,
        cutoff_utc=ts,
        stories=[
            StoryItem(
                id="story_fin_1",
                title="RBI issues new UPI forms for banking apps",
                source_name="Economic Times",
                url="https://example.com/rbi-upi",
                published_at=ts,
                category="Business/Banking",
                trust_tier=1,
                summary_text=(
                    "RBI announced updated guidelines covering 500 million UPI users "
                    "effective next month with stronger dispute checks."
                ),
            ),
            StoryItem(
                id="story_wx_2",
                title="Dense fog disrupts 40 Delhi flights",
                source_name="The Hindu",
                url="https://example.com/delhi-fog",
                published_at=ts,
                category="Weather",
                trust_tier=1,
                summary_text=(
                    "Low visibility delayed 40 morning departures at IGI Airport "
                    "and triggered advisory alerts for commuters."
                ),
            ),
            StoryItem(
                id="story_fin_3",
                title="Exports rise 6 percent in December",
                source_name="Reuters",
                url="https://example.com/exports",
                published_at=ts,
                category="Business/Banking",
                trust_tier=1,
                summary_text="Merchandise exports climbed 6 percent year-on-year.",
            ),
        ],
    )


def _fake_llm_draft(story_id: str) -> CarouselDeckDraft:
    return CarouselDeckDraft(
        story_id=story_id,
        cover_headline="New rules reshape digital payments for millions",
        cover_stock_query="india digital payment phone",
        caption_summary=(
            "The central bank updated guidelines covering 500 million users. "
            "New dispute checks take effect next month."
        ),
        slides=[
            CarouselSlideDraft(
                slide_type="stat",
                headline="Users covered",
                stat_value="500M",
                stat_label="UPI users covered",
                stat_note="Effective next month",
                stock_query="",
            ),
            CarouselSlideDraft(
                slide_type="detail",
                headline="Stronger dispute checks ahead",
                body="Banks must streamline payment dispute resolution for customers.",
                stock_query="indian bank smartphone counter",
            ),
        ],
    )


def test_social_common_hashtags_strip_weak_verbs_and_split_categories() -> None:
    tags = build_plain_hashtags(
        "RBI issues new UPI forms and does checks",
        "Business/Banking",
        format_label="carousel #Shorts",
        max_tags=5,
    )
    assert "#issues" not in tags
    assert "#forms" not in tags
    assert "#does" not in tags
    assert "#businessbanking" not in tags
    assert "#shorts" not in tags
    assert "#business" in tags or "#banking" in tags
    assert "#nafo" in tags
    assert len(tags) <= 5


def test_select_stories_balances_categories_and_rejects_unknown_ids() -> None:
    bundle = _make_bundle()
    picked = select_stories_for_carousels(bundle, count=2)
    assert [s.id for _, s in picked] == ["story_fin_1", "story_wx_2"]

    explicit = select_stories_for_carousels(bundle, story_ids=["story_fin_3"])
    assert [(idx, s.id) for idx, s in explicit] == [(3, "story_fin_3")]

    with pytest.raises(ValueError, match="Unknown story_id"):
        select_stories_for_carousels(bundle, story_ids=["missing_id"])


def test_generate_carousel_deck_caches_and_reuses_by_fingerprint(
    tmp_path: Path,
) -> None:
    cfg = load_config()
    story = _make_bundle().stories[0]
    cache_path = tmp_path / "deck.json"
    calls = 0

    def fake_llm(prompt: str, _cfg: object) -> CarouselDeckDraft:
        nonlocal calls
        calls += 1
        assert "500 million" in prompt
        return _fake_llm_draft(story.id)

    deck1, hit1 = generate_carousel_deck(
        story, cfg, cache_path=cache_path, llm_fn=fake_llm
    )
    assert not hit1
    assert calls == 1
    assert deck1.slides[0].slide_type == "cover"
    assert deck1.slides[1].slide_type == "stat"
    assert cache_path.is_file()

    deck2, hit2 = generate_carousel_deck(
        story, cfg, cache_path=cache_path, llm_fn=fake_llm
    )
    assert hit2
    assert calls == 1
    assert deck2.story_fingerprint == deck1.story_fingerprint

    _, hit3 = generate_carousel_deck(
        story, cfg, cache_path=cache_path, force=True, llm_fn=fake_llm
    )
    assert not hit3
    assert calls == 2


def test_generate_carousels_runs_without_video_artifacts_and_merges(
    tmp_path: Path,
) -> None:
    cfg = load_config()
    bundle = _make_bundle()
    ep_dir = tmp_path / "2027-01-02"
    ep_dir.mkdir(parents=True)
    stories_path = ep_dir / "stories.json"
    stories_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")

    # Intentionally omit script.json, manifest.json, audio/, and review reports.
    photo_file = tmp_path / "sample.jpg"
    Image.new("RGB", (1280, 720), (30, 80, 140)).save(photo_file)

    def fake_llm(prompt: str, _cfg: object) -> CarouselDeckDraft:
        for st in bundle.stories:
            if st.id in prompt:
                return _fake_llm_draft(st.id)
        raise AssertionError("story_id missing from prompt")

    def fake_resolver(
        deck: CarouselDeck, _cfg: object, **_kwargs: object
    ) -> tuple[CarouselDeck, str]:
        updated = [
            (
                sl.model_copy(
                    update={"photo_path": str(photo_file), "photo_provider": "unsplash"}
                )
                if sl.slide_type == "cover"
                else sl
            )
            for sl in deck.slides
        ]
        return deck.model_copy(update={"slides": updated}), f"cat:{deck.story_id}"

    report1, report_path = generate_carousels(
        stories_path,
        cfg,
        output_dir=ep_dir,
        story_ids=["story_fin_1"],
        llm_fn=fake_llm,
        photo_resolver_fn=fake_resolver,
    )
    assert report_path == ep_dir / "social" / "carousels_export.json"
    assert [p.story_id for p in report1.posts] == ["story_fin_1"]
    first_post = report1.posts[0]
    assert len(first_post.slide_paths) == 4  # cover + stat + detail + sources
    for slide_path in first_post.slide_paths:
        p = Path(slide_path)
        assert p.is_file()
        with Image.open(p) as img:
            assert img.size == (1080, 1350)

    caption = Path(first_post.caption_text_path).read_text(encoding="utf-8")
    assert "http://" not in caption and "https://" not in caption
    assert "#shorts" not in caption.lower()
    assert "#nafo" in caption.lower()

    # Partial rerun for a second story merges into carousels_export.json.
    report2, _ = generate_carousels(
        stories_path,
        cfg,
        output_dir=ep_dir,
        story_ids=["story_wx_2"],
        llm_fn=fake_llm,
        photo_resolver_fn=fake_resolver,
    )
    assert [p.story_id for p in report2.posts] == ["story_fin_1", "story_wx_2"]
    reloaded = CarouselsExportReport.model_validate_json(
        report_path.read_text(encoding="utf-8")
    )
    assert len(reloaded.posts) == 2


def test_carousels_import_isolation_has_no_video_or_tts_modules() -> None:
    code = (
        "import sys, src.carousels; "
        "forbidden = [m for m in sys.modules if m.startswith(("
        "'src.tts', 'src.assembler', 'src.scriptwriter', "
        "'src.social_export', 'src.reels', 'src.video_review'"
        "))]; "
        "assert not forbidden, f'Forbidden video imports loaded: {forbidden}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
