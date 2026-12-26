"""Unit tests for `src.stock_catalog` (SQLite + FTS5 stock media library)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.stock_catalog import (
    StockCatalog,
    build_stock_filename,
    infer_aspect,
    slugify_keywords,
)


def test_nomenclature_and_target_path(tmp_path: Path) -> None:
    """Self-describing filename nomenclature and category folders work cleanly."""
    assert slugify_keywords("150-Year Bridge & River!") == "150-year-bridge-river"
    assert infer_aspect(1920, 1080) == "16x9"
    assert infer_aspect(1080, 1920) == "9x16"

    fname = build_stock_filename(
        "infra",
        "Suspension Bridge River Night",
        "16x9",
        "pixabay",
        "2402637",
    )
    assert fname == "infra__suspension-bridge-river-night__16x9__pixabay_2402637.jpg"

    with StockCatalog(tmp_path / "stock") as cat:
        dest = cat.target_path(
            "tech_ai",
            "Server Rack Dark",
            1920,
            1080,
            "unsplash",
            "abc-99",
        )
        assert dest.parent.name == "tech_ai"
        assert dest.name == "tech_ai__server-rack-dark__16x9__unsplash_abc_99.jpg"

    with pytest.raises(ValueError):
        build_stock_filename("celebrity", "gossip", "16x9", "pixabay", "1")


def test_register_dedup_fts_search_and_lru_reuse(tmp_path: Path) -> None:
    """FTS5 finds relevant assets, deduplicates inserts, and prefers LRU items."""
    with StockCatalog(tmp_path / "stock") as cat:
        rec1 = cat.register_asset(
            provider="pixabay",
            provider_asset_id="101",
            category="infra",
            rel_path="infra/infra__suspension-bridge__16x9__pixabay_101.jpg",
            width=1920,
            height=1080,
            tags="suspension bridge, river, architecture",
            query="suspension bridge river",
            license_name="Pixabay Content License",
            source_url="https://pixabay.com/photos/101/",
        )
        rec2 = cat.register_asset(
            provider="unsplash",
            provider_asset_id="202",
            category="infra",
            rel_path="infra/infra__iron-bridge-kerala__16x9__unsplash_202.jpg",
            width=2400,
            height=1600,
            tags="historic iron bridge, highway",
            query="historic iron bridge",
            license_name="Unsplash License",
            source_url="https://unsplash.com/photos/202",
        )
        # Re-registering same (provider, id) merges query_history without duplicating
        dup = cat.register_asset(
            provider="pixabay",
            provider_asset_id="101",
            category="infra",
            rel_path="infra/infra__suspension-bridge__16x9__pixabay_101.jpg",
            width=1920,
            height=1080,
            tags="night bridge",
            query="kerala bridge",
            license_name="Pixabay Content License",
            source_url="https://pixabay.com/photos/101/",
        )
        assert dup.id == rec1.id
        assert cat.get_by_id(rec1.id) == dup
        assert cat.get_by_id(999999) is None
        assert "kerala bridge" in dup.query_history
        assert cat.stats()["total"] == 2

        # Relevance (bm25) beats novelty; ties break by use_count.
        cat.mark_used(rec1.id)
        hits = cat.search_local("bridge", aspect="16x9", min_width=1920)
        assert [h.id for h in hits] == [rec1.id, rec2.id]

        # Adding a rich description explaining what rec2 contains makes rec2 win
        # for matching queries even when rec2 has higher use_count.
        cat.update_description(
            rec2.id,
            "Historic iron arch railway bridge crossing a river in Kerala.",
        )
        cat.mark_used(rec2.id)
        cat.mark_used(rec2.id)
        arch_hits = cat.search_local(
            "iron arch railway bridge kerala", aspect="16x9", min_width=1920
        )
        assert arch_hits[0].id == rec2.id
        assert "iron arch railway bridge" in arch_hits[0].description.lower()

        # Reject rec2 (e.g. off-topic/cartoon) -> excluded from search_local
        cat.mark_rejected(rec2.id, "cartoon illustration")
        hits_after_reject = cat.search_local("bridge", aspect="16x9", min_width=1920)
        assert [h.id for h in hits_after_reject] == [rec1.id]
        assert cat.stats() == {"total": 2, "usable": 1, "rejected": 1}

        # Non-HTTP legacy local paths must never be returned by search_local.
        local_rec = cat.register_asset(
            provider="pixabay",
            provider_asset_id="legacy_local",
            category="infra",
            rel_path="infra/infra__legacy-bridge__16x9__pixabay_legacy_local.jpg",
            width=1920,
            height=1080,
            tags="suspension bridge river",
            query="suspension bridge",
            license_name="Cached Stock",
            source_url=r"f:\missing\output\samples\bridge.jpg",
        )
        hits_no_local = cat.search_local("bridge", aspect="16x9", min_width=1920)
        assert local_rec.id not in [h.id for h in hits_no_local]


def test_search_handles_punctuation_and_aspect_filters(tmp_path: Path) -> None:
    """FTS5 query sanitizer ignores special chars and filters aspect/resolution."""
    with StockCatalog(tmp_path / "stock") as cat:
        cat.register_asset(
            provider="pixabay",
            provider_asset_id="501",
            category="cyber_policy",
            rel_path="cyber_policy/cyber_policy__dark-server__16x9__pixabay_501.jpg",
            width=1920,
            height=1080,
            tags="network server rack cybersecurity",
            query="server rack dark network",
            license_name="Pixabay Content License",
            source_url="https://pixabay.com/photos/501/",
        )
        cat.register_asset(
            provider="pixabay",
            provider_asset_id="502",
            category="cyber_policy",
            rel_path=(
                "cyber_policy/" "cyber_policy__portrait-server__9x16__pixabay_502.jpg"
            ),
            width=1080,
            height=1920,
            tags="network server rack",
            query="server portrait",
            license_name="Pixabay Content License",
            source_url="https://pixabay.com/photos/502/",
        )

        landscape = cat.search_local(
            "$15.7B: server-rack / cyber!", aspect="16x9", min_width=1920
        )
        assert len(landscape) == 1
        assert landscape[0].provider_asset_id == "501"

        portrait = cat.search_local("server", aspect="9x16", min_width=1080)
        assert len(portrait) == 1
        assert portrait[0].provider_asset_id == "502"
