"""Thư viện định dạng, bộ dựng, tiêu chí chất lượng; chọn định dạng cho một kênh (ADR-0070).

Ba thứ tách rời: ĐỊNH DẠNG (`formats/*.yaml`) là điều người xem trải qua, BỘ DỰNG
(`production/engines.yaml`) là cách làm ra, KÊNH là hồ sơ trong cơ sở dữ liệu. Thêm định dạng là
thêm một tệp, không sửa mã. Hàm thuần: kênh và lịch sử truyền từ ngoài vào."""

from __future__ import annotations

import re
from collections import Counter
from functools import cache
from pathlib import Path
from typing import Any

import yaml

_ROOT = Path(__file__).resolve().parents[2]
LESSON, PHRASES, TALK = "language-dialogue", "language-phrases", "language-talk"
# YouTube nhận cả hai khung: dọc thành Shorts, ngang thành video thường (ADR-0074).
YOUTUBE = {
    "both": "Cả Shorts và video ngang",
    "shorts": "Chỉ Shorts (khung dọc)",
    "video": "Chỉ video ngang",
}
OBJECTIVES = {
    "educate": "Dạy, chia sẻ kiến thức",
    "engage": "Tương tác, kéo người xem",
    "entertain": "Giải trí",
    "sell": "Bán hàng",
}
# Thiếu một trong các mục này thì chưa biết nói với ai về cái gì: không viết nội dung.
MEN = frozenset(("office_man", "blond_man", "glasses_man", "grandfather", "boy"))
REQUIRED = {"niche": "lĩnh vực", "audience": "khán giả mục tiêu"}


def _read(name: str) -> dict[str, Any]:
    return dict(yaml.safe_load((_ROOT / "production" / name).read_text(encoding="utf-8")))


@cache
def engines() -> dict[str, dict[str, Any]]:
    return _read("engines.yaml")


@cache
def channel_kinds() -> dict[str, dict[str, Any]]:
    return _read("quality.yaml")


@cache
def formats() -> dict[str, dict[str, Any]]:
    """Mọi định dạng theo mã, kèm `state`: auto | manual | planned."""
    found = {}
    for path in sorted((_ROOT / "formats").glob("*.yaml")):
        item = yaml.safe_load(path.read_text(encoding="utf-8"))
        used = [engines()[p["engine"]] for p in item["production"]]
        item["state"] = "auto" if any(e["auto"] for e in used) else "manual" if used else "planned"
        found[item["id"]] = item
    return found


def production(item: dict[str, Any]) -> dict[str, Any]:
    """Bộ dựng cho một định dạng, kèm cách bày và nhãn từng cảnh nếu bộ dựng cần."""
    chosen = next(p for p in item["production"] if engines()[p["engine"]]["auto"])
    found: dict[str, Any] = {"engine": chosen["engine"]}
    if chosen.get("scenes"):
        found |= {"kinds": list(chosen["scenes"]), "labels": list(chosen["tags"])}
    return found


def look(channel: dict[str, Any]) -> dict[str, str]:
    """Hình thức của kênh. Chưa chọn người dẫn thì KHÔNG tự lấy nhân vật nào: nhân vật là của kênh,
    không phải của chung."""
    host = str(channel.get("host") or "")
    voice = str(channel.get("voice") or "")
    return {
        "host": host,
        "voice": voice or ("Minh Quân" if host in MEN else "Trúc Ly"),
        "palette": str(channel.get("palette") or "sky"),
        "art": str(channel.get("art") or "photo"),
        "music": str(channel.get("music") or "cute"),
    }


def named(text: str) -> list[str]:
    """Các định dạng người dùng gọi tên trong yêu cầu (chữ thường)."""
    return [k for k, f in formats().items() if f["words"] and re.search(f["words"], text)]


def refusal(wanted: list[str]) -> str:
    """Lý do không nhận, khi định dạng được gọi tên chưa dựng tự động được. Rỗng nếu làm được."""
    for key in wanted:
        item = formats()[key]
        if item["state"] == "auto":
            continue
        if item["state"] == "manual":
            engine = engines()[item["production"][0]["engine"]]
            how = f"PAOS làm được ở màn “{engine['label']}”, tôi chưa tự giao việc đó được"
        elif item.get("experimental"):
            how = "đây là định dạng đang thử nghiệm, chưa được duyệt để làm đều"
        else:
            how = "định dạng này có trong thư viện nhưng chưa có cách dựng"
        near = [
            f["name"]
            for f in formats().values()
            if f["state"] == "auto" and set(f["suits"]) & set(item["suits"])
        ]
        return (
            f"Bạn cần định dạng “{item['name']}”: {how}. Tôi không lặng lẽ làm kiểu khác thay thế. "
            f"Có thể làm ngay: {', '.join(near[:4])}."
        )
    return ""


def missing(channel: dict[str, Any]) -> list[str]:
    return [label for key, label in REQUIRED.items() if not str(channel.get(key) or "").strip()]


def lacks_sources(wanted: list[str]) -> str:
    """Định dạng đầu tiên chỉ nhận khi có tư liệu. Rỗng nếu không có."""
    return next((formats()[k]["name"] for k in wanted if formats()[k].get("needs_sources")), "")


def candidates(channel: dict[str, Any], sourced: bool = False) -> list[str]:
    """Định dạng AI Manager được tự chọn cho kênh: danh sách kênh đã bật, không thì các định dạng
    dùng chung được. Định dạng thử nghiệm không bao giờ tự vào đây."""
    approved = [k for k in channel.get("formats") or [] if k in formats()]
    return [
        k
        for k in approved or [k for k, f in formats().items() if f["general"]]
        if formats()[k]["state"] == "auto"
        and not formats()[k].get("experimental")
        and (sourced or not formats()[k].get("needs_sources"))
    ]


def choose(
    count: int,
    channel: dict[str, Any],
    wanted: list[str],
    used: list[str],
    sourced: bool = False,
    weights: dict[str, float] | None = None,
) -> list[str]:
    """Định dạng cho từng nội dung: hợp mục tiêu của kênh trước, rồi luân phiên để không lặp mãi
    một kiểu. `used` là định dạng các nội dung gần đây của kênh."""
    options = wanted or candidates(channel, sourced)
    goal = channel.get("objective")
    fits = [k for k in options if goal in formats()[k]["suits"]]
    if wanted:
        pool = options
    elif channel.get("formats"):  # chủ kênh đã chọn: mục tiêu chỉ xếp thứ tự, không gạt bớt
        pool = [*fits, *(k for k in options if k not in fits)]
    else:
        pool = fits or options
    if not pool:
        return []
    times = Counter(k for k in used if k in pool)
    liked = weights or {}  # kiểu người xem thích thì đến lượt sớm hơn, không độc chiếm
    out: list[str] = []
    for _ in range(count):
        last = out[-1] if out else None
        pick = min(pool, key=lambda k: (times[k] / liked.get(k, 1.0), k == last, pool.index(k)))
        times[pick] += 1
        out.append(pick)
    return out


def pillars(channel: dict[str, Any]) -> list[str]:
    """Chuyên mục của kênh, mỗi dòng hoặc mỗi dấu phẩy một mục."""
    parts = re.split(r"[\n,;]", str(channel.get("pillars") or ""))
    return list(dict.fromkeys(p.strip(" -•") for p in parts if p.strip(" -•")))


def checks(key: str, channel: dict[str, Any]) -> list[str]:
    """Điều người duyệt phải xác nhận: của loại kênh, của định dạng, rồi của riêng kênh."""
    kind = channel_kinds().get(str(channel.get("kind") or ""), {})
    own = [x.strip(" -•") for x in str(channel.get("quality") or "").split("\n")]
    return [
        x for x in dict.fromkeys([*kind.get("checks", []), *formats()[key]["checks"], *own]) if x
    ]
