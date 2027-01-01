"""Các bước nối tài khoản, mỗi bước đúng một trang cần mở (ADR-0072). Đọc lại ngày 2027-01-01."""

from __future__ import annotations

_GOOGLE, _META = "https://console.cloud.google.com", "https://developers.facebook.com"
_TIKTOK = "https://developers.tiktok.com"
TIKTOK_BACK = "http://127.0.0.1:*/oauth/tiktok/callback/"

_STEPS: dict[str, tuple[tuple[str, str], ...]] = {
    "youtube": (  # Personal: không hết hạn 7 ngày, không phải xác minh, chỉ chủ tài khoản dùng
        ("Đăng nhập Google bằng tài khoản đang quản lý các kênh YouTube của bạn. Chỉ tài khoản này "
         "mới nối được về sau.", "https://studio.youtube.com/"),
        ("Tạo app cá nhân: để “Create a new project”, chọn loại “Desktop app”, rồi tải tệp JSON.",
         f"{_GOOGLE}/auth/overview/personal"),
        ("Trong đúng dự án vừa tạo, bật “YouTube Data API v3”: bấm Enable.",
         f"{_GOOGLE}/apis/library/youtube.googleapis.com"),
        ("Cũng trong dự án đó, bật “YouTube Analytics API” để PAOS đọc được tỷ lệ xem hết.",
         f"{_GOOGLE}/apis/library/youtubeanalytics.googleapis.com"),
        ("Chọn tệp vừa tải ở ô dưới đây, rồi bấm Nối.", ""),
    ),
    "facebook": (
        ("Tạo app, chọn mục đích quản lý Trang. Xong chuyển app sang “Live”; để ở chế độ phát "
         "triển thì chỉ bạn thấy bài.", f"{_META}/apps/creation/"),
        ("Mở Graph API Explorer, chọn app vừa tạo, xin các quyền: pages_show_list, "
         "pages_read_engagement, pages_manage_posts, pages_manage_engagement, read_insights. Bấm "
         "Generate Access Token.", f"{_META}/tools/explorer/"),
        ("Dán App ID và App secret (ở App settings, Basic) để token dùng được lâu dài.",
         f"{_META}/apps/"),
        ("Dán token, bấm Tìm Trang, chọn Trang của kênh này.", ""),
    ),
    "tiktok": (
        ("Tạo app, thêm “Login Kit” và “Content Posting API”, khai nền tảng Desktop.",
         f"{_TIKTOK}/apps/"),
        (f"Khai địa chỉ trả về: {TIKTOK_BACK}", ""),
        ("Xin các quyền user.info.basic, video.upload, video.list. Nếu dùng Sandbox thì thêm tài "
         "khoản TikTok của bạn vào danh sách thử.", ""),
        ("Dán Client key và Client secret, rồi bấm Nối.", ""),
        ("TikTok chỉ cho gửi bản nháp vào Hộp thư: bạn mở TikTok, dán chú thích và bấm đăng.", ""),
    ),
}  # fmt: skip


def guide() -> dict[str, list[dict[str, str]]]:
    return {k: [{"text": t, "page": p} for t, p in rows] for k, rows in _STEPS.items()}
