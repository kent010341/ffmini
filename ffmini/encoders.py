"""Detect which H.264 GPU encoders actually work on this machine."""

from __future__ import annotations

import subprocess
import sys

GPU_ENCODERS = ["h264_nvenc", "h264_qsv", "h264_amf"]  # preference order
CPU_ENCODER = "libx264"

NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def _run(args: list[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(
        args, stdin=subprocess.DEVNULL, capture_output=True,
        timeout=timeout, creationflags=NO_WINDOW,
    )


def compiled_in() -> list[str]:
    try:
        out = _run(["ffmpeg", "-hide_banner", "-encoders"], 10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    text = out.decode("utf-8", "replace")
    return [e for e in GPU_ENCODERS if f" {e} " in text]


def works(encoder: str) -> bool:
    """Being compiled in does not mean the GPU/driver exists: try a tiny encode."""
    try:
        r = _run([
            "ffmpeg", "-hide_banner", "-v", "error",
            "-f", "lavfi", "-i", "color=s=256x256:d=0.1",
            "-c:v", encoder, "-pix_fmt", "yuv420p", "-f", "null", "-",
        ], 20)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def detect() -> list[str]:
    """Working encoders, best first. Always ends with libx264."""
    return [e for e in compiled_in() if works(e)] + [CPU_ENCODER]


def is_gpu(encoder: str) -> bool:
    return encoder in GPU_ENCODERS
