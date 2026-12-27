"""Background music discovery, ducking, and -14 LUFS loudness mixing."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

import imageio_ffmpeg

from src.config_loader import AppConfig
from src.tts import probe_audio_duration

_AUDIO_EXTS: tuple[str, ...] = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac")


def find_background_music(
    project_root: Path, explicit_music: Optional[Path] = None
) -> Optional[Path]:
    """Return an explicit music path or the first royalty-free track in assets/music."""
    if explicit_music is not None:
        return explicit_music if explicit_music.is_file() else None
    music_dir = project_root / "assets" / "music"
    if not music_dir.is_dir():
        return None
    tracks = sorted(
        p
        for p in music_dir.iterdir()
        if p.is_file() and p.suffix.lower() in _AUDIO_EXTS
    )
    return tracks[0] if tracks else None


def mix_episode_audio(
    narration_wav: Path,
    output_wav: Path,
    cfg: AppConfig,
    *,
    music_path: Optional[Path] = None,
    target_duration_sec: Optional[float] = None,
) -> Path:
    """Mix narration with -22 dB ducked music bed and -14 LUFS loudnorm."""
    if not narration_wav.is_file():
        raise FileNotFoundError(f"Narration WAV not found: {narration_wav}")

    audio_cfg = cfg.channel.audio
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    dur = target_duration_sec or probe_audio_duration(narration_wav)

    # Leave -1.5 dBTP headroom before AAC encoding and cap peaks at -1.2 dB.
    tp_headroom = min(audio_cfg.true_peak_db, -1.5)
    limiter = "alimiter=limit=-1.2dB:attack=5:release=50:level=disabled"
    if music_path is not None and music_path.is_file():
        fc = (
            "[0:a]asplit=2[sp_key][sp_mix];"
            f"[1:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
            f"volume={audio_cfg.music_volume_db:.1f}dB[mus];"
            "[mus][sp_key]sidechaincompress=threshold=0.02:ratio=6:"
            "attack=40:release=350[ducked];"
            "[sp_mix][ducked]amix=inputs=2:duration=first:normalize=0,"
            f"loudnorm=I={audio_cfg.target_lufs:.1f}:"
            f"TP={tp_headroom:.1f}:LRA=7,aresample=44100,{limiter}[aout]"
        )
        cmd = [
            ffmpeg_exe,
            "-y",
            "-i",
            str(narration_wav),
            "-stream_loop",
            "-1",
            "-i",
            str(music_path),
            "-filter_complex",
            fc,
            "-map",
            "[aout]",
            "-c:a",
            "pcm_s16le",
            "-ar",
            "44100",
            str(output_wav),
        ]
    else:
        af = (
            f"loudnorm=I={audio_cfg.target_lufs:.1f}:"
            f"TP={tp_headroom:.1f}:LRA=7,aresample=44100,{limiter}"
        )
        cmd = [
            ffmpeg_exe,
            "-y",
            "-i",
            str(narration_wav),
            "-af",
            af,
            "-c:a",
            "pcm_s16le",
            "-ar",
            "44100",
            str(output_wav),
        ]

    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(
            f"ffmpeg audio mix failed ({res.returncode}): {res.stderr[-400:]}"
        )
    return output_wav
