"""Mẫu HÌNH của 8 loại video (docs/22 §5). Dữ liệu thuần: màu, bố cục, chuyển động, nhạc."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Style:
    bg: tuple[int, int]  # gradient nền (ARGB)
    accent: int
    ink: int = 0xFFFFFFFF  # màu chữ
    on_accent: int = 0xFF101015  # chữ đặt trên nền accent
    layout: str = "full"  # full | card | split | cinema
    title_anim: str = "drop"  # drop | slide | pop | type | mask
    title_pos: float = 0.14  # phần chiều cao
    title_size: int = 104
    particles: str = "none"  # snow | sparkle | confetti | dust | none
    transition: str = "wipe"  # wipe | flash | zoom | slide | fade | circle
    motions: tuple[str, ...] = ("zoom_in", "pan_left", "zoom_out", "pan_right")
    grade: str = "none"  # warm | cool | punch | mono | none
    bpm: int = 100
    mood: str = "major"  # major | minor
    drums: bool = True
    min_scene: float = 2.6


STYLES: dict[str, Style] = {
    "fashion": Style(
        bg=(0xFF1B1420, 0xFF3A2430),
        accent=0xFFE9C58B,
        title_anim="mask",
        particles="snow",
        transition="wipe",
        grade="warm",
        bpm=96,
    ),
    "product": Style(
        bg=(0xFF0E1726, 0xFF1D3557),
        accent=0xFF4CC9F0,
        layout="card",
        title_anim="slide",
        particles="sparkle",
        transition="slide",
        grade="cool",
        bpm=104,
    ),
    "promo": Style(
        bg=(0xFF7A0019, 0xFFD90429),
        accent=0xFFFFD60A,
        title_anim="pop",
        title_size=124,
        particles="confetti",
        transition="flash",
        motions=("punch", "zoom_in", "punch", "pan_left"),
        grade="punch",
        bpm=128,
        min_scene=2.2,
    ),
    "edu": Style(
        bg=(0xFF0B3D2E, 0xFF14684E),
        accent=0xFF9BF6B0,
        layout="split",
        title_anim="type",
        transition="slide",
        motions=("zoom_in", "zoom_out"),
        bpm=88,
        drums=False,
        min_scene=3.2,
    ),
    "story": Style(
        bg=(0xFF201A2B, 0xFF4A3B63),
        accent=0xFFFFAFCC,
        title_anim="type",
        particles="dust",
        transition="fade",
        motions=("zoom_in", "tilt_up", "zoom_out"),
        grade="warm",
        bpm=76,
        mood="minor",
        drums=False,
        min_scene=3.4,
    ),
    "news": Style(
        bg=(0xFF06132B, 0xFF0B2A5B),
        accent=0xFFE63946,
        on_accent=0xFFFFFFFF,
        layout="split",
        title_anim="slide",
        transition="wipe",
        motions=("zoom_in", "pan_right"),
        grade="cool",
        bpm=112,
        mood="minor",
        min_scene=3.0,
    ),
    "review": Style(
        bg=(0xFF111111, 0xFF2B2B2B),
        accent=0xFFFF9F1C,
        layout="card",
        title_anim="pop",
        transition="zoom",
        grade="punch",
        bpm=108,
    ),
    "cinematic": Style(
        bg=(0xFF000000, 0xFF10131A),
        accent=0xFFD9B26F,
        layout="cinema",
        title_anim="mask",
        title_pos=0.2,
        title_size=88,
        particles="dust",
        transition="fade",
        motions=("zoom_in", "pan_left", "zoom_out"),
        grade="mono",
        bpm=72,
        mood="minor",
        drums=False,
        min_scene=3.6,
    ),
    "rv-cinematic": Style(
        bg=(0xFF07080D, 0xFF161A26),
        accent=0xFFD9B26F,
        title_anim="mask",
        title_pos=0.16,
        title_size=92,
        transition="fade",
        grade="warm",
        bpm=72,
        mood="minor",
        drums=False,
        min_scene=3.4,
    ),
    "rv-anime": Style(
        bg=(0xFF1B1035, 0xFF3A1E5C),
        accent=0xFFFF7AC6,
        title_anim="pop",
        title_pos=0.16,
        title_size=92,
        transition="slide",
        grade="none",
        bpm=104,
        mood="major",
        drums=True,
        min_scene=3.4,
    ),
    "rv-documentary": Style(
        bg=(0xFF101010, 0xFF242424),
        accent=0xFFE8E2D0,
        title_anim="slide",
        title_pos=0.16,
        title_size=92,
        transition="fade",
        grade="none",
        bpm=80,
        mood="minor",
        drums=False,
        min_scene=3.4,
    ),
    "rv-editorial": Style(
        bg=(0xFF1F1A14, 0xFF3A3024),
        accent=0xFFE9C58B,
        title_anim="type",
        title_pos=0.16,
        title_size=92,
        transition="wipe",
        grade="warm",
        bpm=88,
        mood="major",
        drums=False,
        min_scene=3.4,
    ),
    "rv-fantasy": Style(
        bg=(0xFF0B1220, 0xFF2A1B3D),
        accent=0xFFFFC857,
        title_anim="mask",
        title_pos=0.16,
        title_size=92,
        transition="fade",
        grade="warm",
        bpm=84,
        mood="minor",
        drums=True,
        min_scene=3.4,
    ),
    "rv-professional": Style(
        bg=(0xFF0E1726, 0xFF1D3557),
        accent=0xFF4CC9F0,
        title_anim="slide",
        title_pos=0.16,
        title_size=92,
        transition="slide",
        grade="cool",
        bpm=92,
        mood="major",
        drums=False,
        min_scene=3.4,
    ),
    "rv-viral": Style(
        bg=(0xFF5A0A28, 0xFFB5173A),
        accent=0xFFFFD60A,
        title_anim="pop",
        title_pos=0.16,
        title_size=92,
        transition="flash",
        grade="punch",
        bpm=120,
        mood="major",
        drums=True,
        min_scene=3.4,
    ),
}


def style_of(name: str) -> Style:
    return STYLES.get(name, STYLES["product"])
