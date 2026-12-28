"""Media-file indexing and attribution helpers for ``RunLogDB``."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from src.run_log.schema import (
    _build_attribution,
    _file_size_or_none,
    _image_dimensions,
    _infer_file_type_and_mime,
    _license_requires_credit,
    _probe_video_meta,
    _utc_now_iso,
    _wav_duration_and_rate,
)


class _MediaFilesMixin:
    """Mixin adding ``media_files`` upsert & episode indexing to ``RunLogDB``."""

    _conn: sqlite3.Connection
    register_episode_stories: Any

    def upsert_media_file(
        self,
        *,
        file_path: str | Path,
        role: str,
        episode_date: Optional[str] = None,
        run_id: Optional[str] = None,
        beat_id: Optional[str] = None,
        story_id: Optional[str] = None,
        file_type: Optional[str] = None,
        mime_type: Optional[str] = None,
        size_bytes: Optional[int] = None,
        duration_sec: Optional[float] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
        codec: Optional[str] = None,
        sample_rate: Optional[int] = None,
        thumbnail_path: Optional[str] = None,
        provider: Optional[str] = None,
        license_name: Optional[str] = None,
        source_url: Optional[str] = None,
        attribution_text: Optional[str] = None,
        credit_required: Optional[bool] = None,
        approved: bool = False,
        details: Optional[dict[str, Any]] = None,
    ) -> int:
        """Insert or update a file record keyed by absolute normalized ``file_path``."""
        p = Path(file_path).resolve()
        norm_path = str(p)
        inferred_type, inferred_mime = _infer_file_type_and_mime(p)
        ftype = file_type or inferred_type
        mtype = mime_type or inferred_mime
        fsize = size_bytes if size_bytes is not None else _file_size_or_none(norm_path)
        dur = duration_sec
        srate = sample_rate
        w, h = width, height
        vcodec = codec
        if p.is_file():
            if ftype == "audio" and p.suffix.lower() == ".wav" and dur is None:
                dur, wav_rate = _wav_duration_and_rate(p)
                if srate is None:
                    srate = wav_rate
            if ftype == "image" and (w is None or h is None):
                iw, ih = _image_dimensions(p)
                w = w if w is not None else iw
                h = h if h is not None else ih
            if ftype == "video" and (dur is None or w is None or h is None):
                # Fill metadata for clips and Reels lacking QA JSON stats.
                vdur, vw, vh, vc = _probe_video_meta(p)
                dur = dur if dur is not None else vdur
                w = w if w is not None else vw
                h = h if h is not None else vh
                vcodec = vcodec or vc
        needs_credit = (
            credit_required
            if credit_required is not None
            else _license_requires_credit(license_name, provider)
        )
        attr = (
            attribution_text
            if attribution_text is not None
            else _build_attribution(provider, license_name, source_url)
        )
        now = _utc_now_iso()
        cur = self._conn.execute(
            """
            INSERT INTO media_files (
                run_id, episode_date, role, beat_id, story_id,
                file_name, file_path, file_type, mime_type, extension,
                size_bytes, duration_sec, width, height, codec, sample_rate,
                thumbnail_path, provider, license, source_url, attribution_text,
                credit_required, approved, details_json, created_at, updated_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            ON CONFLICT(file_path) DO UPDATE SET
                -- Preserve previously probed/enriched fields when a caller omits them.
                run_id = COALESCE(excluded.run_id, media_files.run_id),
                episode_date = COALESCE(
                    excluded.episode_date, media_files.episode_date
                ),
                role = excluded.role,
                beat_id = COALESCE(excluded.beat_id, media_files.beat_id),
                story_id = COALESCE(excluded.story_id, media_files.story_id),
                file_name = excluded.file_name,
                file_type = excluded.file_type,
                mime_type = excluded.mime_type,
                extension = excluded.extension,
                size_bytes = excluded.size_bytes,
                duration_sec = COALESCE(
                    excluded.duration_sec, media_files.duration_sec
                ),
                width = COALESCE(excluded.width, media_files.width),
                height = COALESCE(excluded.height, media_files.height),
                codec = COALESCE(excluded.codec, media_files.codec),
                sample_rate = COALESCE(excluded.sample_rate, media_files.sample_rate),
                thumbnail_path = COALESCE(
                    excluded.thumbnail_path, media_files.thumbnail_path
                ),
                provider = COALESCE(excluded.provider, media_files.provider),
                license = COALESCE(excluded.license, media_files.license),
                source_url = COALESCE(excluded.source_url, media_files.source_url),
                attribution_text = COALESCE(
                    excluded.attribution_text, media_files.attribution_text
                ),
                credit_required = excluded.credit_required,
                approved = excluded.approved,
                details_json = excluded.details_json,
                updated_at = excluded.updated_at
            """,
            (
                run_id,
                episode_date,
                role,
                beat_id,
                story_id,
                p.name,
                norm_path,
                ftype,
                mtype,
                p.suffix.lower(),
                fsize,
                round(dur, 3) if dur is not None else None,
                w,
                h,
                vcodec,
                srate,
                thumbnail_path,
                provider,
                license_name,
                source_url,
                attr,
                1 if needs_credit else 0,
                1 if approved else 0,
                json.dumps(details or {}, ensure_ascii=False),
                now,
                now,
            ),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def register_episode_media(
        self,
        episode_dir: str | Path,
        *,
        episode_date: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> int:
        """Scan an episode folder and upsert key media, assets & metadata rows."""
        ep = Path(episode_dir).resolve()
        if not ep.is_dir():
            return 0
        ep_date = episode_date or ep.name
        thumb = ep / "thumbnail.png"
        thumb_str = str(thumb) if thumb.is_file() else None

        qa_data: dict[str, Any] = {}
        qa_path = ep / "qa_report.json"
        if qa_path.is_file():
            try:
                qa_data = json.loads(qa_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                qa_data = {}
        stream = qa_data.get("stream_info") or {}
        approved = bool(qa_data.get("strict_approved", False))
        script_path = ep / "script.json"
        beat_story_map: dict[str, str] = {}
        if script_path.is_file():
            try:
                sc = json.loads(script_path.read_text(encoding="utf-8"))
                approved = bool(sc.get("approved", approved))
                for b in sc.get("beats", []):
                    if b.get("beat_id") and b.get("story_id"):
                        beat_story_map[b["beat_id"]] = b["story_id"]
            except json.JSONDecodeError:
                pass

        count = 0
        top_files = [
            ("final.mp4", "final_video", "local", "Original"),
            ("thumbnail.png", "thumbnail", "local", "Original"),
            ("captions.srt", "captions_srt", "local", "Original"),
            ("stories.json", "stories_json", "local", "Original"),
            ("script.json", "script_json", "local", "Original"),
            ("metadata.json", "metadata_json", "local", "Original"),
            ("manifest.json", "manifest_json", "local", "Original"),
            ("qa_report.json", "qa_report", "local", "Original"),
        ]
        for fname, role, prov, lic in top_files:
            fpath = ep / fname
            if not fpath.is_file():
                continue
            extra: dict[str, Any] = {}
            dur = width = height = srate = None
            codec = None
            if role == "final_video":
                dur = stream.get("duration_sec")
                width = stream.get("width")
                height = stream.get("height")
                codec = stream.get("video_codec")
                srate = stream.get("sample_rate")
                if qa_data.get("loudness"):
                    extra["loudness"] = qa_data["loudness"]
            self.upsert_media_file(
                file_path=fpath,
                role=role,
                episode_date=ep_date,
                run_id=run_id,
                duration_sec=dur,
                width=width,
                height=height,
                codec=codec,
                sample_rate=srate,
                thumbnail_path=thumb_str,
                provider=prov,
                license_name=lic,
                approved=approved,
                details=extra,
            )
            count += 1

        visuals_path = ep / "visuals" / "visuals.json"
        if visuals_path.is_file():
            try:
                vis = json.loads(visuals_path.read_text(encoding="utf-8"))
                for asset in vis.get("assets", []):
                    lpath = asset.get("local_path")
                    if not lpath:
                        continue
                    prov = asset.get("provider") or "unknown"
                    bid = asset.get("beat_id")
                    role = "local_card" if prov == "local_card" else "stock_photo"
                    self.upsert_media_file(
                        file_path=lpath,
                        role=role,
                        episode_date=ep_date,
                        run_id=run_id,
                        beat_id=bid,
                        story_id=beat_story_map.get(bid or ""),
                        width=asset.get("width"),
                        height=asset.get("height"),
                        thumbnail_path=thumb_str,
                        provider=prov,
                        license_name=asset.get("license"),
                        source_url=asset.get("source_url"),
                        approved=approved,
                        details={
                            "catalog_asset_id": asset.get("catalog_asset_id"),
                            "story_source_url": asset.get("story_source_url"),
                        },
                    )
                    count += 1
            except json.JSONDecodeError:
                pass

        for wav_path in sorted((ep / "audio").glob("beat_*.wav")):
            bid = wav_path.stem
            self.upsert_media_file(
                file_path=wav_path,
                role="beat_audio",
                episode_date=ep_date,
                run_id=run_id,
                beat_id=bid,
                story_id=beat_story_map.get(bid),
                codec="pcm_s16le",
                thumbnail_path=thumb_str,
                provider="gemini_tts",
                license_name="Original",
                approved=approved,
            )
            count += 1

        full_wav = ep / "audio" / "narration_full.wav"
        if full_wav.is_file():
            self.upsert_media_file(
                file_path=full_wav,
                role="narration_full",
                episode_date=ep_date,
                run_id=run_id,
                codec="pcm_s16le",
                thumbnail_path=thumb_str,
                provider="gemini_tts",
                license_name="Original",
                approved=approved,
            )
            count += 1

        for ch_mp4 in sorted((ep / "render").glob("chapter_*.mp4")):
            self.upsert_media_file(
                file_path=ch_mp4,
                role="chapter_video",
                episode_date=ep_date,
                run_id=run_id,
                thumbnail_path=thumb_str,
                provider="local",
                license_name="Original",
                approved=approved,
            )
            count += 1

        social_dir = ep / "social"
        if social_dir.is_dir():
            # Social export writes Reels to shorts/<story>/final.mp4 and carousel
            # slides to posts/<story>/slide_*.png (not carousels/).
            for reel_mp4 in sorted(social_dir.glob("shorts/*/final.mp4")):
                self.upsert_media_file(
                    file_path=reel_mp4,
                    role="social_reel",
                    episode_date=ep_date,
                    run_id=run_id,
                    story_id=reel_mp4.parent.name,
                    thumbnail_path=thumb_str,
                    provider="local",
                    license_name="Original",
                    approved=approved,
                )
                count += 1
            for slide_png in sorted(social_dir.glob("posts/*/slide_*.png")):
                self.upsert_media_file(
                    file_path=slide_png,
                    role="social_carousel",
                    episode_date=ep_date,
                    run_id=run_id,
                    story_id=slide_png.parent.name,
                    thumbnail_path=thumb_str,
                    provider="local",
                    license_name="Original",
                    approved=approved,
                )
                count += 1
            q_file = social_dir / "social_queue.json"
            if q_file.is_file():
                self.upsert_media_file(
                    file_path=q_file,
                    role="social_queue",
                    episode_date=ep_date,
                    run_id=run_id,
                    provider="local",
                    license_name="Original",
                    approved=approved,
                )
                count += 1

        if (ep / "script.json").is_file():
            self.register_episode_stories(ep, episode_date=ep_date)

        return count
