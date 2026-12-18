"""Build ffmpeg argument lists from a small set of options. No GUI code here."""

from __future__ import annotations

import os
from dataclasses import dataclass

ENCODE = "encode"
FIX = "fix"

SUFFIX = {ENCODE: "_enc", FIX: "_fixed"}

# label -> quality value (CRF / CQ / QP, lower = better)
QUALITY = {"高": 20, "中": 23, "低": 28}
# label -> target short-side height (None = keep)
RESOLUTION = {"原始": None, "1080p": 1080, "720p": 720, "480p": 480}
# label -> fps (None = keep)
FPS = {"原始": None, "60": 60, "30": 30, "24": 24}

AUDIO_BITRATE = "128k"


@dataclass
class Options:
    input: str = ""
    output: str = ""
    mode: str = ENCODE
    # encode
    encoder: str = "libx264"
    quality: int = 23
    height: int | None = None
    fps: int | None = None
    audio_copy: bool = False
    # fix
    fix_audio_pts: bool = True
    fix_genpts: bool = False
    fix_ignore_err: bool = False


def quality_args(encoder: str, q: int) -> list[str]:
    q = str(q)
    if encoder == "h264_nvenc":
        return ["-rc", "vbr", "-cq", q, "-b:v", "0", "-preset", "p5"]
    if encoder == "h264_qsv":
        return ["-global_quality", q, "-preset", "medium"]
    if encoder == "h264_amf":
        return ["-rc", "cqp", "-qp_i", q, "-qp_p", q, "-quality", "balanced"]
    return ["-crf", q, "-preset", "medium"]


def scale_filter(h: int) -> str:
    # Limit the short side to h; never upscale; keep aspect (even width/height).
    return (
        f"scale='if(gte(iw,ih),-2,min({h},iw))'"
        f":'if(gte(iw,ih),min({h},ih),-2)'"
    )


def build(o: Options) -> list[str]:
    args = ["ffmpeg", "-hide_banner"]

    if o.mode == FIX:
        if o.fix_genpts:
            args += ["-fflags", "+genpts"]
        if o.fix_ignore_err:
            args += ["-err_detect", "ignore_err"]
        args += ["-i", o.input]
        if o.fix_audio_pts:
            args += [
                "-filter_complex", "[0:a:0]asetpts=PTS-STARTPTS[a]",
                "-map", "0:v:0", "-map", "[a]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", AUDIO_BITRATE,
            ]
        else:
            args += ["-map", "0:v", "-map", "0:a?", "-c", "copy"]
    else:
        args += ["-i", o.input, "-map", "0:v:0", "-map", "0:a?"]
        filters = []
        if o.height:
            filters.append(scale_filter(o.height))
        if o.fps:
            filters.append(f"fps={o.fps}")
        if filters:
            args += ["-vf", ",".join(filters)]
        args += ["-c:v", o.encoder] + quality_args(o.encoder, o.quality)
        args += ["-pix_fmt", "yuv420p"]
        if o.audio_copy:
            args += ["-c:a", "copy"]
        else:
            args += ["-c:a", "aac", "-b:a", AUDIO_BITRATE]

    args += ["-movflags", "+faststart", o.output]
    return args


_NEEDS_QUOTE = set(" \t'(),;[]{}&|<>^@`$#")


def _quote(a: str) -> str:
    # Double-quote anything with characters that cmd.exe or PowerShell would
    # interpret, so the copied command pastes cleanly into either shell.
    # (Windows paths cannot contain '"', so no inner escaping is needed.)
    if a == "" or any(c in _NEEDS_QUOTE for c in a):
        return f'"{a}"'
    return a


def to_string(args: list[str]) -> str:
    return " ".join(_quote(a) for a in args)


def default_output(input_path: str, suffix: str) -> str:
    if not input_path:
        return ""
    folder, name = os.path.split(input_path)
    stem = os.path.splitext(name)[0]
    candidate = os.path.join(folder, f"{stem}{suffix}.mp4")
    n = 2
    while os.path.exists(candidate):
        candidate = os.path.join(folder, f"{stem}{suffix}_{n}.mp4")
        n += 1
    return candidate
