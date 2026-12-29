# ruff: noqa: E501 — bảng dữ liệu
"""Thư viện hành động toàn thân và đồ vật (ADR-0054).

Máy viết chỉ được chọn trong danh mục này. Tên lạ được đổi sang hành động gần nghĩa nhất và ghi lại
để báo người dùng; không có đường nào đưa tên hành động không tồn tại vào bộ dựng."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, NamedTuple


class Act(NamedTuple):
    name: str  # tên tiếng Việt cho người dùng
    group: str
    seconds: float
    target: bool = False  # cần một người khác
    prop: bool = False  # cần một đồ vật
    after: bool = False  # làm sau khi nói xong (đi khỏi cảnh)
    flat: bool = True  # phong cách 2D cũng diễn được


ACTS: dict[str, Act] = {
    "walk_in": Act("Đi vào", "Di chuyển", 2.0),
    "walk_to": Act("Đi tới chỗ ai", "Di chuyển", 1.6, target=True),
    "walk_away": Act("Đi khỏi cảnh", "Di chuyển", 2.0, after=True),
    "run_in": Act("Chạy vào", "Di chuyển", 1.2),
    "run_to": Act("Chạy tới chỗ ai", "Di chuyển", 1.0, target=True),
    "run_away": Act("Chạy khỏi cảnh", "Di chuyển", 1.2, after=True),
    "step_back": Act("Lùi lại", "Di chuyển", 0.9),
    "jump": Act("Nhảy lên", "Di chuyển", 1.0),
    "sit": Act("Ngồi xuống", "Tư thế", 1.1),
    "stand": Act("Đứng dậy", "Tư thế", 1.0),
    "lie": Act("Nằm xuống", "Tư thế", 1.6, flat=False),
    "crouch": Act("Cúi xuống", "Tư thế", 1.4),
    "hold": Act("Cầm đồ", "Đồ vật", 0.6, prop=True),
    "pick_up": Act("Nhặt đồ", "Đồ vật", 1.6, prop=True),
    "put_down": Act("Đặt đồ xuống", "Đồ vật", 1.4),
    "give": Act("Đưa đồ cho ai", "Đồ vật", 1.5, target=True, prop=True),
    "open_door": Act("Mở cửa", "Đồ vật", 1.7),
    "close_door": Act("Đóng cửa", "Đồ vật", 1.5),
    "shake_hands": Act("Bắt tay", "Quan hệ", 2.0, target=True),
    "hug": Act("Ôm", "Quan hệ", 2.4, target=True, flat=False),
    "pat": Act("Vỗ vai", "Quan hệ", 1.5, target=True),
}
PROPS: dict[str, str] = {
    "book": "Quyển sách", "phone": "Điện thoại", "cup": "Cốc nước", "flower": "Bó hoa",
    "bag": "Túi xách", "gift": "Hộp quà", "letter": "Lá thư", "umbrella": "Cái ô", "ball": "Quả bóng",
    "bowl": "Bát cơm", "key": "Chìa khóa", "money": "Tiền", "box": "Thùng hàng", "bottle": "Cái chai",
    "cake": "Bánh kem", "laptop": "Máy tính",
}  # fmt: skip
NONE = "none"
# cách gọi khác mà mô hình hay dùng -> tên trong thư viện
_ALIASES = {
    "enter": "walk_in", "come_in": "walk_in", "arrive": "walk_in", "walk": "walk_in", "go": "walk_to",
    "approach": "walk_to", "come_to": "walk_to", "leave": "walk_away", "exit": "walk_away",
    "go_out": "walk_away", "walk_out": "walk_away", "run": "run_in", "rush": "run_in",
    "flee": "run_away", "escape": "run_away", "retreat": "step_back", "back_away": "step_back",
    "leap": "jump", "hop": "jump", "sit_down": "sit", "stand_up": "stand", "get_up": "stand",
    "lie_down": "lie", "sleep": "lie", "bend": "crouch", "kneel": "crouch", "squat": "crouch",
    "grab": "pick_up", "take": "pick_up", "lift": "pick_up", "carry": "hold", "show": "hold",
    "drop": "put_down", "place": "put_down", "hand_over": "give", "offer": "give", "pass": "give",
    "handshake": "shake_hands", "embrace": "hug", "cuddle": "hug", "comfort": "pat", "touch": "pat",
    "dance": "jump", "climb": "walk_to", "drive": "walk_away", "eat": "hold", "drink": "hold",
    "read": "hold", "write": "hold", "knock": "open_door",
}  # fmt: skip
# lời nói có những chữ này thì hành động mới hợp lý; dùng để lọc lựa chọn của mô hình nhỏ
_CUES = {
    "walk_in": "vào|về rồi|đến rồi|tới rồi", "walk_to": "lại đây|đến gần|qua đây",
    "walk_away": "đi đây|đi trước|tạm biệt|về đây|đi nhé", "run_in": "chạy|kịp|về rồi",
    "run_to": "chạy|chờ|đợi", "run_away": "chạy|trốn", "step_back": "sợ|tránh|lùi",
    "jump": "yeah|hoan hô|tuyệt|đậu rồi|thắng", "sit": "ngồi", "stand": "đứng", "lie": "nằm|ngủ",
    "crouch": "cúi|nhặt|dưới đất", "hold": "này|đây|cầm", "pick_up": "nhặt|lấy|rơi",
    "put_down": "đặt|để đây|để đó", "give": "tặng|cho|này|đưa|cầm lấy|gửi", "open_door": "mở cửa|cửa",
    "close_door": "đóng cửa|cửa", "shake_hands": "bắt tay|hợp tác|rất vui được",
    "hug": "ôm|thương|nhớ", "pat": "cố lên|không sao|giỏi|vất vả",
}  # fmt: skip
_FLAT_INSTEAD = {"lie": "sit", "hug": "pat"}


def likely(raw: Any, said: str) -> bool:
    """Lời nói (kèm chú thích diễn xuất) có gợi tới hành động này không."""
    name = str((raw or {}).get("action") or "")
    cue = _CUES.get(name)
    return bool(cue and re.search(rf"(?<!\w)(?:{cue})(?!\w)", said.lower()))


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z]+", "_", text).strip("_")


_BY_NAME = {_plain(a.name): key for key, a in ACTS.items()}


def known(raw: str) -> str:
    """Tên trong thư viện ứng với chữ máy viết đưa ra; không tìm được thì rỗng."""
    word = _plain(raw)
    if word in ACTS:
        return word
    if word in _ALIASES:
        return _ALIASES[word]
    if word in _BY_NAME:
        return _BY_NAME[word]
    return next((_ALIASES[p] for p in word.split("_") if p in _ALIASES), "")


def resolve(
    raw: Any, speaker: str, people: list[str], flat: bool = False
) -> tuple[dict[str, Any] | None, str]:
    """(hành động dựng được hoặc None, lời báo). `people` là những người lên hình trong cảnh."""
    if not isinstance(raw, dict):
        return None, ""
    asked = str(raw.get("action") or "").strip()
    if not asked or _plain(asked) == NONE:
        return None, ""
    who = str(raw.get("character") or speaker)
    who = who if who in people else (speaker if speaker in people else "")
    key = known(asked)
    if not who or not key:
        reason = "không có ai trên hình để làm" if key else "không có trong thư viện"
        return None, f"Bỏ hành động “{asked}”: {reason}"
    note = "" if key == _plain(asked) or key == asked else f"Thay “{asked}” bằng “{ACTS[key].name}”"
    if flat and not ACTS[key].flat:
        other = _FLAT_INSTEAD[key]
        note = f"Phong cách 2D chưa có “{ACTS[key].name}”, thay bằng “{ACTS[other].name}”"
        key = other
    act = ACTS[key]
    target = str(raw.get("target") or "")
    if act.target and (target not in people or target == who):
        target = next((p for p in people if p != who), "")
        if not target:
            return None, f"Bỏ hành động “{act.name}”: cảnh này chỉ có một người"
    prop = str(raw.get("prop") or "")
    if act.prop and prop not in PROPS:
        note = note or (f"Không có đồ vật “{prop}”, dùng hộp quà" if prop and prop != NONE else "")
        prop = "gift"
    seconds = float(raw.get("duration") or act.seconds)
    return {
        "character": who,
        "action": key,
        "target": target if act.target else "",
        "prop": prop if act.prop else "",
        "duration": round(max(0.6 * act.seconds, min(1.8 * act.seconds, seconds)), 2),
    }, note
