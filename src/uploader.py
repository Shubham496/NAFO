"""Stage 6 (Task 6.3): YouTube Data API v3 private & scheduled uploader.

Uploads verified daily episode renders (``final.mp4`` + ``thumbnail.png`` +
``metadata.json``) to YouTube strictly as ``privacyStatus="private"``—either
as an unscheduled private draft or scheduled for ``publishAt`` (default ``19:00``
in ``config/channel.yaml`` timezone). Never auto-publishes publicly.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Callable, Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from pydantic import BaseModel, ConfigDict, Field

from src.config_loader import AppConfig, load_config
from src.gather import resolve_timezone
from src.qa import PrePublishQaReport, run_prepublish_qa
from src.schemas import EpisodeScript
from src.scriptwriter import EpisodeMetadata, require_approved_script
from src.video_review import require_video_review_signoff

YOUTUBE_UPLOAD_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/youtube.upload",
)
# YouTube Data API category ID 25 = "News & Politics".
_NEWS_CATEGORY_ID = "25"
_DEFAULT_TOKEN_FILENAME = "token_youtube.json"
_RECEIPT_FILENAME = "upload_result.json"
_DRY_RUN_RECEIPT_FILENAME = "upload_result.dry_run.json"


class UploadResult(BaseModel):
    """Persisted upload receipt written to ``output/YYYY-MM-DD/upload_result.json``."""

    model_config = ConfigDict(extra="forbid")

    run_date: Optional[date] = None
    video_id: str
    watch_url: str
    studio_url: str
    privacy_status: str = "private"
    publish_at: Optional[str] = None
    thumbnail_uploaded: bool = False
    dry_run: bool = False
    warnings: list[str] = Field(default_factory=list)


CredentialsLoaderFn = Callable[[Path, Path], Any]
ServiceBuilderFn = Callable[[Any], Any]
QaRunnerFn = Callable[..., tuple[PrePublishQaReport, Path]]


def resolve_client_secrets_path(cfg: AppConfig) -> Path:
    """Resolve and verify ``YOUTUBE_CLIENT_SECRETS_PATH`` from ``.env``."""
    raw = cfg.env.get_secret("YOUTUBE_CLIENT_SECRETS_PATH")
    if not raw:
        raise ValueError("YOUTUBE_CLIENT_SECRETS_PATH is not configured in .env")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = cfg.project_root / candidate
    if not candidate.is_file():
        raise FileNotFoundError(
            f"YouTube OAuth client secrets file not found: {candidate}"
        )
    return candidate


def resolve_token_path(cfg: AppConfig) -> Path:
    """Return the git-ignored OAuth token cache path in project root."""
    return cfg.project_root / _DEFAULT_TOKEN_FILENAME


def load_youtube_credentials(
    secrets_path: Path,
    token_path: Path,
    *,
    scopes: tuple[str, ...] = YOUTUBE_UPLOAD_SCOPES,
) -> Credentials:
    """Load, refresh, or interactively authorize YouTube OAuth credentials."""
    creds: Optional[Credentials] = None
    if token_path.is_file():
        creds = Credentials.from_authorized_user_file(str(token_path), list(scopes))

    if creds is not None and creds.valid:
        return creds

    if creds is not None and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    else:
        flow = InstalledAppFlow.from_client_secrets_file(
            str(secrets_path), list(scopes)
        )
        creds = flow.run_local_server(port=0)

    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    return creds


def build_youtube_service(credentials: Any) -> Any:
    """Construct an authenticated YouTube Data API v3 resource client."""
    # Keep discovery cache disabled to avoid stale-cache warnings in newer client libs.
    return build(
        "youtube",
        "v3",
        credentials=credentials,
        cache_discovery=False,
    )


def resolve_publish_at(
    run_date: date,
    cfg: AppConfig,
    *,
    schedule: bool,
    publish_at_override: Optional[str] = None,
    now_provider: Optional[Callable[[Any], datetime]] = None,
) -> Optional[str]:
    """Compute timezone-aware ISO-8601 ``publishAt`` timestamp or ``None``."""
    if publish_at_override:
        parsed = datetime.fromisoformat(publish_at_override)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError(
                f"--publish-at must include a timezone offset: "
                f"{publish_at_override!r}"
            )
        now_dt = (
            now_provider(parsed.tzinfo) if now_provider else datetime.now(parsed.tzinfo)
        )
        # YouTube publishes past publishAt immediately (or rejects on unaudited apps).
        if parsed <= now_dt:
            raise ValueError(
                f"--publish-at {parsed.isoformat()} is already in the past; "
                "use --draft for a private unscheduled upload or pass "
                "a future ISO-8601 timestamp."
            )
        return parsed.isoformat()

    if not schedule:
        return None

    tz = resolve_timezone(cfg.channel.channel.timezone)
    hh_str, mm_str = cfg.channel.channel.publish_time.split(":")
    target_dt = datetime.combine(run_date, time(int(hh_str), int(mm_str), 0), tzinfo=tz)
    now_dt = now_provider(tz) if now_provider else datetime.now(tz)
    # YouTube requires publishAt to be strictly in the future and privacy=private.
    if target_dt <= now_dt:
        raise ValueError(
            f"Scheduled publish_at {target_dt.isoformat()} is already in the "
            "past; use --draft for a private unscheduled upload or pass "
            "--publish-at with a future ISO-8601 timestamp."
        )
    return target_dt.isoformat()


def build_video_insert_body(
    metadata: EpisodeMetadata,
    script: EpisodeScript,
    *,
    publish_at: Optional[str] = None,
    category_id: str = _NEWS_CATEGORY_ID,
) -> dict[str, Any]:
    """Build a YouTube ``videos.insert`` body enforcing ``privacyStatus=private``."""
    clean_title = metadata.title.strip()[:100]
    tags = [t.strip() for t in metadata.tags if t.strip()][:25]
    default_lang = "hi" if script.language_mode == "hinglish_audio_en_text" else "en"

    # Hard-code privacyStatus=private; human QA publishes manually from YouTube Studio.
    status: dict[str, Any] = {
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": False,
    }
    if publish_at is not None:
        status["publishAt"] = publish_at

    return {
        "snippet": {
            "title": clean_title,
            "description": metadata.description.strip()[:5000],
            "tags": tags,
            "categoryId": category_id,
            "defaultLanguage": default_lang,
            "defaultAudioLanguage": default_lang,
        },
        "status": status,
    }


def _read_existing_video_id(receipt_path: Path) -> Optional[str]:
    """Return the persisted real YouTube ``video_id`` if one already exists."""
    if not receipt_path.is_file():
        return None
    try:
        existing = UploadResult.model_validate_json(
            receipt_path.read_text(encoding="utf-8")
        )
    except Exception as exc:
        raise RuntimeError(
            f"Existing upload receipt at {receipt_path} could not be parsed; "
            "inspect or pass --force before uploading again."
        ) from exc
    vid = existing.video_id.strip()
    if existing.dry_run or not vid or vid == "DRY_RUN":
        return None
    return vid


def _execute_resumable_upload(request: Any) -> dict[str, Any]:
    """Drive a resumable ``videos.insert`` request to completion."""
    response: Optional[dict[str, Any]] = None
    while response is None:
        _status, response = request.next_chunk()
    return response


def upload_episode_to_youtube(
    episode_dir: Path,
    cfg: AppConfig,
    *,
    schedule: bool = False,
    publish_at_override: Optional[str] = None,
    allow_unapproved: bool = False,
    allow_unreviewed: bool = False,
    allow_english: bool = False,
    skip_qa: bool = False,
    dry_run: bool = False,
    force: bool = False,
    credentials_loader: Optional[CredentialsLoaderFn] = None,
    service_builder: Optional[ServiceBuilderFn] = None,
    qa_runner: Optional[QaRunnerFn] = None,
    now_provider: Optional[Callable[[Any], datetime]] = None,
) -> tuple[UploadResult, Path]:
    """Validate QA gates and upload ``final.mp4`` as private/scheduled."""
    receipt_path = episode_dir / _RECEIPT_FILENAME
    existing_video_id: Optional[str] = None
    if not dry_run:
        if force:
            try:
                existing_video_id = _read_existing_video_id(receipt_path)
            except RuntimeError:
                existing_video_id = None
        else:
            existing_video_id = _read_existing_video_id(receipt_path)
            if existing_video_id is not None:
                raise FileExistsError(
                    f"Episode already uploaded (video_id={existing_video_id}) per "
                    f"{receipt_path}; pass --force (force=True) to upload again."
                )

    script_path = episode_dir / "script.json"
    meta_path = episode_dir / "metadata.json"
    video_path = episode_dir / "final.mp4"
    thumb_path = episode_dir / "thumbnail.png"

    if allow_unapproved:
        if not script_path.is_file():
            raise FileNotFoundError(f"Script file not found: {script_path}")
        script = EpisodeScript.model_validate_json(
            script_path.read_text(encoding="utf-8")
        )
    else:
        script = require_approved_script(script_path)
    if not meta_path.is_file():
        raise FileNotFoundError(f"Missing metadata.json at {meta_path}")
    if not video_path.is_file():
        raise FileNotFoundError(f"Missing final.mp4 at {video_path}")

    metadata = EpisodeMetadata.model_validate_json(
        meta_path.read_text(encoding="utf-8")
    )
    if not skip_qa:
        run_qa = qa_runner or run_prepublish_qa
        qa_report, _ = run_qa(
            episode_dir,
            cfg,
            allow_unapproved=allow_unapproved,
            allow_english=allow_english,
        )
        if not qa_report.passed:
            raise RuntimeError(
                f"Pre-publish QA failed ({len(qa_report.errors)} errors): "
                + "; ".join(qa_report.errors[:3])
            )

    if not allow_unapproved and not allow_unreviewed:
        require_video_review_signoff(episode_dir, require_qa_report=False)

    publish_at = resolve_publish_at(
        script.run_date,
        cfg,
        schedule=schedule,
        publish_at_override=publish_at_override,
        now_provider=now_provider,
    )
    body = build_video_insert_body(metadata, script, publish_at=publish_at)
    # Check client_secrets.json even during dry-run so missing OAuth setup fails early.
    secrets_path = resolve_client_secrets_path(cfg)
    token_path = resolve_token_path(cfg)

    warnings: list[str] = []
    if allow_unapproved and not script.approved:
        warnings.append("Uploaded with allow_unapproved=True (script unapproved)")
    if allow_unreviewed:
        warnings.append("Uploaded with allow_unreviewed=True (video review skipped)")
    if existing_video_id is not None:
        warnings.append(f"Forced re-upload over existing video_id={existing_video_id}")

    if dry_run:
        result = UploadResult(
            run_date=script.run_date,
            video_id="DRY_RUN",
            watch_url="https://youtu.be/DRY_RUN",
            studio_url="https://studio.youtube.com/video/DRY_RUN/edit",
            privacy_status=body["status"]["privacyStatus"],
            publish_at=publish_at,
            thumbnail_uploaded=False,
            dry_run=True,
            warnings=warnings,
        )
        out_path = episode_dir / _DRY_RUN_RECEIPT_FILENAME
        out_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return result, out_path

    loader = credentials_loader or load_youtube_credentials
    creds = loader(secrets_path, token_path)
    builder = service_builder or build_youtube_service
    youtube = builder(creds)

    # 8 MB chunk size balances resumable reliability with low request overhead.
    media = MediaFileUpload(
        str(video_path),
        mimetype="video/mp4",
        chunksize=8 * 1024 * 1024,
        resumable=True,
    )
    insert_req = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )
    response = _execute_resumable_upload(insert_req)
    video_id = str(response.get("id", "")).strip()
    if not video_id:
        raise RuntimeError(f"YouTube upload returned no video ID: {response!r}")

    thumb_uploaded = False
    if thumb_path.is_file():
        try:
            thumb_media = MediaFileUpload(str(thumb_path), mimetype="image/png")
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=thumb_media,
            ).execute()
            thumb_uploaded = True
        except Exception as exc:
            # Downgrade thumbnail failures to warnings so the uploaded video is kept.
            warnings.append(
                f"Thumbnail upload failed (channel verification may be "
                f"required): {exc}"
            )
    else:
        warnings.append("thumbnail.png missing; skipped thumbnail upload")

    result = UploadResult(
        run_date=script.run_date,
        video_id=video_id,
        watch_url=f"https://youtu.be/{video_id}",
        studio_url=f"https://studio.youtube.com/video/{video_id}/edit",
        privacy_status="private",
        publish_at=publish_at,
        thumbnail_uploaded=thumb_uploaded,
        dry_run=False,
        warnings=warnings,
    )
    out_path = episode_dir / "upload_result.json"
    out_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    try:
        from src.run_log import RunLogDB

        db_path = cfg.project_root / "logs" / "run_logs.db"
        with RunLogDB(db_path) as db:
            db.register_episode_stories(
                episode_dir,
                episode_date=script.run_date.isoformat(),
                status="published",
                youtube_video_id=video_id,
            )
    except Exception as exc:
        warnings.append(f"Failed to update published_stories log: {exc}")
        result.warnings = warnings
        out_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return result, out_path


def build_arg_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for ``python -m src.uploader``."""
    parser = argparse.ArgumentParser(
        description=("Stage 6 (Task 6.3): Upload private/scheduled YouTube episodes")
    )
    parser.add_argument(
        "--date",
        default=None,
        help="Target episode date YYYY-MM-DD (defaults to channel timezone today)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional explicit episode directory",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--schedule",
        action="store_true",
        help="Schedule private video for configured publish_time (19:00)",
    )
    mode_group.add_argument(
        "--draft",
        action="store_true",
        help="Upload as private draft without publishAt (default)",
    )
    parser.add_argument(
        "--publish-at",
        default=None,
        help="Explicit ISO-8601 timezone-aware publishAt timestamp",
    )
    parser.add_argument(
        "--auth-only",
        action="store_true",
        help="Run OAuth browser flow and cache token_youtube.json without upload",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate QA, metadata, and client_secrets without calling YouTube",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow re-upload when upload_result.json already holds a video_id",
    )
    parser.add_argument(
        "--skip-qa",
        action="store_true",
        help="Skip pre-publish QA gate (dev testing only)",
    )
    parser.add_argument(
        "--allow-unapproved",
        action="store_true",
        help="Allow upload of unapproved script.json (dev testing only)",
    )
    parser.add_argument(
        "--allow-unreviewed",
        action="store_true",
        help="Allow upload without video_review.json sign-off (dev testing only)",
    )
    parser.add_argument(
        "--allow-english",
        action="store_true",
        help="Allow non-Hindi audio when owner explicitly overrode it",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint for YouTube OAuth setup and private/scheduled upload."""
    args = build_arg_parser().parse_args(argv)
    cfg = load_config()

    if args.auth_only:
        secrets_path = resolve_client_secrets_path(cfg)
        token_path = resolve_token_path(cfg)
        load_youtube_credentials(secrets_path, token_path)
        print(f"[upload] OAuth token ready -> {token_path}")
        return 0

    if args.date:
        run_dt = date.fromisoformat(args.date)
    else:
        run_dt = datetime.now(resolve_timezone(cfg.channel.channel.timezone)).date()
    episode_dir = (
        Path(args.output_dir)
        if args.output_dir
        else cfg.project_root / "output" / run_dt.isoformat()
    )

    result, out_path = upload_episode_to_youtube(
        episode_dir,
        cfg,
        schedule=bool(args.schedule or args.publish_at),
        publish_at_override=args.publish_at,
        allow_unapproved=args.allow_unapproved,
        allow_unreviewed=args.allow_unreviewed,
        allow_english=args.allow_english,
        skip_qa=args.skip_qa,
        dry_run=args.dry_run,
        force=args.force,
    )
    print(
        f"[upload] video_id={result.video_id} status={result.privacy_status} "
        f"publish_at={result.publish_at} -> {out_path}"
    )
    for warn in result.warnings:
        print(f"[upload] WARN: {warn}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
