"""Chủ đề, phong cách hình và ngôn ngữ của video hoạt hình hội thoại (ADR-0051).

Thêm chủ đề hay phong cách mới chỉ là thêm một mục ở đây."""

from __future__ import annotations

from typing import NamedTuple


class Theme(NamedTuple):
    name: str
    tone: str  # cách kể, đưa cho máy viết kịch bản
    place_en: str  # bối cảnh dùng khi hội thoại không nói ở đâu
    light_en: str
    energy: float = 1.0  # độ mạnh của cử chỉ
    pace: float = 1.0  # >1: nhịp nhanh, quãng nghỉ ngắn
    minor: bool = False  # nhạc nền trầm


THEMES: dict[str, Theme] = {
    "daily": Theme(
        "Đời sống hằng ngày", "gần gũi, tự nhiên", "cozy cafe interior", "soft daylight"
    ),
    "love": Theme(
        "Tình yêu", "dịu dàng, ngập ngừng", "park bench by a lake", "golden sunset", 0.85, 0.92
    ),
    "family": Theme("Gia đình", "ấm áp", "vietnamese living room", "warm evening light", 0.95),
    "friends": Theme(
        "Tình bạn", "thoải mái, trêu đùa", "school courtyard", "bright day", 1.1, 1.05
    ),
    "comedy": Theme(
        "Hài hước", "phóng đại, bất ngờ", "colorful street food stall", "bright day", 1.35, 1.15
    ),
    "office": Theme("Công sở", "gọn, lịch sự", "modern office meeting room", "clean daylight", 0.8),
    "education": Theme("Giáo dục", "rõ ràng, khích lệ", "classroom with blackboard", "daylight"),
    "language": Theme(
        "Học ngoại ngữ", "chậm, rõ từng câu", "language classroom", "bright daylight", 0.9, 0.8
    ),
    "fairy": Theme(
        "Truyện cổ tích", "mơ mộng", "enchanted forest with a cottage", "magical glow", 1.1, 0.95
    ),
    "adventure": Theme(
        "Phiêu lưu, giả tưởng",
        "hào hứng",
        "ancient ruins in a jungle",
        "dramatic light",
        1.25,
        1.08,
    ),
    "horror": Theme(
        "Kinh dị, bí ẩn",
        "căng thẳng, thì thầm",
        "abandoned house hallway",
        "dark moonlight",
        0.7,
        0.85,
        True,
    ),
    "history": Theme(
        "Lịch sử",
        "trang trọng",
        "ancient vietnamese courtyard",
        "warm lantern light",
        0.75,
        0.92,
        True,
    ),
    "kids": Theme("Trẻ em", "vui tươi, đơn giản", "colorful playground", "sunny day", 1.3),
    "science": Theme("Khoa học, khám phá", "tò mò", "science laboratory", "cool bright light"),
    "marketing": Theme(
        "Giới thiệu sản phẩm",
        "hào hứng, thuyết phục",
        "bright modern shop",
        "studio light",
        1.1,
        1.08,
    ),
}
DEFAULT_THEME = "daily"

# phong cách -> cách tả tranh nền cho khớp với nét vẽ nhân vật
PUPPET = "puppet"  # tranh gốc của người dùng, dựng bằng bộ hội thoại của Giao việc
STYLES: dict[str, str] = {
    PUPPET: "anime background art, vibrant colors, clean lines",
    "anime3d": "anime background art, detailed, soft shading, depth",
    "drawn": "clean anime background art, soft daylight, gentle colors, crisp outlines",
    "classic": "traditional hand-drawn cel animation background, 1980s tv cartoon, ink outlines, "
    "flat gouache colors",
    "vector": "flat vector illustration, simple shapes, clean colors",
    "anime": "anime background art, detailed, soft shading",
    "chibi": "cute pastel cartoon background, rounded shapes",
    "comic": "comic book background, bold ink lines, flat colors",
    "watercolor": "watercolor painting background, soft washes, paper texture",
    "cinematic": "cinematic anime background, volumetric light, depth",
}
DEFAULT_STYLE = "anime3d"  # người dùng đã chọn 3D (ADR-0053)


def theme_of(key: object) -> Theme:
    return THEMES.get(str(key), THEMES[DEFAULT_THEME])
