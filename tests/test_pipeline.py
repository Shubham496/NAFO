"""Unit tests for Stage 6 Task 6.1 pipeline CLI orchestrator."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
import threading
from types import SimpleNamespace

import pytest

from src.config_loader import AppConfig, load_config
from src.pipeline import (
    PipelineStageRunners,
    main,
    run_pipeline,
)
from src.run_log import RunLogDB
from src.schemas import (
    BeatTiming,
    EpisodeManifest,
    EpisodeScript,
    ScriptBeat,
    StoriesBundle,
    StoryItem,
    StorySourceRef,
    VisualAsset,
)


def _isolated_cfg(tmp_path: Path) -> AppConfig:
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    cfg = load_config(env_file=env_file)
    return cfg.model_copy(update={"project_root": tmp_path})


def _make_fake_runners(
    calls: list[str], *, approved_on_generate: bool = False
) -> PipelineStageRunners:
    run_dt = date(2026, 12, 18)

    def _gather(cfg: AppConfig, *, run_date: date, fetch_full_text: bool):
        calls.append(f"gather:{run_date.isoformat()}:{fetch_full_text}")
        ep_dir = cfg.project_root / "output" / run_date.isoformat()
        ep_dir.mkdir(parents=True, exist_ok=True)
        path = ep_dir / "stories.json"
        bundle = StoriesBundle(
            run_date=run_date,
            cutoff_utc=datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc),
            stories=[
                StoryItem(
                    id="s1_story",
                    title="Headline",
                    source_name="The Hindu",
                    url="https://example.com/1",
                    published_at=datetime(2026, 12, 18, 5, 0, tzinfo=timezone.utc),
                )
            ],
        )
        path.write_text(bundle.model_dump_json(), encoding="utf-8")
        return bundle, path

    def _script(*, stories_path: Path, cfg: AppConfig, output_dir: Path, story_count):
        calls.append(f"script:{story_count}")
        script = EpisodeScript(
            run_date=run_dt,
            approved=approved_on_generate,
            episode_title="Test Episode",
            stories_used=[
                StorySourceRef(
                    story_id="s1_story",
                    title="Headline",
                    source_name="The Hindu",
                    url="https://example.com/1",
                )
            ],
            beats=[
                ScriptBeat(
                    beat_id="beat_00",
                    story_id="s1_story",
                    section="story",
                    chapter_title="Story 1",
                    narration="मुख्य खबर अपडेट।",
                    on_screen_text="Headline Update",
                    visual_type="stock_photo",
                    visual_query="cargo port",
                    on_screen_source="Source: The Hindu",
                    source_url="https://example.com/1",
                )
            ],
        )
        sp = output_dir / "script.json"
        mp = output_dir / "metadata.json"
        sp.write_text(script.model_dump_json(), encoding="utf-8")
        mp.write_text("{}", encoding="utf-8")
        return script, SimpleNamespace(title="NAFO: Test Episode"), sp, mp

    def _approve(script_path: Path, *, approve=None, **_kwargs):
        calls.append(f"approve:{approve}")
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
        script.approved = True if approve is True else script.approved
        script_path.write_text(script.model_dump_json(), encoding="utf-8")
        return script

    def _tts(*, script_path: Path, cfg: AppConfig, output_dir: Path, **kwargs):
        calls.append(
            f"tts:{kwargs.get('allow_unapproved')}:{kwargs.get('allow_english')}"
        )
        timings_path = output_dir / "audio" / "timings.json"
        report = SimpleNamespace(
            beats=[SimpleNamespace(beat_id="beat_00")],
            total_duration_sec=4.2,
            voice_id="Puck",
        )
        return report, timings_path

    def _visuals(*, script_path: Path, cfg: AppConfig, output_dir: Path, **kwargs):
        calls.append(f"visuals:{kwargs.get('allow_unapproved')}")
        return (
            [SimpleNamespace(beat_id="beat_00")],
            None,
            output_dir / "visuals" / "visuals.json",
        )

    def _assemble(*, script_path: Path, cfg: AppConfig, output_dir: Path, **kwargs):
        calls.append(f"assemble:{kwargs.get('preferred_encoder')}")
        manifest = EpisodeManifest(
            run_date=run_dt,
            encoder=kwargs.get("preferred_encoder", "h264_amf"),
            total_duration_sec=4.2,
            beats=[
                BeatTiming(
                    beat_id="beat_00",
                    audio_path=str(output_dir / "audio" / "beat_00.wav"),
                    duration_sec=4.2,
                    visual_asset=VisualAsset(
                        beat_id="beat_00",
                        local_path=str(output_dir / "visuals" / "beat_00.png"),
                        provider="local_card",
                        license="Original Branded Card",
                        source_url="local",
                        width=1920,
                        height=1080,
                    ),
                )
            ],
        )
        return manifest, output_dir / "final.mp4", output_dir / "captions.srt"

    def _thumbnail(*, script_path: Path, cfg: AppConfig, output_dir: Path, **kwargs):
        calls.append(f"thumbnail:{kwargs.get('layout')}")
        return output_dir / "thumbnail.png", None

    return PipelineStageRunners(
        gather_fn=_gather,
        script_fn=_script,
        approve_fn=_approve,
        tts_fn=_tts,
        visuals_fn=_visuals,
        assemble_fn=_assemble,
        thumbnail_fn=_thumbnail,
    )


def test_single_stage_runs_dispatch_cleanly(tmp_path: Path) -> None:
    """Single-stage runs execute only the requested stage with right args."""
    cfg = _isolated_cfg(tmp_path)
    calls: list[str] = []
    runners = _make_fake_runners(calls)
    target_date = date(2026, 12, 18)

    res_gather = run_pipeline(
        cfg,
        target="gather",
        run_date=target_date,
        fetch_full_text=True,
        runners=runners,
    )
    assert res_gather.executed_stages == ["gather"]
    assert "stories" in res_gather.artifacts

    res_render = run_pipeline(
        cfg,
        target="render",
        run_date=target_date,
        preferred_encoder="libx264",
        thumbnail_layout="hero",
        allow_unapproved=True,
        runners=runners,
    )
    assert res_render.executed_stages == ["render"]
    assert {"video", "captions", "thumbnail"} <= set(res_render.artifacts)
    assert calls == [
        "gather:2026-12-18:True",
        "assemble:libx264",
        "thumbnail:hero",
    ]


def test_full_daily_run_respects_human_gate_and_completes_when_approved(
    tmp_path: Path,
) -> None:
    """Daily run halts when script is unapproved, and completes with approve=True."""
    cfg = _isolated_cfg(tmp_path)
    target_date = date(2026, 12, 18)

    halted_calls: list[str] = []
    halted_res = run_pipeline(
        cfg,
        target="all",
        run_date=target_date,
        approve=False,
        runners=_make_fake_runners(halted_calls),
    )
    assert halted_res.halted_for_approval is True
    assert halted_res.executed_stages == ["gather", "script"]
    assert halted_calls == ["gather:2026-12-18:False", "script:None"]

    full_calls: list[str] = []
    full_res = run_pipeline(
        cfg,
        target="all",
        run_date=target_date,
        story_count=4,
        approve=True,
        runners=_make_fake_runners(full_calls),
    )
    assert full_res.halted_for_approval is False
    assert full_res.executed_stages == [
        "gather",
        "script",
        "tts",
        "visuals",
        "render",
    ]
    assert full_calls[:3] == [
        "gather:2026-12-18:False",
        "script:4",
        "approve:True",
    ]
    assert set(full_calls[3:5]) == {"tts:False:False", "visuals:False"}
    assert full_calls[5:] == [
        "assemble:h264_amf",
        "thumbnail:auto",
    ]


def test_pipeline_cli_parses_positional_flag_and_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CLI supports positional stage, --stage flag, --date, and gate exit code 2."""
    cfg = _isolated_cfg(tmp_path)
    calls: list[str] = []
    runners = _make_fake_runners(calls)

    monkeypatch.setattr("src.pipeline.load_config", lambda: cfg)
    monkeypatch.setattr("src.pipeline.PipelineStageRunners", lambda: runners)

    rc_gather = main(["gather", "--date", "2026-12-18"])
    assert rc_gather == 0

    rc_halt = main(["run", "--date", "2026-12-18"])
    assert rc_halt == 2

    rc_stage = main(
        ["--stage", "visuals", "--date", "2026-12-18", "--allow-unapproved"]
    )
    assert rc_stage == 0

    with pytest.raises(ValueError, match="Conflicting stages"):
        main(["gather", "--stage", "render", "--date", "2026-12-18"])

    ig_res = run_pipeline(
        cfg,
        target="render",
        run_date=date(2026, 12, 18),
        style_preset="mews_9x16",
        allow_unapproved=True,
        runners=runners,
    )
    assert Path(ig_res.episode_dir).name == "instagram"


def test_pipeline_dispatches_qa_stage_and_flag(tmp_path: Path) -> None:
    """Pipeline runs standalone 'qa' stage and post-render --qa hook."""
    cfg = _isolated_cfg(tmp_path)
    calls: list[str] = []
    runners = _make_fake_runners(calls)

    def _qa(episode_dir: Path, _cfg: AppConfig, **kwargs):
        calls.append(f"qa:{episode_dir.name}:{kwargs.get('allow_unapproved')}")
        report_path = episode_dir / "qa_report.json"
        return (
            SimpleNamespace(
                episode_dir=str(episode_dir),
                passed=True,
                errors=[],
                checks=[],
            ),
            report_path,
        )

    runners.qa_fn = _qa
    res_qa = run_pipeline(
        cfg,
        target="qa",
        run_date=date(2026, 12, 18),
        allow_unapproved=True,
        runners=runners,
    )
    assert res_qa.executed_stages == ["qa"]
    assert "qa_report" in res_qa.artifacts

    res_render_qa = run_pipeline(
        cfg,
        target="render",
        run_date=date(2026, 12, 18),
        allow_unapproved=True,
        run_qa=True,
        runners=runners,
    )
    assert res_render_qa.executed_stages == ["render", "qa"]
    assert calls[-1] == "qa:2026-12-18:True"


def test_pipeline_dispatches_upload_stage(tmp_path: Path) -> None:
    """Pipeline dispatches 'upload' stage with schedule/dry_run arguments."""
    cfg = _isolated_cfg(tmp_path)
    calls: list[str] = []
    runners = _make_fake_runners(calls)

    def _upload(episode_dir: Path, _cfg: AppConfig, **kwargs):
        calls.append(
            f"upload:{episode_dir.name}:{kwargs.get('schedule')}:"
            f"{kwargs.get('dry_run')}"
        )
        receipt = episode_dir / "upload_result.json"
        return (
            SimpleNamespace(
                video_id="DRY_RUN",
                privacy_status="private",
                publish_at="2026-12-18T19:00:00+05:30",
            ),
            receipt,
        )

    runners.upload_fn = _upload
    res_up = run_pipeline(
        cfg,
        target="upload",
        run_date=date(2026, 12, 18),
        schedule_upload=True,
        dry_run=True,
        allow_unapproved=True,
        runners=runners,
    )
    assert res_up.executed_stages == ["upload"]
    assert "upload_result" in res_up.artifacts
    assert calls[-1] == "upload:2026-12-18:True:True"


def test_pipeline_cli_mode_production_vs_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CLI --mode test uses short test profile; production defaults to full text."""
    cfg = _isolated_cfg(tmp_path)
    calls: list[str] = []
    runners = _make_fake_runners(calls)

    monkeypatch.setattr("src.pipeline.load_config", lambda: cfg)
    monkeypatch.setattr("src.pipeline.PipelineStageRunners", lambda: runners)

    assert main(["gather", "--date", "2026-12-18", "--mode", "test"]) == 0
    assert calls[-1] == "gather:2026-12-18:False"

    assert main(["gather", "--date", "2026-12-18", "--mode", "production"]) == 0
    assert calls[-1] == "gather:2026-12-18:True"


def test_pipeline_reuse_script_skips_gather_and_forwards_force_tts(
    tmp_path: Path,
) -> None:
    """--reuse-script skips gather/script when script.json exists."""
    cfg = _isolated_cfg(tmp_path)
    calls: list[str] = []
    runners = _make_fake_runners(calls)

    def _tts_capture(*, script_path: Path, cfg: AppConfig, output_dir: Path, **kwargs):
        calls.append(f"tts:force={kwargs.get('force', False)}")
        return (
            SimpleNamespace(
                beats=[SimpleNamespace(beat_id="beat_00")],
                total_duration_sec=4.2,
                voice_id="Puck",
            ),
            output_dir / "audio" / "timings.json",
        )

    runners.tts_fn = _tts_capture
    ep_dir = tmp_path / "output" / "2026-12-18"
    ep_dir.mkdir(parents=True)
    approved_script = EpisodeScript(
        run_date=date(2026, 12, 18),
        approved=True,
        episode_title="Cached Script",
        stories_used=[
            StorySourceRef(
                story_id="s1_story",
                title="Headline",
                source_name="The Hindu",
                url="https://example.com/1",
            )
        ],
        beats=[
            ScriptBeat(
                beat_id="beat_00",
                story_id="s1_story",
                section="story",
                chapter_title="Story 1",
                narration="मुख्य खबर अपडेट।",
                on_screen_text="Headline Update",
                visual_type="stock_photo",
                visual_query="cargo port",
                on_screen_source="Source: The Hindu",
                source_url="https://example.com/1",
            )
        ],
    )
    (ep_dir / "script.json").write_text(
        approved_script.model_dump_json(), encoding="utf-8"
    )

    res = run_pipeline(
        cfg,
        target="all",
        run_date=date(2026, 12, 18),
        reuse_script=True,
        force_tts=True,
        runners=runners,
    )
    assert res.executed_stages == ["tts", "visuals", "render"]
    assert set(calls[:2]) == {"tts:force=True", "visuals:False"}
    assert calls[2:] == [
        "assemble:h264_amf",
        "thumbnail:auto",
    ]


def test_pipeline_dispatches_social_stage_and_flag(tmp_path: Path) -> None:
    """Pipeline runs 'social' standalone or via --social after render."""
    cfg = _isolated_cfg(tmp_path)
    calls: list[str] = []
    runners = _make_fake_runners(calls)

    def _social(script_path: Path, _cfg: AppConfig, **kwargs):
        calls.append(
            f"social:{script_path.parent.name}:{kwargs.get('allow_unapproved')}"
        )
        rp = script_path.parent / "social" / "social_export.json"
        return SimpleNamespace(shorts=[1], posts=[1]), rp

    runners.social_fn = _social
    runners.qa_fn = lambda ep_dir, _cfg, **kwargs: (
        SimpleNamespace(
            passed=True,
            episode_dir=str(ep_dir),
            checks=[],
            errors=[],
            warnings=[],
        ),
        ep_dir / "qa_report.json",
    )

    res_only = run_pipeline(
        cfg,
        target="social",
        run_date=date(2026, 12, 18),
        allow_unapproved=True,
        runners=runners,
    )
    assert res_only.executed_stages == ["social"]
    assert "social_export" in res_only.artifacts
    assert calls[-1] == "social:2026-12-18:True"

    res_combo = run_pipeline(
        cfg,
        target="render",
        run_date=date(2026, 12, 18),
        allow_unapproved=True,
        run_social=True,
        run_qa=True,
        runners=runners,
    )
    assert res_combo.executed_stages == ["render", "social", "qa"]


def test_pipeline_rejects_upload_flags_without_upload_stage(tmp_path: Path) -> None:
    """Upload-only CLI flags fail loudly unless target='upload'."""
    cfg = _isolated_cfg(tmp_path)
    runners = _make_fake_runners([])

    with pytest.raises(ValueError, match="--schedule-upload"):
        run_pipeline(
            cfg,
            target="all",
            run_date=date(2026, 12, 18),
            schedule_upload=True,
            runners=runners,
        )

    with pytest.raises(ValueError, match="--publish-at"):
        run_pipeline(
            cfg,
            target="render",
            run_date=date(2026, 12, 18),
            publish_at="2026-12-18T19:00:00+05:30",
            allow_unapproved=True,
            runners=runners,
        )

    with pytest.raises(ValueError, match="--dry-run"):
        run_pipeline(
            cfg,
            target="all",
            run_date=date(2026, 12, 18),
            dry_run=True,
            runners=runners,
        )


def test_pipeline_runs_tts_and_visuals_concurrently_and_logs_on_main_thread(
    tmp_path: Path,
) -> None:
    """When both tts and visuals run, they overlap in parallel and log safely."""
    cfg = _isolated_cfg(tmp_path)
    calls: list[str] = []
    runners = _make_fake_runners(calls)
    barrier = threading.Barrier(2, timeout=3.0)

    def _tts(*, script_path: Path, cfg: AppConfig, output_dir: Path, **kwargs):
        barrier.wait()
        return (
            SimpleNamespace(
                beats=[SimpleNamespace(beat_id="beat_00")],
                total_duration_sec=4.2,
                voice_id="Puck",
            ),
            output_dir / "audio" / "timings.json",
        )

    def _visuals(*, script_path: Path, cfg: AppConfig, output_dir: Path, **kwargs):
        barrier.wait()
        return (
            [SimpleNamespace(beat_id="beat_00")],
            None,
            output_dir / "visuals" / "visuals.json",
        )

    runners.tts_fn = _tts
    runners.visuals_fn = _visuals

    with RunLogDB(tmp_path / "logs" / "run_logs.db") as run_log:
        res = run_pipeline(
            cfg,
            target="all",
            run_date=date(2026, 12, 18),
            approve=True,
            runners=runners,
            run_log=run_log,
        )
        rows = run_log.recent_logs(limit=20, episode_date="2026-12-18")

    assert res.executed_stages == ["gather", "script", "tts", "visuals", "render"]
    assert {"timings", "visuals"} <= set(res.artifacts)
    stage_rows = {r["action"]: r for r in rows if r["category"] == "pipeline_stage"}
    assert stage_rows["tts"]["status"] == "success"
    assert stage_rows["visuals"]["status"] == "success"
    assert '"concurrent_with": "visuals"' in stage_rows["tts"]["details_json"]
    assert '"concurrent_with": "tts"' in stage_rows["visuals"]["details_json"]


def test_pipeline_concurrent_tts_visuals_propagates_error_and_logs_both(
    tmp_path: Path,
) -> None:
    """If visuals fails while tts succeeds, run fails loudly and logs both stages."""
    cfg = _isolated_cfg(tmp_path)
    calls: list[str] = []
    runners = _make_fake_runners(calls)

    def _visuals_fail(**_kwargs):
        raise RuntimeError("stock provider boom")

    runners.visuals_fn = _visuals_fail

    with RunLogDB(tmp_path / "logs" / "run_logs.db") as run_log:
        with pytest.raises(RuntimeError, match="stock provider boom"):
            run_pipeline(
                cfg,
                target="all",
                run_date=date(2026, 12, 18),
                approve=True,
                runners=runners,
                run_log=run_log,
            )
        rows = run_log.recent_logs(limit=20, episode_date="2026-12-18")
        runs = run_log.recent_runs(limit=1)

    stage_rows = {r["action"]: r for r in rows if r["category"] == "pipeline_stage"}
    assert stage_rows["tts"]["status"] == "success"
    assert stage_rows["visuals"]["status"] == "failed"
    assert "stock provider boom" in (stage_rows["visuals"]["error_message"] or "")
    assert runs[0]["status"] == "failed"


def _make_disk_writing_runners(calls: list[str], *, approved: bool = True):
    """Fake runners that actually materialize artifact files for resume tests."""
    base = _make_fake_runners(calls, approved_on_generate=approved)

    def _tts(*, script_path: Path, cfg: AppConfig, output_dir: Path, **kwargs):
        calls.append("tts")
        timings_path = output_dir / "audio" / "timings.json"
        timings_path.parent.mkdir(parents=True, exist_ok=True)
        timings_path.write_text("{}", encoding="utf-8")
        return (
            SimpleNamespace(
                beats=[SimpleNamespace(beat_id="beat_00")],
                total_duration_sec=4.2,
                voice_id="Puck",
            ),
            timings_path,
        )

    def _visuals(*, script_path: Path, cfg: AppConfig, output_dir: Path, **kwargs):
        from src.schemas import VisualsManifest

        calls.append("visuals")
        vis_path = output_dir / "visuals" / "visuals.json"
        vis_path.parent.mkdir(parents=True, exist_ok=True)
        asset = VisualAsset(
            beat_id="beat_00",
            local_path=str(output_dir / "visuals" / "beat_00.png"),
            provider="unsplash",
            license="Unsplash License",
            source_url="https://unsplash.com/photos/beat_00",
            width=1920,
            height=1080,
        )
        manifest = VisualsManifest(
            run_date=date.fromisoformat(output_dir.name),
            assets=[asset],
        )
        vis_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        return ([asset], manifest, vis_path)

    def _assemble(*, script_path: Path, cfg: AppConfig, output_dir: Path, **kwargs):
        manifest, video_path, srt_path = base.assemble_fn(
            script_path=script_path, cfg=cfg, output_dir=output_dir, **kwargs
        )
        (output_dir / "manifest.json").write_text("{}", encoding="utf-8")
        video_path.write_bytes(b"mp4")
        srt_path.write_text("", encoding="utf-8")
        return manifest, video_path, srt_path

    def _thumbnail(*, script_path: Path, cfg: AppConfig, output_dir: Path, **kwargs):
        calls.append("thumbnail")
        thumb_path = output_dir / "thumbnail.png"
        thumb_path.write_bytes(b"png")
        return thumb_path, None

    return PipelineStageRunners(
        gather_fn=base.gather_fn,
        script_fn=base.script_fn,
        approve_fn=base.approve_fn,
        tts_fn=_tts,
        visuals_fn=_visuals,
        assemble_fn=_assemble,
        thumbnail_fn=_thumbnail,
    )


def test_quota_failure_persists_run_json_and_resumes_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """429 TTS failure stops cleanly without English fallback; auto resume works."""
    from src.run_state import load_run_state

    cfg = _isolated_cfg(tmp_path)
    target_date = date(2026, 12, 18)
    ep_dir = tmp_path / "output" / target_date.isoformat()

    calls: list[str] = []
    runners = _make_disk_writing_runners(calls, approved=True)

    def _tts_quota_fail(**_kwargs):
        calls.append("tts_fail")
        raise RuntimeError("429 RESOURCE_EXHAUSTED: all TTS models exhausted quota")

    runners.tts_fn = _tts_quota_fail
    with pytest.raises(RuntimeError, match="RESOURCE_EXHAUSTED"):
        run_pipeline(cfg, target="all", run_date=target_date, runners=runners)

    out = capsys.readouterr().out
    assert "No English audio fallback was used" in out
    assert "--resume-from tts --date 2026-12-18" in out

    state = load_run_state(ep_dir)
    assert state is not None
    assert state.language_mode == cfg.channel.audio.language_mode
    assert state.stages["gather"].status == "done"
    assert state.stages["script"].status == "done"
    assert state.stages["visuals"].status == "done"
    assert state.stages["tts"].status == "failed"
    assert state.stages["tts"].failure_kind == "quota_exhausted"
    assert state.stages["render"].status == "pending"

    resume_calls: list[str] = []
    resume_runners = _make_disk_writing_runners(resume_calls, approved=True)
    res = run_pipeline(
        cfg,
        target="all",
        run_date=target_date,
        resume_from="auto",
        runners=resume_runners,
    )
    assert res.skipped_stages == ["gather", "script", "visuals"]
    assert res.executed_stages == ["tts", "render"]
    assert resume_calls == ["tts", "assemble:h264_amf", "thumbnail"]


def test_resume_invalidates_on_input_or_config_change_and_keeps_gate(
    tmp_path: Path,
) -> None:
    """Changed script.json or config invalidates downstream; approval gate holds."""
    cfg = _isolated_cfg(tmp_path)
    target_date = date(2026, 12, 18)
    ep_dir = tmp_path / "output" / target_date.isoformat()

    calls1: list[str] = []
    run_pipeline(
        cfg,
        target="all",
        run_date=target_date,
        runners=_make_disk_writing_runners(calls1, approved=True),
    )

    # 1. Nothing changed -> all 5 core stages are skipped cleanly.
    calls_noop: list[str] = []
    res_noop = run_pipeline(
        cfg,
        target="all",
        run_date=target_date,
        resume_from="auto",
        runners=_make_disk_writing_runners(calls_noop, approved=True),
    )
    assert res_noop.executed_stages == []
    assert res_noop.skipped_stages == ["gather", "script", "tts", "visuals", "render"]
    assert calls_noop == []

    # 2. Editing script.json invalidates tts, visuals, render (keeps gather/script).
    script_path = ep_dir / "script.json"
    edited = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    edited.episode_title = "Edited Title"
    script_path.write_text(edited.model_dump_json(), encoding="utf-8")

    calls_edited: list[str] = []
    res_edited = run_pipeline(
        cfg,
        target="all",
        run_date=target_date,
        resume_from="auto",
        runners=_make_disk_writing_runners(calls_edited, approved=True),
    )
    assert res_edited.skipped_stages == ["gather", "script"]
    assert res_edited.executed_stages == ["tts", "visuals", "render"]

    # 3. Unapproved script still halts --resume-from tts unless allow_unapproved=True.
    edited.approved = False
    script_path.write_text(edited.model_dump_json(), encoding="utf-8")
    calls_gate: list[str] = []
    res_gate = run_pipeline(
        cfg,
        target="all",
        run_date=target_date,
        resume_from="tts",
        runners=_make_disk_writing_runners(calls_gate, approved=False),
    )
    assert res_gate.halted_for_approval is True
    assert calls_gate == []

    # 4. Config/language change invalidates all stages under --resume-from auto.
    edited.approved = True
    script_path.write_text(edited.model_dump_json(), encoding="utf-8")
    new_audio = cfg.channel.audio.model_copy(update={"target_lufs": -16.0})
    new_channel = cfg.channel.model_copy(update={"audio": new_audio})
    cfg_changed = cfg.model_copy(update={"channel": new_channel})

    calls_cfg: list[str] = []
    res_cfg = run_pipeline(
        cfg_changed,
        target="all",
        run_date=target_date,
        resume_from="auto",
        runners=_make_disk_writing_runners(calls_cfg, approved=True),
    )
    assert res_cfg.skipped_stages == []
    assert res_cfg.executed_stages == ["gather", "script", "tts", "visuals", "render"]


def test_resume_from_rejects_non_all_target(tmp_path: Path) -> None:
    """--resume-from raises ValueError when combined with a single-stage target."""
    cfg = _isolated_cfg(tmp_path)
    with pytest.raises(ValueError, match="requires target 'all'"):
        run_pipeline(
            cfg,
            target="render",
            run_date=date(2026, 12, 18),
            resume_from="tts",
            runners=_make_fake_runners([]),
        )


def test_cleanup_output_dirs_dry_run_and_protects_samples(tmp_path: Path) -> None:
    """T-F3: dry-run by default, protects samples/design_kit, deletes only old dates."""
    from src.run_state import cleanup_output_dirs

    out_root = tmp_path / "output"
    old_dir = out_root / "2026-12-01"
    edge_dir = out_root / "2026-12-14"
    new_dir = out_root / "2026-12-27"
    samples_dir = out_root / "samples"
    kit_dir = out_root / "design_kit"
    notes_dir = out_root / "misc_notes"
    for d in (old_dir, edge_dir, new_dir, samples_dir, kit_dir, notes_dir):
        d.mkdir(parents=True, exist_ok=True)
        (d / "marker.txt").write_text("ok", encoding="utf-8")

    # Dry-run: finds only 2026-12-01 (strictly < 2026-12-28 - 14d = 2026-12-14)
    found = cleanup_output_dirs(
        out_root, keep_days=14, today=date(2026, 12, 28), apply=False
    )
    assert found == [old_dir]
    assert old_dir.is_dir()

    # Apply: deletes only old_dir, preserves edge_dir, new_dir, samples, design_kit.
    deleted = cleanup_output_dirs(
        out_root, keep_days=14, today=date(2026, 12, 28), apply=True
    )
    assert deleted == [old_dir]
    assert not old_dir.exists()
    for kept in (edge_dir, new_dir, samples_dir, kit_dir, notes_dir):
        assert kept.is_dir()

    with pytest.raises(ValueError, match="keep_days"):
        cleanup_output_dirs(out_root, keep_days=-1)


def test_pipeline_runs_social_and_qa_concurrently_and_logs_on_main_thread(
    tmp_path: Path,
) -> None:
    """Task 9.6: social and qa overlap safely with deterministic order & main-thread."""
    cfg = _isolated_cfg(tmp_path)
    target_date = date(2026, 12, 18)
    calls: list[str] = []
    runners = _make_disk_writing_runners(calls, approved=True)

    barrier = threading.Barrier(2, timeout=5.0)
    main_tid = threading.get_ident()
    worker_tids: dict[str, int] = {}

    def _social(*_args, **kwargs):
        worker_tids["social"] = threading.get_ident()
        barrier.wait()
        sp = kwargs["output_dir"] / "social" / "social_export.json"
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text("{}", encoding="utf-8")
        return SimpleNamespace(shorts=[], posts=[]), sp

    def _qa(episode_dir, *_args, **_kwargs):
        worker_tids["qa"] = threading.get_ident()
        barrier.wait()
        qp = episode_dir / "qa_report.json"
        qp.write_text("{}", encoding="utf-8")
        return (
            SimpleNamespace(
                episode_dir=str(episode_dir),
                passed=True,
                checks=[],
                errors=[],
                warnings=[],
            ),
            qp,
        )

    runners.social_fn = _social
    runners.qa_fn = _qa

    db_path = tmp_path / "logs" / "run_logs.db"
    with RunLogDB(db_path) as run_log:
        res = run_pipeline(
            cfg,
            target="all",
            run_date=target_date,
            run_social=True,
            run_qa=True,
            runners=runners,
            run_log=run_log,
        )

    assert res.executed_stages == [
        "gather",
        "script",
        "tts",
        "visuals",
        "render",
        "social",
        "qa",
    ]
    assert worker_tids["social"] != main_tid
    assert worker_tids["qa"] != main_tid
    assert worker_tids["social"] != worker_tids["qa"]


def test_pipeline_loads_committed_fixtures() -> None:
    """T-E2: pipeline tests can load committed Hinglish fixtures without output/."""
    fx = Path(__file__).parent / "fixtures"
    assert (fx / "stories.json").is_file()
    assert (fx / "script.json").is_file()
    assert (fx / "beat_01.wav").is_file()
    script = EpisodeScript.model_validate_json(
        (fx / "script.json").read_text(encoding="utf-8")
    )
    assert script.approved is True
    assert script.language_mode == "hinglish_audio_en_text"
