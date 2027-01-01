"""Regression tests for Wikimedia pageimages, CirrusSearch retry & legal guards."""

from __future__ import annotations

import logging
from typing import Any

import httpx
import pytest

from src.schemas import ScriptBeat
from src.visuals.providers import WIKIMEDIA_USER_AGENT
from src.visuals.relevance import should_try_public_domain
from src.visuals.wikimedia import (
    _parse_commons_page,
    _search_wikimedia_commons,
    _wikimedia_get_json,
    search_public_domain_wikimedia,
)


def _commons_page(
    page_id: int,
    title: str,
    *,
    width: int = 1920,
    height: int = 1280,
    thumbwidth: int = 0,
    thumbheight: int = 0,
    mime: str = "image/jpeg",
    lic: str = "GODL-India",
    desc_url: str = "https://commons.wikimedia.org/wiki/File:Test.jpg",
    non_free: str = "",
    restrictions: str = "",
    attr_required: str = "true",
    artist: str = "<b>Ministry of Railways</b>",
    credit: str = "",
    img_url: str = "https://upload.wikimedia.org/test.jpg",
    thumb_url: str = "",
) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "LicenseShortName": {"value": lic},
        "ImageDescription": {"value": f"Photo of {title}"},
    }
    if non_free:
        meta["NonFree"] = {"value": non_free}
    if restrictions:
        meta["Restrictions"] = {"value": restrictions}
    if attr_required:
        meta["AttributionRequired"] = {"value": attr_required}
    if artist:
        meta["Artist"] = {"value": artist}
    if credit:
        meta["Credit"] = {"value": credit}
    info: dict[str, Any] = {
        "width": width,
        "height": height,
        "mime": mime,
        "url": img_url,
        "descriptionurl": desc_url,
        "extmetadata": meta,
    }
    if thumbwidth:
        info["thumbwidth"] = thumbwidth
    if thumbheight:
        info["thumbheight"] = thumbheight
    if thumb_url:
        info["thumburl"] = thumb_url
    return {"pageid": page_id, "title": f"File:{title}", "imageinfo": [info]}


def test_should_try_public_domain_does_not_concatenate_fields() -> None:
    """Per-field proper-noun extraction avoids giant cross-field Commons queries."""
    beat = ScriptBeat(
        beat_id="b1",
        story_id="s1",
        section="story",
        chapter_title="Parliament House New Delhi",
        narration="Parliament session shuru hua.",
        on_screen_text="New Parliament Session Opens",
        visual_type="stock_photo",
        stock_query="Parliament House New Delhi",
        on_screen_source="Source: PIB",
        source_url="https://example.com/parl",
    )
    q = should_try_public_domain(beat)
    assert q == "Parliament House New Delhi"
    assert len(q.split()) <= 4

    bridge_beat = beat.model_copy(
        update={
            "chapter_title": "Chenab Rail Bridge",
            "on_screen_headline": "Chenab Rail Bridge Operations",
            "stock_query": "Chenab Rail Bridge",
        }
    )
    assert should_try_public_domain(bridge_beat) == "Chenab Rail Bridge"


def test_wikimedia_get_json_retries_cirrus_busy_error_on_http_200(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """HTTP-200 cirrussearch-too-busy-error retries with a warning log."""
    attempts = 0

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        assert request.headers.get("user-agent") == WIKIMEDIA_USER_AGENT
        if attempts == 1:
            return httpx.Response(
                200,
                json={
                    "error": {
                        "code": "cirrussearch-too-busy-error",
                        "info": "Search is currently too busy.",
                    }
                },
            )
        return httpx.Response(200, json={"query": {"pages": {"1": {"pageid": 1}}}})

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    with caplog.at_level(logging.WARNING):
        data = _wikimedia_get_json(
            client,
            "https://commons.wikimedia.org/w/api.php",
            {"action": "query"},
            max_busy_retries=2,
            busy_backoff_sec=0.0,
        )
    assert attempts == 2
    assert "1" in data["query"]["pages"]
    assert any("cirrussearch-too-busy-error" in r.message for r in caplog.records)


def test_parse_commons_page_enforces_native_size_legal_and_attribution(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Reject upscaled tiny files, short panos, NonFree, logos & local uploads."""
    # Upscaled tiny original (344x206 -> thumb 1920x1150) must be rejected.
    tiny = _commons_page(
        1,
        "SEBI_tiny.jpg",
        width=344,
        height=206,
        thumbwidth=1920,
        thumbheight=1150,
        thumb_url="https://upload.wikimedia.org/thumb_tiny.jpg",
    )
    assert (
        _parse_commons_page("1", tiny, aspect="16x9", min_width=1080, min_height=600)
        is None
    )

    # Oversized panorama downscaled to 1920x507 must be rejected.
    pano = _commons_page(
        2,
        "Wide_pano.jpg",
        width=5067,
        height=1337,
        thumbwidth=1920,
        thumbheight=507,
        thumb_url="https://upload.wikimedia.org/thumb_pano.jpg",
    )
    assert (
        _parse_commons_page("2", pano, aspect="16x9", min_width=1080, min_height=600)
        is None
    )

    # NonFree, trademarked, insignia, and non-Commons URLs must be rejected.
    for page in (
        _commons_page(3, "nf.jpg", non_free="true"),
        _commons_page(4, "tm.jpg", restrictions="trademarked"),
        _commons_page(5, "ins.jpg", restrictions="insignia"),
        _commons_page(
            6,
            "local.jpg",
            desc_url="https://en.wikipedia.org/wiki/File:local.jpg",
        ),
        _commons_page(7, "doc.pdf", mime="application/pdf"),
    ):
        assert (
            _parse_commons_page(
                str(page["pageid"]), page, aspect="16x9", min_width=1080, min_height=600
            )
            is None
        )

    # Valid native 1600x1066 uses original URL (no upscale) + strips Artist HTML.
    good = _commons_page(
        8,
        "Chenab_Bridge.jpg",
        width=1600,
        height=1066,
        thumbwidth=1920,
        thumbheight=1279,
        thumb_url="https://upload.wikimedia.org/upscaled.jpg",
        img_url="https://upload.wikimedia.org/orig.jpg",
        restrictions="personality",
    )
    with caplog.at_level(logging.WARNING):
        parsed = _parse_commons_page(
            "8", good, aspect="16x9", min_width=1080, min_height=600
        )
    assert parsed is not None
    assert parsed["width"] == 1600 and parsed["height"] == 1066
    assert parsed["image_url"] == "https://upload.wikimedia.org/orig.jpg"
    assert (
        parsed["license_name"]
        == "Wikimedia Commons (GODL-India) — by Ministry of Railways"
    )
    assert any("personality" in r.message for r in caplog.records)


def test_search_public_domain_prefers_pageimages_and_falls_back_to_bitmap_commons() -> (
    None
):
    """Prefer verified pageimages; fall back to filetype:bitmap when <2 hits."""
    seen_gsr: list[str] = []
    seen_wiki_limits: list[str] = []

    def _handler_primary_only(request: httpx.Request) -> httpx.Response:
        if "en.wikipedia.org" in str(request.url):
            seen_wiki_limits.append(request.url.params.get("gsrlimit", ""))
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "1": {
                                "index": 1,
                                "title": "Parliament House",
                                "pageimage": "A.jpg",
                            },
                            "2": {"index": 2, "title": "Sansad", "pageimage": "B.jpg"},
                        }
                    }
                },
            )
        if "commons.wikimedia.org" in str(request.url):
            if "titles" in request.url.params:
                return httpx.Response(
                    200,
                    json={
                        "query": {
                            "pages": {
                                "101": _commons_page(
                                    101, "A.jpg", width=2000, height=1200
                                ),
                                "102": _commons_page(
                                    102, "B.jpg", width=2000, height=1200
                                ),
                            }
                        }
                    },
                )
            seen_gsr.append(request.url.params.get("gsrsearch", ""))
        return httpx.Response(200, json={"query": {"pages": {}}})

    c1 = httpx.Client(transport=httpx.MockTransport(_handler_primary_only))
    hits = search_public_domain_wikimedia(
        "Parliament House New Delhi",
        aspect="16x9",
        min_width=1080,
        min_height=600,
        http_client=c1,
    )
    assert len(hits) == 2
    assert seen_wiki_limits == ["2"]
    assert seen_gsr == []  # Did not need Commons gsrsearch fallback.

    # Local enwiki non-free (missing on Commons) falls back with filetype:bitmap.
    def _handler_fallback(request: httpx.Request) -> httpx.Response:
        if "en.wikipedia.org" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "1": {
                                "index": 1,
                                "title": "SEBI",
                                "pageimage": "NonFreeLocal.jpg",
                            }
                        }
                    }
                },
            )
        if "commons.wikimedia.org" in str(request.url):
            if "titles" in request.url.params:
                return httpx.Response(
                    200,
                    json={
                        "query": {
                            "pages": {
                                "-1": {"title": "File:NonFreeLocal.jpg", "missing": ""}
                            }
                        }
                    },
                )
            seen_gsr.append(request.url.params.get("gsrsearch", ""))
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "202": _commons_page(
                                202, "RBI_HQ.jpg", width=2400, height=1600
                            )
                        }
                    }
                },
            )
        return httpx.Response(404)

    c2 = httpx.Client(transport=httpx.MockTransport(_handler_fallback))
    hits2 = search_public_domain_wikimedia(
        "Reserve Bank of India Mumbai",
        aspect="16x9",
        min_width=1080,
        min_height=600,
        http_client=c2,
    )
    assert len(hits2) == 1
    assert hits2[0].provider_asset_id == "202"
    assert seen_gsr == ["Reserve Bank of India Mumbai filetype:bitmap"]

    # Direct _search_wikimedia_commons appends filetype:bitmap.
    c3 = httpx.Client(transport=httpx.MockTransport(_handler_fallback))
    seen_gsr.clear()
    _search_wikimedia_commons(
        "ISRO launch pad", aspect="16x9", min_width=1080, min_height=600, http_client=c3
    )
    assert seen_gsr == ["ISRO launch pad filetype:bitmap"]
