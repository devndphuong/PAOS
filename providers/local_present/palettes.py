"""Bảng màu để kênh chọn. Tách riêng để giao diện đọc được mà không phải nạp bộ vẽ."""

from __future__ import annotations

from typing import Any

YELLOW, CORAL, TEAL = 0xFFFFD447, 0xFFFF6B57, 0xFF1FA6A2
# Bảng màu của kênh: tên, các màu tia sáng, màu nhấn của chữ, màu nhãn.
PALETTES: dict[str, dict[str, Any]] = {
    "sky": {"name": "Xanh trời", "rays": (0xFF3E7BE8, 0xFF6FA6FF, 0xFF2F63C9, 0xFFA9CBFF),
            "pop": YELLOW, "tag": CORAL},
    "sun": {"name": "Vàng nắng", "rays": (0xFFFFC93C, 0xFFFFF0B8, 0xFFFFB02E, 0xFFFF8A4C),
            "pop": 0xFFFF5A43, "tag": TEAL},
    "jade": {"name": "Xanh ngọc", "rays": (0xFF1FA6A2, 0xFF58CFC9, 0xFF178D89, 0xFF9BE8DF),
             "pop": YELLOW, "tag": CORAL},
    "coral": {"name": "San hô", "rays": (0xFFFF6B57, 0xFFFF9A84, 0xFFF2503F, 0xFFFFC9A8),
              "pop": YELLOW, "tag": 0xFF3C2C6B},
    "night": {"name": "Tím đêm", "rays": (0xFF2B2140, 0xFF5A3FA0, 0xFF3C2C6B, 0xFF8E6BFF),
              "pop": YELLOW, "tag": CORAL},
    "leaf": {"name": "Xanh lá", "rays": (0xFF3C9D5B, 0xFF7CCB8F, 0xFF2C8249, 0xFFC4EBC0),
             "pop": YELLOW, "tag": CORAL},
}  # fmt: skip
