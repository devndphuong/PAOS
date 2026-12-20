# ruff: noqa: PLR2004, RUF001
"""Creative Engine KHÔNG dùng LLM (ADR-0042): đọc brief, chọn mẫu, viết lời theo kho câu có chỗ
trống, chia cảnh. Cùng đầu vào + cùng `seed` cho cùng kết quả; đổi `seed` ra bản khác."""

from __future__ import annotations

import random
import re
from typing import Any

TEMPLATES = ("fashion", "product", "promo", "edu", "story", "news", "review", "cinematic")

_KEYS = {
    "topic": ("chủ đề", "tiêu đề", "tên video"),
    "message": ("thông điệp", "slogan"),
    "audience": ("khách hàng", "đối tượng", "người xem"),
    "product": ("sản phẩm", "dịch vụ", "mặt hàng"),
    "tone": ("phong cách",),
    "goal": ("mục tiêu",),
    "price": ("giá", "giá bán"),
    "offer": ("ưu đãi", "khuyến mãi", "giảm giá"),
    "cta": ("kêu gọi", "cta", "hành động"),
    "brand": ("thương hiệu", "shop", "cửa hàng"),
    "benefit": ("lợi ích", "điểm nổi bật", "công dụng", "ưu điểm"),
}
_HINTS = (
    ("promo", ("giảm giá", "khuyến mãi", "sale", "ưu đãi", "flash")),
    ("review", ("đánh giá", "review", "trải nghiệm thực tế")),
    ("news", ("bản tin", "tin tức", "thời sự", "công bố")),
    ("edu", ("hướng dẫn", "cách ", "bí quyết", "bài học", "mẹo")),
    ("fashion", ("thời trang", "áo ", "váy", "quần ", "outfit", "giày", "túi xách")),
    ("story", ("câu chuyện", "hành trình", "kỷ niệm")),
    ("cinematic", ("điện ảnh", "thương hiệu cao cấp", "brand film")),
)
_LINE = re.compile(r"^\s*[-•*+]?\s*([^:\n]{2,30}?)\s*:\s*(.+?)\s*$")
_LABELS = re.compile(
    r"^\s*(voice[- ]?over|lời thoại|đoạn\s*\d+|cảnh\s*\d+|scene\s*\d+|beat\s*\d+|\d+[.)])"
    r"\s*[:\-–]?\s*",
    re.IGNORECASE,
)
_SEASONS = (("đông", "Đông"), ("hè", "Hè"), ("thu ", "Thu"), ("xuân", "Xuân"), ("tết", "Tết"))


def clean_text(text: str) -> str:
    """Bỏ nhãn kỹ thuật ("Voice-over", "Đoạn 1:", "Scene 02") và ký hiệu markdown: không bao giờ
    đọc hay hiện chúng."""
    lines = [_strip_labels(x) for x in str(text).replace("**", "").replace("#", "").splitlines()]
    return " ".join(x for x in lines if x)


def _strip_labels(line: str) -> str:
    previous = None
    while previous != line:  # "Voice-over: Đoạn 1: ..." có nhiều nhãn chồng nhau
        previous, line = line, _LABELS.sub("", line)
    return line.strip()


def spoken(text: str) -> str:
    """Chuẩn hóa để giọng đọc phát âm đúng khoảng số và ký hiệu."""
    text = re.sub(r"(\d+)\s*[–—-]\s*(\d+)", r"từ \1 đến \2", text)
    return text.replace("%", " phần trăm").replace("&", " và ").strip()


def parse_brief(text: str) -> dict[str, Any]:
    brief: dict[str, Any] = {}
    points: list[str] = []
    for line in str(text).splitlines():
        match = _LINE.match(line)
        key = None
        if match:
            label = match.group(1).lower()
            key = next((k for k, names in _KEYS.items() if label in names), None)
        if match and key:
            brief[key] = match.group(2).strip().rstrip(".")
            continue
        cleaned = clean_text(line.lstrip("-•*+ "))
        if cleaned and not (cleaned.lower().startswith("ý tưởng") and len(cleaned) < 30):
            points += [p.strip() for p in re.split(r"(?<=[.!?…])\s+", cleaned) if p.strip()]
    brief["points"] = points
    return brief


def choose_template(text: str) -> str:
    low = f"{text.lower()} "
    return next((name for name, words in _HINTS if any(w in low for w in words)), "product")


def _items(text: str) -> list[str]:
    return [x.strip(" .") for x in re.split(r"[,;/]| và ", text) if x.strip(" .")]


def _low(text: str) -> str:
    """Chữ đầu viết thường khi ghép vào giữa câu (giữ nguyên tên riêng viết hoa toàn bộ)."""
    return text[:1].lower() + text[1:] if text[1:2].islower() or text[1:2] == " " else text


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _short(text: str, words: int = 6) -> str:
    parts = re.split(r"[,.;:!?]", text)[0].split()
    return " ".join(parts[:words])


# mẫu kể theo "ý": brief chỉ có các dòng sản phẩm/ưu đãi thì dựng ý từ chính các dòng đó
_NEEDS_POINTS = ("edu", "story", "news", "cinematic")


def _derived_points(brief: dict[str, Any], products: list[str]) -> list[str]:
    lines = [
        ("Có {}.", ", ".join(map(_low, products[:4]))),
        ("{}.", _cap(brief.get("message", ""))),
        ("{}.", _cap(brief.get("benefit", ""))),
        ("Ưu đãi: {}.", brief.get("offer", "")),
        ("Giá chỉ {}.", brief.get("price", "")),
        ("Dành cho {}.", _low(brief.get("audience", ""))),
    ]
    return [pattern.format(value) for pattern, value in lines if value]


def _slots(brief: dict[str, Any], text: str, template: str = "") -> dict[str, str]:
    low = f"{text.lower()} "
    season = next((s for key, s in _SEASONS if key in low), "")
    points = brief.get("points") or []
    products = _items(brief.get("product", ""))
    message = brief.get("message", "")
    tone = brief.get("tone", "")
    topic = brief.get("topic") or (points[0].rstrip(".!?") if points else "")
    if not topic and products:
        topic = products[0]
    slots = {
        "topic": _cap(topic),
        "topic_short": _short(topic),
        "product": products[0] if products else "",
        "products": ", ".join([products[0], *map(_low, products[1:4])]) if products else "",
        "labels": " · ".join(_cap(p) for p in products[:3]),
        "message": _cap(message),
        "message_short": _short(message),
        "audience": _low(brief.get("audience", "")),
        "tone": _low(tone),
        "tone_short": _short(tone, 5),
        "benefit": _cap(brief.get("benefit", "")),
        "benefit_short": _short(brief.get("benefit", "")),
        "offer": brief.get("offer", ""),
        "price": brief.get("price", ""),
        "cta": brief.get("cta", ""),
        "season": season.lower(),
        "Season": season,
        "brand": brief.get("brand", ""),
    }
    ideas = points[1:]
    if template in _NEEDS_POINTS and len(ideas) < 3:
        ideas = [*ideas, *_derived_points(brief, products)]
    for i in range(3):
        point = ideas[i] if len(ideas) > i else ""
        slots[f"point{i + 1}"] = point
        slots[f"point{i + 1}_short"] = _short(point)
    return slots


# mỗi vai: danh sách biến thể (tiêu đề, lời đọc); biến thể thiếu dữ liệu sẽ bị bỏ qua
_COPY: dict[str, list[tuple[str, str]]] = {
    "hook_fashion": [
        ("{Season} này mặc gì?", "{Season} này, bạn đã biết mặc gì cho thật đẹp chưa?"),
        ("Mặc đẹp mùa {season}", "Mùa {season} đến rồi, làm sao vừa ấm vừa chất đây?"),
        ("Gu mới cho bạn", "Đổi gu một chút, bạn sẽ thấy mình khác hẳn."),
        ("Outfit nào cho hôm nay?", "Đứng trước tủ đồ mà vẫn không biết mặc gì ư?"),
    ],
    "hook": [
        ("{topic_short}?", "Bạn đã biết về {topic} chưa?"),
        ("Đừng bỏ lỡ", "Khoan lướt qua, {topic} đang chờ bạn đấy."),
        ("{topic_short}", "{topic}. Xem hết video để rõ nhé."),
    ],
    "hook_promo": [
        ("{offer}", "Tin nóng: {offer}. Đừng bỏ lỡ!"),
        ("Giá cực sốc", "Cơ hội săn {topic} với giá tốt đã đến!"),
    ],
    "products": [
        ("Tủ đồ mùa {season}", "Từ {products}, tất cả đã sẵn sàng cho bạn."),
        ("Chọn món bạn thích", "Bộ sưu tập gồm {products}."),
        ("Phối sao cũng đẹp", "{products}. Phối kiểu nào cũng hợp."),
    ],
    "product": [
        ("{product}", "Giới thiệu đến bạn {product}."),
        ("Đây rồi: {product}", "Đây chính là {product} mà bạn đang tìm."),
        ("{topic_short}", "Giới thiệu đến bạn {topic}."),
    ],
    "style": [
        ("{tone_short}", "Phong cách {tone}, mặc lên là thấy tự tin."),
        ("Chất riêng của bạn", "Thiết kế theo phong cách {tone}."),
    ],
    "benefit": [
        ("{message_short}", "{message}."),
        ("{benefit_short}", "{benefit}."),
        ("Vì sao nên chọn?", "{message}. Đó là điều bạn xứng đáng có."),
    ],
    "benefit2": [("{benefit_short}", "{benefit}."), ("{point2_short}", "{point2}")],
    "audience": [
        ("Dành cho bạn", "Dành cho {audience}."),
        ("Ai cũng mặc đẹp", "Thiết kế hợp với {audience}."),
    ],
    "offer": [
        ("{offer}", "Đặc biệt: {offer}."),
        ("Giá chỉ {price}", "Giá chỉ {price}."),
    ],
    "urgency": [
        ("Số lượng có hạn", "Số lượng có hạn, nhanh tay kẻo lỡ."),
        ("Chỉ trong hôm nay", "Ưu đãi không chờ đợi ai đâu."),
    ],
    "cta_fashion": [
        ("Chọn outfit ngay", "Chọn ngay bộ đồ của bạn hôm nay nhé."),
        ("Lên đồ thôi!", "Nhắn tin ngay để được tư vấn phối đồ."),
    ],
    "cta": [
        ("Thử ngay hôm nay", "Đừng chần chừ, hãy thử ngay hôm nay."),
        ("Liên hệ ngay", "Liên hệ với chúng tôi ngay để biết thêm."),
        ("Theo dõi ngay", "Theo dõi để không bỏ lỡ video tiếp theo."),
    ],
    "point1": [("{point1_short}", "{point1}")],
    "point2": [("{point2_short}", "{point2}")],
    "point3": [("{point3_short}", "{point3}")],
    "summary": [
        ("Ghi nhớ nhé", "Tóm lại, {topic}."),
        ("Bạn thấy sao?", "Lưu video lại để xem khi cần nhé."),
    ],
    "opening": [("{topic_short}", "{topic}.")],
    "ending": [("Và bạn thì sao?", "Câu chuyện của bạn sẽ bắt đầu từ đâu?")],
    "headline": [("{topic_short}", "Tin mới: {topic}.")],
    "outro": [("Theo dõi tiếp", "Chúng tôi sẽ tiếp tục cập nhật.")],
    "verdict": [
        ("Đáng thử!", "Kết luận: rất đáng để bạn thử."),
        ("Chấm điểm cao", "Theo mình, đây là lựa chọn tốt."),
    ],
    "tagline": [("{message_short}", "{message}."), ("{brand}", "{brand}.")],
}

_PLANS: dict[str, tuple[str, ...]] = {
    "fashion": ("hook_fashion", "products", "style", "benefit", "audience", "cta_fashion"),
    "product": ("hook", "product", "point1", "benefit", "benefit2", "audience", "offer", "cta"),
    "promo": ("hook_promo", "product", "offer", "benefit", "urgency", "cta"),
    "edu": ("hook", "point1", "point2", "point3", "summary"),
    "story": ("opening", "point1", "point2", "point3", "ending"),
    "news": ("headline", "point1", "point2", "point3", "outro"),
    "review": ("hook", "product", "benefit", "point1", "point2", "verdict"),
    "cinematic": ("opening", "benefit", "point1", "tagline"),
}
# bố cục luân phiên để các cảnh không giống nhau (chỉ cho mẫu toàn khung)
_LAYOUTS = {
    "fashion": ("full", "card", "full", "split", "card", "full"),
    "promo": ("full", "card", "full", "card"),
    "story": ("full", "full", "card"),
}
_ROLE = {"hook_fashion": "hook", "hook_promo": "hook", "cta_fashion": "cta"}


def _fill(key: str, slots: dict[str, str], rng: random.Random) -> tuple[str, str] | None:
    usable = [
        (title, voice)
        for title, voice in _COPY[key]
        if all(slots.get(name) for name in re.findall(r"\{(\w+)\}", title + voice))
    ]
    if not usable:
        return None
    title, voice = rng.choice(usable)
    return title.format(**slots), voice.format(**slots)


def build_storyboard(
    text: str,
    media: list[str],
    *,
    template: str | None = None,
    aspect: str | None = None,
    seed: int = 1,
) -> dict[str, Any]:
    brief = parse_brief(text)
    name = template if template in TEMPLATES else choose_template(text)
    slots = _slots(brief, text, name)
    scenes: list[dict[str, Any]] = []
    used: set[str] = set()
    for key in _PLANS[name]:
        filled = _fill(key, slots, random.Random(f"{seed}:{key}"))  # noqa: S311 — không dùng bảo mật
        if filled is None or filled[1] in used:
            continue
        used.add(filled[1])
        role = _ROLE.get(key, key)
        title, voice = filled
        scene: dict[str, Any] = {
            "id": f"s{len(scenes) + 1:02d}",
            "role": role,
            "title": title.upper(),
            "voice": spoken(clean_text(voice)),
        }
        if media:
            scene["media"] = media[len(scenes) % len(media)]
            if name in _LAYOUTS:
                scene["layout"] = _LAYOUTS[name][len(scenes) % len(_LAYOUTS[name])]
        if key == "products" and slots["labels"]:
            scene["label"] = slots["labels"]
        if key in ("offer", "hook_promo") and slots["price"]:
            scene["price"] = slots["price"]
        if role == "cta":
            scene["cutout"] = bool(media)
            scene["layout"] = "full"
            scene["cta"] = slots["cta"] or ("Mua ngay" if name != "edu" else "Lưu lại")
        if role == "hook":
            scene["cutout"] = bool(media)
            scene["effects"] = ["shake", _particles(name)]
        if name == "review" and role == "verdict":
            scene["rating"] = 5
        if name == "edu" and key.startswith("point"):
            scene["step"] = int(key[-1])
        scenes.append(scene)
    board = {
        "version": 1,
        "template": name,
        "aspect": aspect if aspect in ("9:16", "16:9", "1:1") else "9:16",
        "seed": seed,
        "music": "auto",
        "sfx": True,
        "subtitles": True,
        "brand": slots["brand"],
        "brief": {k: v for k, v in brief.items() if k != "points"},
        "scenes": scenes,
    }
    if name == "news":
        board["ticker"] = slots["topic"]
    return board


def _particles(template: str) -> str:
    return {"fashion": "snow", "promo": "confetti", "story": "dust"}.get(template, "sparkle")


def normalize_storyboard(board: dict[str, Any]) -> dict[str, Any]:
    """Phân cảnh người dùng đã sửa: giữ nguyên lựa chọn, chỉ làm sạch và giới hạn."""
    scenes = []
    for i, raw in enumerate((board.get("scenes") or [])[:30]):
        scene = dict(raw)
        scene["id"] = f"s{i + 1:02d}"
        scene["title"] = clean_text(scene.get("title", ""))[:90]
        scene["voice"] = spoken(clean_text(scene.get("voice", "")))[:400]
        if scene.get("duration"):
            scene["duration"] = min(30.0, max(1.0, float(scene["duration"])))
        scenes.append(scene)
    return {**board, "version": 1, "scenes": scenes}
