"""Tách người khỏi nền, dùng để tạo chiều sâu (parallax) và đặt chữ SAU người.

Ưu tiên mô hình tách người U²-Net (176 MB, Apache-2.0, chạy CPU dưới 1 giây, hoàn toàn offline):
lượt 1 tìm người trong cả ảnh, lượt 2 chạy lại trên đúng vùng đó để viền nét khi người nhỏ.
Chưa có mô hình thì dùng GrabCut (kém hơn nhiều trên nền rối). Kết quả không tin được thì trả
None để cảnh dùng ảnh nguyên — thà không tách còn hơn tách sai."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

import cv2
import numpy as np

MODEL_FILE = "u2net_human_seg.onnx"
_INPUT_SIDE = 320
_MEAN, _STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
_WORK_SIDE = 640
_FILL_SIDE = 360  # nền bị làm mờ ngay sau đó: lấp ở cỡ nhỏ nhanh hơn nhiều
_DEFAULT_BOX = (0.16, 0.2, 0.68, 0.79)  # x, y, rộng, cao (tỷ lệ) — người đứng giữa khung
_MIN_AREA, _MODEL_MIN_AREA, _MAX_AREA = 0.04, 0.012, 0.75
_SURE, _HOLE_ALPHA = 0.5, 40

_sessions: dict[str, Any] = {}


def model_path() -> Path | None:
    """`PAOS_CUTOUT_MODEL` > `models/cutout/` cạnh thư mục dữ liệu > `~/.paos/models/cutout/`."""
    candidates = []
    if os.environ.get("PAOS_CUTOUT_MODEL"):
        candidates.append(Path(os.environ["PAOS_CUTOUT_MODEL"]))
    if os.environ.get("PAOS_DATA_DIR"):
        candidates.append(
            Path(os.environ["PAOS_DATA_DIR"]).parent / "models" / "cutout" / MODEL_FILE
        )
    candidates.append(Path.home() / ".paos" / "models" / "cutout" / MODEL_FILE)
    return next((p for p in candidates if p.is_file()), None)


def _session(path: Path) -> Any | None:
    key = str(path)
    if key not in _sessions:
        try:
            import onnxruntime  # noqa: PLC0415

            _sessions[key] = onnxruntime.InferenceSession(key, providers=["CPUExecutionProvider"])
        except Exception:  # thiếu thư viện hay file hỏng: rơi về GrabCut
            _sessions[key] = None
    return _sessions[key]


def _predict(session: Any, rgb: Any) -> Any:
    """Mặt nạ 0..1 cùng cỡ `rgb`."""
    h, w = rgb.shape[:2]
    small = cv2.resize(rgb, (_INPUT_SIDE, _INPUT_SIDE), interpolation=cv2.INTER_AREA)
    x = small.astype(np.float32) / max(float(small.max()), 1.0)
    x = (x - np.array(_MEAN, np.float32)) / np.array(_STD, np.float32)
    name = session.get_inputs()[0].name
    pred = session.run(None, {name: x.transpose(2, 0, 1)[None]})[0][0, 0]
    # không kéo giãn min-max: ảnh không có người phải ra mặt nạ rỗng, không phải nhiễu phóng to
    return cv2.resize(np.clip(pred, 0, 1), (w, h), interpolation=cv2.INTER_LINEAR)


def _pixels(box: tuple[float, ...] | list[float], w: int, h: int, pad: float) -> tuple[int, ...]:
    x, y, bw, bh = (float(v) for v in box)
    left, top = max(0, int((x - bw * pad) * w)), max(0, int((y - bh * pad) * h))
    right = min(w, int((x + bw * (1 + pad)) * w) + 1)
    bottom = min(h, int((y + bh * (1 + pad)) * h) + 1)
    return left, top, max(right, left + 2), max(bottom, top + 2)


def _model_mask(session: Any, rgb: Any, box: list[float] | None) -> Any | None:
    h, w = rgb.shape[:2]
    if box:
        left, top, right, bottom = _pixels(box, w, h, 0.05)
    else:
        rough = _predict(session, rgb) > _SURE
        if float(rough.mean()) < _MODEL_MIN_AREA:
            return None
        ys, xs = np.where(rough)
        found = (
            xs.min() / w,
            ys.min() / h,
            (xs.max() - xs.min()) / w,
            (ys.max() - ys.min()) / h,
        )
        left, top, right, bottom = _pixels(found, w, h, 0.12)
    mask = np.zeros((h, w), np.float32)
    mask[top:bottom, left:right] = _predict(session, rgb[top:bottom, left:right])
    count, labels, stats, _ = cv2.connectedComponentsWithStats((mask > _SURE).astype(np.uint8))
    if count <= 1:
        return None
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    keep = cv2.dilate((labels == largest).astype(np.uint8), np.ones((9, 9), np.uint8))
    mask *= keep
    area = float((mask > _SURE).mean())
    if not _MODEL_MIN_AREA <= area <= _MAX_AREA:
        return None
    # kéo nhẹ tương phản quanh 0.5: viền gọn, hết quầng mờ
    return (np.clip((mask - 0.15) / 0.7, 0, 1) * 255).astype(np.uint8)


def _grabcut_mask(rgb: Any, box: list[float] | None) -> Any | None:
    h, w = rgb.shape[:2]
    scale = min(1.0, _WORK_SIDE / max(h, w))
    small = cv2.resize(rgb, (max(2, int(w * scale)), max(2, int(h * scale))))
    sh, sw = small.shape[:2]
    bx, by, bw, bh = box or _DEFAULT_BOX
    rect = (
        int(bx * sw),
        int(by * sh),
        max(2, min(int(bw * sw), sw - int(bx * sw) - 1)),
        max(2, min(int(bh * sh), sh - int(by * sh) - 1)),
    )
    mask = np.zeros((sh, sw), np.uint8)
    bgd, fgd = np.zeros((1, 65)), np.zeros((1, 65))
    try:
        cv2.grabCut(small, mask, rect, bgd, fgd, 5, cv2.GC_INIT_WITH_RECT)
    except cv2.error:
        return None
    fg = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(fg)
    if count <= 1:
        return None
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    fg = np.where(labels == largest, 255, 0).astype(np.uint8)
    if not _MIN_AREA <= float(fg.mean()) / 255 <= _MAX_AREA:
        return None
    return cv2.GaussianBlur(cv2.resize(fg, (w, h)), (0, 0), max(1.0, 1.2 / scale))


def _cache_file(rgb: Any, box: list[float] | None, model: Path | None) -> Path | None:
    base = os.environ.get("PAOS_DATA_DIR")
    if not base:
        return None
    digest = hashlib.sha256(rgb.tobytes())
    digest.update(f"{rgb.shape}|{box}|{model.name if model else 'grabcut'}|v2".encode())
    folder = Path(base) / "cache" / "cutout"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{digest.hexdigest()[:24]}.npz"


def cut_out(rgb: Any, box: list[float] | None = None) -> tuple[Any, Any] | None:
    """(chủ thể RGBA, nền đã lấp chỗ trống) cùng cỡ ảnh vào; None nếu tách không tin được.

    Kết quả nhớ theo nội dung ảnh: dùng lại ảnh hoặc dựng lại thì không phải tách lần nữa."""
    path = model_path()
    cached = _cache_file(rgb, box, path)
    if cached is not None and cached.is_file():
        with np.load(cached) as data:
            return np.dstack([rgb, data["alpha"]]), data["background"]
    parts = _separate(rgb, box, path)
    if parts is None:
        return None
    alpha, background = parts
    if cached is not None:
        partial = cached.with_name(f"{cached.stem}.{os.getpid()}.tmp.npz")
        np.savez(partial, alpha=alpha, background=background)
        os.replace(partial, cached)  # các cảnh dựng song song không đọc phải file dở
    return np.dstack([rgb, alpha]), background


def _separate(rgb: Any, box: list[float] | None, path: Path | None) -> tuple[Any, Any] | None:
    h, w = rgb.shape[:2]
    session = _session(path) if path else None
    alpha = _model_mask(session, rgb, box) if session is not None else None
    # không có mô hình, hoặc bạn khoanh một vật không phải người: thử GrabCut
    if alpha is None and (session is None or box):
        alpha = _grabcut_mask(rgb, box)
    if alpha is None:
        return None
    scale = min(1.0, _FILL_SIDE / max(h, w))
    size = (max(2, int(w * scale)), max(2, int(h * scale)))
    small = cv2.resize(rgb, size)
    hole = (cv2.resize(alpha, size) > _HOLE_ALPHA).astype(np.uint8) * 255
    hole = cv2.dilate(hole, np.ones((9, 9), np.uint8))
    background = cv2.GaussianBlur(cv2.inpaint(small, hole, 6, cv2.INPAINT_TELEA), (0, 0), 1.6)
    return alpha, cv2.resize(background, (w, h))
