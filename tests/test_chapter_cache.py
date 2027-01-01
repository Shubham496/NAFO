"""Unit tests for Task 14.2a: content-hashed chapter cache & selective rebuild."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

from src.assembler.captions import BeatSlot
from src.assembler.chapter_cache import (
    CHAPTER_HASHES_FILENAME,
    compute_chapter_hash,
    load_chapter_hashes,
    parse_only_chapters,
    render_chapters_with_cache,
)
from src.config_loader import AppConfig, load_config
from src.pipeline import PipelineStageRunners, build_arg_parser, run_pipeline
from src.schemas import (
    BeatTiming,
    EpisodeScript,
    ScriptBeat,
    StorySourceRef,
    VisualAsset,
)


def _cfg(tmp_path: Path) -> AppConfig:
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    return load_config(env_file=env_file).model_copy(update={"project_root": tmp_path})


def _make_slot(
    tmp_path: Path,
    beat_id: str,
    *,
    img_name: str,
    img_bytes: bytes = b"img-a",
    duration: float = 4.0,
    narration: str = "Ye ek test khabar hai.",
    on_screen_text: str = "Test Headline",
) -> BeatSlot:
    img_path = tmp_path / img_name
    img_path.write_bytes(img_bytes)
    beat = ScriptBeat(
        beat_id=beat_id,
        story_id="s1",
        section="story",
        chapter_title=f"Chapter {beat_id}",
        narration=narration,
        on_screen_text=on_screen_text,
        visual_type="stock_photo",
        visual_query="indian parliament",
        on_screen_source="Source: The Hindu",
        source_url="https://example.com/1",
    )
    timing = BeatTiming(
        beat_id=beat_id,
        audio_path=str(tmp_path / f"{beat_id}.wav"),
        duration_sec=duration,
        tts_model="gemini-3.8-flash-tts",
        visual_asset=VisualAsset(
            beat_id=beat_id,
            local_path=str(img_path),
            provider="unsplash",
            license="Unsplash License",
            source_url="https://unsplash.com/photos/x",
            width=1920,
            height=1080,
        ),
    )
    return BeatSlot(
        beat_index=0,
        beat=beat,
        timing=timing,
        start_sec=0.0,
        speech_end_sec=duration,
        slot_duration_sec=duration,
    )


def _make_script(slots: list[BeatSlot]) -> EpisodeScript:
    return EpisodeScript(
        run_date=date(2027, 1, 1),
        approved=True,
        episode_title="Cache Test",
        stories_used=[
            StorySourceRef(
                story_id="s1",
                title="Story 1",
                source_name="The Hindu",
                url="https://example.com/1",
            )
        ],
        beats=[s.beat for s in slots],
    )


def _fake_theme() -> SimpleNamespace:
    return SimpleNamespace(name="nafo_cobalt_redesign")


def test_parse_only_chapters_normalizes_formats() -> None:
    assert parse_only_chapters(None) is None
    assert parse_only_chapters("") is None
    assert parse_only_chapters("ch_00, 3, CH_7") == {"ch_00", "ch_03", "ch_07"}


def test_compute_chapter_hash_tracks_visual_and_timing_changes(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    slot = _make_slot(tmp_path, "beat_00", img_name="a.jpg", img_bytes=b"v1")
    script = _make_script([slot])
    h_base = compute_chapter_hash(
        [slot],
        0,
        script=script,
        cfg=cfg,
        theme=_fake_theme(),  # type: ignore[arg-type]
        template={"encoding": {"target_bitrate": "2500k"}},
        encoder="libx264",
    )

    # Narration wording alone (same duration) does not alter pixels.
    slot_narr = _make_slot(
        tmp_path, "beat_00", img_name="a.jpg", img_bytes=b"v1", narration="Alag text"
    )
    h_narr = compute_chapter_hash(
        [slot_narr],
        0,
        script=script,
        cfg=cfg,
        theme=_fake_theme(),  # type: ignore[arg-type]
        template={"encoding": {"target_bitrate": "2500k"}},
        encoder="libx264",
    )
    assert h_base == h_narr

    # Image bytes change invalidates hash.
    slot_img = _make_slot(tmp_path, "beat_00", img_name="a.jpg", img_bytes=b"v2")
    h_img = compute_chapter_hash(
        [slot_img],
        0,
        script=script,
        cfg=cfg,
        theme=_fake_theme(),  # type: ignore[arg-type]
        template={"encoding": {"target_bitrate": "2500k"}},
        encoder="libx264",
    )
    assert h_img != h_base

    # Duration change invalidates hash.
    slot_dur = _make_slot(
        tmp_path, "beat_00", img_name="a.jpg", img_bytes=b"v1", duration=5.5
    )
    h_dur = compute_chapter_hash(
        [slot_dur],
        0,
        script=script,
        cfg=cfg,
        theme=_fake_theme(),  # type: ignore[arg-type]
        template={"encoding": {"target_bitrate": "2500k"}},
        encoder="libx264",
    )
    assert h_dur != h_base


def test_render_chapters_with_cache_reuse_invalidate_and_only(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    render_dir = tmp_path / "render"
    s0 = _make_slot(tmp_path, "beat_00", img_name="c0.jpg", img_bytes=b"c0-v1")
    s1 = _make_slot(tmp_path, "beat_01", img_name="c1.jpg", img_bytes=b"c1-v1")
    script = _make_script([s0, s1])
    rendered_idxs: list[int] = []

    def _fake_render(_chap, idx: int, *, render_dir: Path, **_kw) -> Path:
        rendered_idxs.append(idx)
        render_dir.mkdir(parents=True, exist_ok=True)
        out = render_dir / f"chapter_{idx:02d}.mp4"
        out.write_bytes(f"mp4-{idx}-{len(rendered_idxs)}".encode("utf-8"))
        return out

    # 1. Cold full render populates chapter_hashes.json.
    mp4s, reused, rendered = render_chapters_with_cache(
        [[s0], [s1]],
        render_dir=render_dir,
        script=script,
        cfg=cfg,
        theme=_fake_theme(),  # type: ignore[arg-type]
        template={},
        encoder="libx264",
        render_fn=_fake_render,
    )
    assert (reused, rendered) == (0, 2)
    assert len(mp4s) == 2
    assert (render_dir / CHAPTER_HASHES_FILENAME).is_file()
    assert set(load_chapter_hashes(render_dir).keys()) == {"ch_00", "ch_01"}

    # 2. Clean rerun with reuse_chapters=True skips all renders.
    rendered_idxs.clear()
    _, reused, rendered = render_chapters_with_cache(
        [[s0], [s1]],
        render_dir=render_dir,
        script=script,
        cfg=cfg,
        theme=_fake_theme(),  # type: ignore[arg-type]
        template={},
        encoder="libx264",
        render_fn=_fake_render,
        reuse_chapters=True,
    )
    assert (reused, rendered) == (2, 0)
    assert rendered_idxs == []

    # 3. Changing only chapter 1 image invalidates only ch_01.
    s1_new = _make_slot(tmp_path, "beat_01", img_name="c1.jpg", img_bytes=b"c1-v2")
    _, reused, rendered = render_chapters_with_cache(
        [[s0], [s1_new]],
        render_dir=render_dir,
        script=script,
        cfg=cfg,
        theme=_fake_theme(),  # type: ignore[arg-type]
        template={},
        encoder="libx264",
        render_fn=_fake_render,
        reuse_chapters=True,
    )
    assert (reused, rendered) == (1, 1)
    assert rendered_idxs == [1]

    # 4. --only-chapters ch_00 forces ch_00 and reuses ch_01 even with drifted ch_01.
    rendered_idxs.clear()
    s1_drift = _make_slot(tmp_path, "beat_01", img_name="c1.jpg", img_bytes=b"c1-v3")
    _, reused, rendered = render_chapters_with_cache(
        [[s0], [s1_drift]],
        render_dir=render_dir,
        script=script,
        cfg=cfg,
        theme=_fake_theme(),  # type: ignore[arg-type]
        template={},
        encoder="libx264",
        render_fn=_fake_render,
        only_chapters={"ch_00"},
    )
    assert (reused, rendered) == (1, 1)
    assert rendered_idxs == [0]

    # 5. Missing chapter MP4 is still rendered even when omitted from only_chapters.
    rendered_idxs.clear()
    (render_dir / "chapter_01.mp4").unlink()
    _, reused, rendered = render_chapters_with_cache(
        [[s0], [s1_drift]],
        render_dir=render_dir,
        script=script,
        cfg=cfg,
        theme=_fake_theme(),  # type: ignore[arg-type]
        template={},
        encoder="libx264",
        render_fn=_fake_render,
        only_chapters={"ch_00"},
    )
    assert (reused, rendered) == (0, 2)
    assert rendered_idxs == [0, 1]


def test_pipeline_cli_threads_chapter_cache_flags(tmp_path: Path) -> None:
    parser = build_arg_parser()
    args = parser.parse_args(
        ["render", "--reuse-chapters", "--only-chapters", "ch_00,3"]
    )
    assert args.reuse_chapters is True
    assert parse_only_chapters(args.only_chapters) == {"ch_00", "ch_03"}

    cfg = _cfg(tmp_path)
    seen: dict[str, object] = {}

    def _fake_assemble(**kwargs):
        seen.update(kwargs)
        out = kwargs["output_dir"]
        return (
            SimpleNamespace(total_duration_sec=4.0, encoder="libx264"),
            out / "final.mp4",
            out / "captions.srt",
        )

    def _fake_thumb(**kwargs):
        return kwargs["output_dir"] / "thumbnail.png", None

    run_pipeline(
        cfg,
        target="render",
        run_date=date(2027, 1, 1),
        reuse_chapters=True,
        only_chapters={"ch_00", "ch_03"},
        allow_unapproved=True,
        runners=PipelineStageRunners(
            assemble_fn=_fake_assemble,
            thumbnail_fn=_fake_thumb,
        ),
    )
    assert seen["reuse_chapters"] is True
    assert seen["only_chapters"] == {"ch_00", "ch_03"}
