"""Thư mục theo tên việc, xem/đổi tên/xóa (ADR-0041), chờ CPU thay vì đánh hỏng việc."""

from __future__ import annotations

from apps.paosd.job_folder import folder_name, slug


def test_slug_removes_vietnamese_accents_and_unsafe_characters() -> None:
    assert slug("Giới thiệu Bình nước: ĐẸP/bền?!") == "gioi-thieu-binh-nuoc-dep-ben"
    assert slug("../..") == "viec"
    assert folder_name(7, "Video A") == "0007-video-a"
    assert len(slug("a" * 300)) == 50
