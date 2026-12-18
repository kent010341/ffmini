"""Run ffmpeg in the background and report progress through a queue."""

from __future__ import annotations

import collections
import json
import queue
import re
import subprocess
import threading

from .encoders import NO_WINDOW

PROGRESS_ARGS = ["-y", "-progress", "pipe:1", "-nostats"]


def probe(path: str) -> dict | None:
    """Return {'duration', 'width', 'height', 'fps', 'audio'} or None."""
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,width,height,avg_frame_rate",
             "-of", "json", path],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
            creationflags=NO_WINDOW,
        )
        data = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if "format" not in data:
        return None
    info = {"duration": float(data["format"].get("duration") or 0),
            "width": None, "height": None, "fps": None, "audio": False}
    for s in data.get("streams", []):
        if s.get("codec_type") == "video" and info["width"] is None:
            info["width"], info["height"] = s.get("width"), s.get("height")
            num, _, den = (s.get("avg_frame_rate") or "0/0").partition("/")
            try:
                info["fps"] = round(float(num) / float(den), 2)
            except (ValueError, ZeroDivisionError):
                pass
        elif s.get("codec_type") == "audio":
            info["audio"] = True
    return info


_FIRST_TOKEN = re.compile(r'^\s*("[^"]*"|\S+)')


def with_progress(cmd: list[str] | str) -> list[str] | str:
    """Insert -y/-progress right after the ffmpeg executable."""
    if isinstance(cmd, list):
        return cmd[:1] + PROGRESS_ARGS + cmd[1:]
    m = _FIRST_TOKEN.match(cmd)
    if not m:
        return cmd
    return cmd[:m.end()] + " " + " ".join(PROGRESS_ARGS) + cmd[m.end():]


class Job:
    """Messages put on `events`:
    ("progress", seconds_done) / ("done", returncode, stderr_tail, cancelled)
    """

    def __init__(self, cmd: list[str] | str):
        self.events: queue.Queue = queue.Queue()
        self.cancelled = False
        self._tail = collections.deque(maxlen=15)
        self.proc = subprocess.Popen(
            with_progress(cmd), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, creationflags=NO_WINDOW,
        )
        threading.Thread(target=self._read_err, daemon=True).start()
        threading.Thread(target=self._read_out, daemon=True).start()

    def _read_err(self):
        for line in self.proc.stderr:
            self._tail.append(line.decode("utf-8", "replace").rstrip())

    def _read_out(self):
        for line in self.proc.stdout:
            key, _, val = line.decode("ascii", "replace").strip().partition("=")
            if key == "out_time_us" and val.lstrip("-").isdigit():
                self.events.put(("progress", max(0, int(val)) / 1e6))
        code = self.proc.wait()
        self.events.put(("done", code, "\n".join(self._tail), self.cancelled))

    def cancel(self):
        if self.proc.poll() is not None:
            return
        self.cancelled = True
        try:
            self.proc.stdin.write(b"q")
            self.proc.stdin.flush()
        except OSError:
            pass

        def kill_later():
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.terminate()

        threading.Thread(target=kill_later, daemon=True).start()
