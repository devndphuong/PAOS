"""Hồ sơ kênh và màn tổng quan các kênh của chủ sở hữu (ADR-0070).

Kênh là thương hiệu thuộc tổ chức "own"; khách hàng là tổ chức "client" và không bao giờ vào đây.
Nhờ vậy kênh thừa hưởng trọn việc tách dữ liệu của ADR-0067."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import aiosqlite

from agents.present.agent import STYLES
from agents.strategist import library
from kernel import clock, scope
from kernel.state.db import StateStore
from providers import media_common as mc
from providers.local_present.palettes import PALETTES
from providers.local_voice.adapter import voices as installed

HOSTS = {
    "office_man": "Nam áo vest", "kind_woman": "Nữ tóc nâu, áo hồng", "blond_man": "Nam tóc vàng",
    "bright_woman": "Nữ tóc vàng", "grandfather": "Ông", "grandmother": "Bà", "boy": "Bé trai",
    "girl": "Bé gái", "glasses_man": "Nam đeo kính", "office_woman": "Nữ áo vest",
}  # fmt: skip
MUSIC = {"cute": "Vui nhẹ", "chill": "Thư giãn", "fashion": "Sôi động", "luxury": "Sang, chậm",
         "drop": "Mạnh, dồn dập"}  # fmt: skip
AUTOPOST = {
    "ask": "Không: tôi bấm đăng từng bài",
    "approved": "Tôi duyệt video xong là tự lên lịch",
    "plan": "Tôi duyệt kế hoạch là dựng và đăng luôn",
}
YES_NO = {"no": "Không", "yes": "Có"}
PLATFORMS = {"tiktok": "TikTok", "facebook": "Facebook", "youtube": "YouTube"}


@dataclass(frozen=True)
class Field:
    label: str
    group: str
    hint: str = ""
    kind: str = "text"  # text | line | one | many
    options: dict[str, str] = field(default_factory=dict)


def voices() -> dict[str, str]:
    """Giọng Việt đã cài trên máy. Chưa cài thì rỗng, và hồ sơ để trống mục này."""
    return {code: label for label, code in installed(mc.ai_dir())}


def profile_fields() -> dict[str, Field]:
    """Mọi mục của hồ sơ. Mục nào PAOS chưa tự dùng khi dựng thì nói rõ trong gợi ý."""
    kinds = {k: v["name"] for k, v in library.channel_kinds().items()}
    able = {k: f["name"] for k, f in library.formats().items() if f["state"] == "auto"}
    return {
        "niche": Field("Lĩnh vực", "Bản sắc", "Cần có trước khi giao việc", "line"),
        "kind": Field("Loại kênh", "Bản sắc", "Quyết định tiêu chí chất lượng", "one", kinds),
        "about": Field("Giới thiệu", "Bản sắc"),
        "positioning": Field("Định vị, điểm khác biệt", "Bản sắc"),
        "tone": Field("Giọng điệu", "Bản sắc"),
        "language": Field("Ngôn ngữ", "Bản sắc", "Để trống là tiếng Việt", "line"),
        "audience": Field("Khán giả mục tiêu", "Khán giả", "Cần có trước khi giao việc"),
        "demographics": Field("Độ tuổi, nơi sống, nghề nghiệp", "Khán giả", "Chỉ ghi khi biết"),
        "problems": Field("Vấn đề và mối quan tâm của họ", "Khán giả"),
        "objective": Field("Mục tiêu chính", "Chiến lược", "", "one", library.OBJECTIVES),
        "goals": Field("Mục tiêu kết quả", "Chiến lược", "Ví dụ: 1.000 người theo dõi"),
        "pillars": Field("Chuyên mục nội dung", "Chiến lược", "Mỗi dòng một chuyên mục"),
        "rules": Field("Quy tắc nội dung", "Chiến lược"),
        "avoid": Field("Từ ngữ, chủ đề cần tránh", "Chiến lược", "Cách nhau bằng dấu phẩy"),
        "cta": Field("Lời kêu gọi quen dùng", "Chiến lược", "", "line"),
        "formats": Field(
            "Định dạng được dùng", "Sản xuất",
            "Không chọn gì: AI Manager luân phiên các định dạng dùng chung", "many", able,
        ),
        "platforms": Field("Nền tảng đăng", "Sản xuất", "", "many", PLATFORMS),
        "schedule": Field("Giờ đăng ưa thích", "Sản xuất", "Ví dụ: 19:30", "line"),
        "autopost": Field(
            "Tự động đăng", "Đăng bài", "Chỉ áp dụng cho kế hoạch duyệt từ lúc này trở đi",
            "one", AUTOPOST,
        ),
        "youtube": Field(
            "Khung hình trên YouTube", "Đăng bài",
            "Để trống là dựng cả hai. Lúc duyệt và lúc đăng bạn vẫn đổi được từng bài",
            "one", library.YOUTUBE,
        ),
        "ai_label": Field(
            "Khai báo nội dung AI trên YouTube", "Đăng bài",
            "YouTube yêu cầu khai khi có hình hoặc tiếng AI trông như thật", "one", YES_NO,
        ),
        "kids": Field("Nội dung dành cho trẻ em", "Đăng bài", "", "one", YES_NO),
        "quality": Field("Tiêu chí duyệt riêng của kênh", "Sản xuất", "Mỗi dòng một tiêu chí"),
        "facts": Field(
            "Tư liệu nền của kênh", "Chiến lược",
            "Dữ kiện đúng để AI dựa vào khi viết: sản phẩm, giá, kiến thức. Chỉ kênh này dùng",
        ),
        "host": Field(
            "Người dẫn", "Hình và tiếng", "Để trống: video không có nhân vật", "one", HOSTS
        ),
        "voice": Field("Giọng đọc", "Hình và tiếng", "Để trống: theo người dẫn", "one", voices()),
        "palette": Field("Bảng màu", "Hình và tiếng", "", "one",
                         {k: v["name"] for k, v in PALETTES.items()}),
        "art": Field("Phong cách tranh", "Hình và tiếng", "", "one",
                     {k: v[0] for k, v in STYLES.items()}),
        "music": Field("Nhạc nền", "Hình và tiếng", "", "one", MUSIC),
        "visual": Field("Ghi chú hình ảnh", "Hình và tiếng", "Ghi chú cho bạn, bộ dựng không đọc"),
    }  # fmt: skip


def clean_profile(values: dict[str, Any]) -> dict[str, Any]:
    """Kiểm mọi mục; giá trị lạ là lỗi, không lẳng lặng bỏ."""
    fields, out = profile_fields(), {}
    unknown = set(values) - set(fields)
    if unknown:
        raise ValueError(f"Mục hồ sơ không hợp lệ: {', '.join(sorted(unknown))}")
    for key, value in values.items():
        spec = fields[key]
        if (spec.kind == "many") != isinstance(value, list):
            raise ValueError(f"{spec.label}: sai kiểu dữ liệu")
        chosen = value if isinstance(value, list) else [value] if spec.kind == "one" else []
        wrong = [str(v) for v in chosen if v and v not in spec.options]
        if wrong:
            raise ValueError(f"{spec.label}: không có lựa chọn {', '.join(wrong)}")
        out[key] = list(dict.fromkeys(value)) if isinstance(value, list) else str(value).strip()
    return out


async def overview(store: StateStore, tree: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Từng kênh của chủ sở hữu: sản xuất, lịch tới, chỗ hỏng, tư liệu, chi phí đo được."""
    scope.require("admin")
    now = clock.now().isoformat()

    async def _select(conn: aiosqlite.Connection) -> dict[str, list[Any]]:
        async def rows(sql: str, *params: Any) -> list[Any]:
            return list(await (await conn.execute(sql, params)).fetchall())

        return {
            "states": await rows(
                "SELECT brand_id, state, COUNT(*) FROM contents GROUP BY brand_id, state"
            ),
            "mix": await rows(
                "SELECT brand_id, COALESCE(json_extract(body_json, '$.format'), ''), COUNT(*) "
                "FROM contents WHERE state != 'CANCELLED' "
                "AND json_extract(body_json, '$.own') IS NULL GROUP BY 1, 2 ORDER BY 3 DESC"
            ),
            "coming": await rows(
                "SELECT brand_id, title, planned_at, state FROM contents WHERE state NOT IN "
                "('CANCELLED','PUBLISHED') AND julianday(planned_at) >= julianday(?) "
                "ORDER BY julianday(planned_at)",
                now,
            ),
            "failed": await rows(
                "SELECT brand_id, title, error FROM contents WHERE state = 'NEEDS_ATTENTION'"
            ),
            "campaigns": await rows(
                "SELECT brand_id, name FROM campaigns WHERE state = 'ACTIVE' ORDER BY created_at"
            ),
            "accounts": await rows(
                "SELECT brand_id, platform, handle, state FROM social_accounts "
                "WHERE state != 'ARCHIVED'"
            ),
            "costs": await rows(
                "SELECT p.brand_id, c.currency, SUM(c.amount) FROM cost_entries c "
                "JOIN processes p USING (process_id) GROUP BY 1, 2 HAVING SUM(c.amount) > 0"
            ),
        }

    data = await store.read(_select)
    out = []
    for org in tree:
        if org["kind"] != "own" or org["state"] != "ACTIVE":
            continue
        for brand in org["brands"]:
            mine = {
                name: [r[1:] for r in rows if r[0] == brand["brand_id"]]
                for name, rows in data.items()
            }
            out.append(
                {
                    **brand,
                    "missing": library.missing(brand["profile"]),
                    "states": {r[0]: r[1] for r in mine["states"]},
                    "mix": [
                        {"format": library.formats().get(r[0], {}).get("name", ""), "count": r[1]}
                        for r in mine["mix"]
                    ],
                    "coming": [
                        {"title": r[0], "planned_at": r[1], "state": r[2]}
                        for r in mine["coming"][:3]
                    ],
                    "failed": [{"title": r[0], "error": r[1]} for r in mine["failed"][:5]],
                    "campaigns": [r[0] for r in mine["campaigns"]],
                    "accounts": [
                        {"platform": r[0], "handle": r[1], "state": r[2]} for r in mine["accounts"]
                    ],
                    "costs": [{"currency": r[0], "amount": r[1]} for r in mine["costs"]],
                }
            )
    return out
