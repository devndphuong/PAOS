"""Dựng video thành từng đoạn có nhớ (ADR-0071): đoạn nào không đổi thì dùng lại, đoạn nào hỏng hoặc
vừa sửa thì chỉ dựng đoạn đó.

Khóa của một đoạn là toàn bộ dữ liệu vẽ ra nó cộng với mã nguồn của bộ vẽ, nên nâng cấp PAOS
không bao giờ ghép nhầm đoạn cũ với đoạn mới."""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path
from typing import Any

from providers import jobs
from providers import media_common as mc
from providers.jobs import Pool

FPS = 30
_ROOT = Path(__file__).resolve().parents[1]
_WORKERS = 3
_KEEP_SECONDS = 14 * 86400
_DRAWING = ("local_lesson", "local_present", "local_studio", "local_toon")


@dataclass(frozen=True)
class Clip:
    """`painter` là "module:Lớp"; lớp nhận (job, surface) và có `draw(canvas, t)`.
    `still`: giây cần thêm một ảnh tĩnh không phụ đề, -1 là không cần."""

    painter: str
    job: dict[str, Any]
    size: tuple[int, int]
    first: int
    last: int
    still: float = -1.0

    @property
    def key(self) -> str:
        text = json.dumps(asdict(self), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(f"{_source()}{text}".encode()).hexdigest()[:24]

    @property
    def path(self) -> Path:
        return folder() / f"{self.key}.mp4"

    @property
    def image(self) -> Path:
        return folder() / f"{self.key}.png"

    def ready(self) -> bool:
        return self.path.is_file() and (self.still < 0 or self.image.is_file())

    def forget(self) -> None:
        for path in (self.path, self.image):
            path.unlink(missing_ok=True)


@cache
def _source() -> str:
    found = hashlib.sha256()
    for name in _DRAWING:
        for path in sorted((_ROOT / "providers" / name).glob("*.py")):
            found.update(path.read_bytes())
    return found.hexdigest()


def folder() -> Path:
    base = os.environ.get("PAOS_DATA_DIR")
    path = (Path(base) if base else Path(tempfile.gettempdir())) / "cache" / "clips"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _tidy() -> None:
    cutoff = time.time() - _KEEP_SECONDS
    for old in folder().iterdir():
        with contextlib.suppress(OSError):  # việc khác có thể đang dùng hoặc vừa dọn
            if old.stat().st_mtime < cutoff:
                old.unlink()


def paint(ffmpeg: str, specs: list[dict[str, Any]]) -> None:
    """Chạy trong tiến trình riêng: dựng các đoạn được giao."""
    import numpy as np  # noqa: PLC0415
    from PIL import Image  # noqa: PLC0415

    from providers.local_studio.gfx import Canvas  # noqa: PLC0415

    surfaces: dict[tuple[int, int], Any] = {}
    painters: dict[str, Any] = {}
    for raw in specs:
        clip = Clip(**{**raw, "size": tuple(raw["size"])})
        surface = surfaces.setdefault(clip.size, None) or Canvas(*clip.size)
        surfaces[clip.size] = surface
        mark = json.dumps([clip.painter, clip.job, clip.size], sort_keys=True)
        if mark not in painters:
            module, _, name = clip.painter.partition(":")
            painters = {mark: getattr(importlib.import_module(module), name)(clip.job, surface)}
        painter = painters[mark]
        if clip.still >= 0:
            painter.quiet = True
            with surface.surface as canvas:
                painter.draw(canvas, clip.still)
            shot = clip.image.with_suffix(".part.png")
            Image.fromarray(np.asarray(surface.frame())[..., :3]).save(shot)
            shot.replace(clip.image)
            painter.quiet = False
        _encode(ffmpeg, clip, painter, surface)


def _encode(ffmpeg: str, clip: Clip, painter: Any, surface: Any) -> None:
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba"]
    cmd += ["-s", f"{clip.size[0]}x{clip.size[1]}", "-r", str(FPS), "-i", "-", "-c:v", "libx264"]
    cmd += ["-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    partial = clip.path.with_suffix(f".{os.getpid()}.part.mp4")
    encoder = subprocess.Popen(  # noqa: S603
        [*cmd, "-video_track_timescale", "15360", str(partial)], stdin=subprocess.PIPE
    )
    try:
        assert encoder.stdin is not None  # noqa: S101
        for i in range(clip.first, clip.last):
            with surface.surface as canvas:
                painter.draw(canvas, i / FPS)
            encoder.stdin.write(surface.frame().tobytes())
        encoder.stdin.close()
        if encoder.wait(timeout=600) != 0:
            raise RuntimeError("ffmpeg không mã hóa được đoạn hình")
    finally:
        if encoder.poll() is None:
            encoder.kill()
    partial.replace(clip.path)


def _spawn(clips: list[Clip], work: Path, index: int) -> None:
    spec = work / f"part{index}-{time.time_ns()}.json"
    spec.write_text(json.dumps([asdict(c) for c in clips]), encoding="utf-8")
    cmd = [sys.executable, "-m", "providers.clips", str(spec)]
    code, err = mc.run(cmd, cwd=_ROOT, timeout=3600)
    if code != 0 or not all(c.ready() for c in clips):
        raise RuntimeError(f"dựng hình lỗi (mã {code}): {err}")


def render(clips: Sequence[Clip], work: Path, note: Callable[[int, int, int, float], None]) -> int:
    """Dựng những đoạn còn thiếu, song song. Trả số đoạn phải dựng. `note(xong, tổng, mới, s)`."""
    _tidy()
    missing = [c for c in _unique(clips) if not c.ready()]
    lanes: list[list[Clip]] = [[] for _ in range(min(_WORKERS, len(missing)))]
    for clip in sorted(missing, key=lambda c: c.first - c.last):  # dài trước, chia đều các luồng
        min(lanes, key=lambda x: sum(c.last - c.first for c in x)).append(clip)
    started = time.time()
    if lanes:
        with Pool(max_workers=len(lanes)) as pool:
            running = [pool.submit(_spawn, lane, work, i) for i, lane in enumerate(lanes)]
            while not all(r.done() for r in running):
                done = len(clips) - sum(not c.ready() for c in missing)
                note(done, len(clips), len(missing), time.time() - started)
                time.sleep(0.7)
        jobs.check()
        for r in running:
            r.result()
    return len(missing)


def _unique(clips: Sequence[Clip]) -> list[Clip]:
    return list({c.key: c for c in clips}.values())


def join(ffmpeg: str, clips: Sequence[Clip], sound: Path, seconds: float, out: Path) -> None:
    listing = out.with_suffix(".txt")
    listing.write_text(
        "".join(f"file '{c.path.resolve().as_posix()}'\n" for c in clips), encoding="utf-8"
    )
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing)]
    cmd += ["-i", str(sound), "-map", "0:v", "-map", "1:a", "-c:v", "copy"]
    cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-movflags", "+faststart", "-t", f"{seconds:.3f}", str(out)]
    code, err = mc.run(cmd, timeout=900)
    if code != 0:
        raise RuntimeError(f"ghép hình và tiếng lỗi: {err}")


def finish(
    ffmpeg: str,
    clips: Sequence[Clip],
    sound: Path,
    out: Path,
    work: Path,
    note: Callable[[int, int, int, float], None],
) -> dict[str, Any]:
    """Dựng, ghép, tự chấm. Đoạn nào bị chấm hỏng thì bỏ và dựng lại đúng đoạn đó một lần."""
    from providers.local_lesson import look  # noqa: PLC0415
    from providers.local_studio import qc  # noqa: PLC0415

    seconds = sum(c.last - c.first for c in clips) / FPS
    size = {"width": clips[0].size[0], "height": clips[0].size[1]}
    made = render(clips, work, note)
    for again in (True, False):
        join(ffmpeg, clips, sound, seconds, out)
        report = qc.check(ffmpeg, out, **size, duration=seconds)
        seen = look.judge(ffmpeg, out)
        faults = report["errors"] + seen["errors"]
        bad = at(clips, seen["moments"])
        if not faults:
            return {**report, "look": seen, "made": made, "reused": len(clips) - made}
        if not again or not bad:
            raise RuntimeError("Video không qua bước tự chấm: " + "; ".join(faults))
        for clip in bad:
            clip.forget()
        made += render(clips, work, note)
    raise AssertionError  # vòng lặp luôn trả về hoặc ném lỗi


def at(clips: Sequence[Clip], moments: Sequence[float]) -> list[Clip]:
    """Những đoạn chứa các giây bị chấm hỏng."""
    out, start = [], 0.0
    for clip in clips:
        end = start + (clip.last - clip.first) / FPS
        if any(start <= m < end for m in moments):
            out.append(clip)
        start = end
    return out


if __name__ == "__main__":
    tool = mc.find_tool("ffmpeg")
    if tool is None:
        raise SystemExit("thiếu ffmpeg")
    from providers.clips import paint as _paint  # cùng một lớp Clip với bên gọi

    _paint(tool, json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
