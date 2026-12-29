# ruff: noqa: E501, PLR2004 — bảng kích thước đồ vật
"""Đồ vật và đồ đạc 3D dựng bằng hình khối đơn giản, tô cùng kiểu với nhân vật (ADR-0054).

Tự dựng trong mã nên không phụ thuộc file tải về và không vướng giấy phép. Mỗi món là danh sách
khối: (kiểu, tâm, kích thước, màu). Gốc tọa độ là chỗ tay nắm (đồ cầm) hoặc mặt sàn (đồ đạc)."""

from __future__ import annotations

import itertools
import math
from typing import Any

import numpy as np

Part = tuple[str, tuple[float, float, float], tuple[float, float, float], int]
_WOOD, _DARK, _WHITE = 0xA9713F, 0x6B4527, 0xF5F2EC

_BLOOMS = [
    (0.058 if i < 7 else 0.026 if i < 10 else 0.0, i * (0.9 if i < 7 else 2.1),
     0.0 if i < 7 else 0.026 if i < 10 else 0.04, (0xF26A8D, 0xFFD257, 0xFFFFFF, 0xF59AB5)[i % 4])
    for i in range(11)
]  # fmt: skip
_LENS: list[Part] = [("ring", (s * 0.041, 0, 0), (0.034, 0.0032, 0.031), 0x33303A) for s in (-1, 1)]

THINGS: dict[str, list[Part]] = {
    "book": [("box", (0, 0.06, 0), (0.15, 0.21, 0.032), 0xC2413B),
             ("box", (0.006, 0.06, 0), (0.145, 0.195, 0.024), _WHITE)],
    "phone": [("box", (0, 0.05, 0), (0.075, 0.155, 0.012), 0x23252E),
              ("box", (0, 0.05, 0.005), (0.066, 0.138, 0.006), 0x8FD0F5)],
    "cup": [("tube", (0, 0.02, 0), (0.042, 0.1, 0.036), 0xF3F6FA),
            ("tube", (0, 0.068, 0), (0.038, 0.008, 0.038), 0x9C6237)],
    "flower": [("tube", (0, -0.01, 0), (0.05, 0.13, 0.014), 0xF7D9E0),
               ("tube", (0, 0.06, 0), (0.062, 0.05, 0.045), 0x6FA368),
               *[("ball", (r * math.cos(a), 0.1 + h, r * math.sin(a)), (0.03, 0.028, 0.03), c)
                 for r, a, h, c in _BLOOMS]],
    "bag": [("box", (0, -0.19, 0), (0.27, 0.22, 0.1), 0x3E6E8E),
            ("box", (-0.07, -0.04, 0), (0.014, 0.1, 0.014), 0x2A4C63),
            ("box", (0.07, -0.04, 0), (0.014, 0.1, 0.014), 0x2A4C63),
            ("box", (0, 0.006, 0), (0.154, 0.014, 0.014), 0x2A4C63)],
    "gift": [("box", (0, 0.05, 0.05), (0.17, 0.14, 0.17), 0xE0524D),
             ("box", (0, 0.05, 0.05), (0.03, 0.144, 0.174), 0xFFD257),
             ("box", (0, 0.05, 0.05), (0.174, 0.144, 0.03), 0xFFD257),
             ("ball", (-0.03, 0.14, 0.05), (0.034, 0.022, 0.02), 0xFFD257),
             ("ball", (0.03, 0.14, 0.05), (0.034, 0.022, 0.02), 0xFFD257)],
    "letter": [("box", (0, 0.05, 0), (0.19, 0.125, 0.006), 0xFFF6E0),
               ("ball", (0, 0.05, 0.004), (0.016, 0.016, 0.006), 0xC2413B)],
    "umbrella": [("tube", (0, -0.2, 0), (0.05, 0.5, 0.008), 0x4B63B5),
                 ("tube", (0, 0.09, 0), (0.009, 0.14, 0.009), _DARK)],
    "ball": [("ball", (0, 0.05, 0.06), (0.11, 0.11, 0.11), 0xF08A3C)],
    "bowl": [("tube", (0, 0.03, 0.03), (0.075, 0.06, 0.035), 0xF3F6FA),
             ("ball", (0, 0.062, 0.03), (0.066, 0.034, 0.066), 0xFFFFFF)],
    "key": [("ball", (0, 0.03, 0), (0.026, 0.026, 0.006), 0xE8B93E),
            ("box", (0, -0.025, 0), (0.01, 0.07, 0.006), 0xE8B93E)],
    "money": [("box", (0, 0.03, 0), (0.16, 0.07, 0.01), 0x6FB08A),
              ("ball", (0, 0.03, 0.005), (0.02, 0.02, 0.003), 0xDCEFE2)],
    "box": [("box", (0, 0.03, 0.1), (0.32, 0.24, 0.26), 0xC99A62),
            ("box", (0, 0.03, 0.1), (0.05, 0.244, 0.264), 0xE3C396)],
    "bottle": [("tube", (0, 0.02, 0), (0.034, 0.16, 0.034), 0x4E9AC4),
               ("tube", (0, 0.12, 0), (0.016, 0.045, 0.03), 0x4E9AC4),
               ("tube", (0, 0.15, 0), (0.018, 0.02, 0.018), 0x2B2F3A)],
    "cake": [("tube", (0, 0.05, 0.08), (0.12, 0.09, 0.12), 0xFFF1E0),
             ("tube", (0, 0.099, 0.08), (0.122, 0.014, 0.122), 0xF5A3B7),
             ("ball", (0, 0.12, 0.08), (0.02, 0.02, 0.02), 0xD63C3C)],
    "laptop": [("box", (0, 0.0, 0.1), (0.3, 0.014, 0.21), 0xC8CDD6),
               ("box", (0, 0.1, 0.0), (0.3, 0.2, 0.012), 0x9EA5B3)],
    "glasses": [*_LENS, ("box", (0, 0.006, 0), (0.018, 0.004, 0.004), 0x33303A),
                *[("box", (s * 0.077, 0.004, -0.05), (0.004, 0.005, 0.1), 0x33303A) for s in (-1, 1)]],
    "cane": [("tube", (0, -0.36, 0), (0.011, 0.76, 0.011), _DARK),
             ("box", (0, 0.022, 0.02), (0.022, 0.022, 0.11), _DARK)],
    "chair": [("box", (0, 0.42, -0.04), (0.46, 0.05, 0.44), _WOOD),
              ("box", (0, 0.72, -0.25), (0.44, 0.34, 0.035), _WOOD),
              *[("box", (x, 0.21, z), (0.045, 0.42, 0.045), _DARK)
                for x in (-0.2, 0.2) for z in (-0.23, 0.15)],
              *[("box", (x, 0.55, -0.25), (0.045, 0.28, 0.04), _DARK) for x in (-0.2, 0.2)]],
    "bed": [("box", (0, 0.24, -0.05), (2.05, 0.22, 0.95), _WOOD),
            ("box", (0, 0.4, -0.05), (1.98, 0.14, 0.9), _WHITE),
            ("box", (-1.03, 0.5, -0.05), (0.06, 0.75, 0.95), _DARK),
            ("ball", (-0.78, 0.5, -0.05), (0.2, 0.07, 0.3), 0xDCE8F5)],
    "frame": [("box", (-0.44, 1.03, 0), (0.08, 2.06, 0.12), _DARK),
              ("box", (0.44, 1.03, 0), (0.08, 2.06, 0.12), _DARK),
              ("box", (0, 2.08, 0), (0.96, 0.08, 0.12), _DARK)],
    "door": [("box", (0.4, 1.02, 0), (0.8, 2.02, 0.045), 0xB98250),
             ("box", (0.4, 1.45, 0.024), (0.56, 0.8, 0.012), 0xA06D3E),
             ("box", (0.4, 0.5, 0.024), (0.56, 0.66, 0.012), 0xA06D3E),
             ("ball", (0.72, 1.0, 0.05), (0.03, 0.03, 0.03), 0xE8C35A)],
}  # fmt: skip


def _box() -> tuple[Any, Any]:
    points, normals = [], []
    for axis in range(3):
        for sign in (-1.0, 1.0):
            n = np.zeros(3)
            n[axis] = sign
            u, v = np.roll(n, 1), np.roll(n, 2)
            corner = [n + a * u + b * v for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            for i in (0, 1, 2, 0, 2, 3):
                points.append(corner[i] * 0.5)
                normals.append(n)
    return np.array(points), np.array(normals)


def _round(rows: list[tuple[float, float, float, float]], turns: int = 22) -> tuple[Any, Any]:
    """Khối tròn xoay từ các vành (bán kính, cao, pháp tuyến ngang, pháp tuyến dọc)."""
    points, normals = [], []
    ring = np.linspace(0, math.tau, turns + 1)
    for (r0, y0, h0, v0), (r1, y1, h1, v1) in itertools.pairwise(rows):
        for a, b in itertools.pairwise(ring):
            quad = [
                (r0, y0, h0, v0, a),
                (r0, y0, h0, v0, b),
                (r1, y1, h1, v1, b),
                (r1, y1, h1, v1, a),
            ]
            for i in (0, 2, 1, 0, 3, 2):
                r, y, h, v, angle = quad[i]
                points.append((r * math.cos(angle), y, r * math.sin(angle)))
                normals.append((h * math.cos(angle), v, h * math.sin(angle)))
    return np.array(points), np.array(normals)


def _tube(low: float, high: float) -> tuple[Any, Any]:
    """Ống loe: bán kính dưới, bán kính trên, cao 1, có nắp."""
    return _round(
        [(0, -0.5, 0, -1), (low, -0.5, 0, -1), (low, -0.5, 1, 0), (high, 0.5, 1, 0),
         (high, 0.5, 0, 1), (0, 0.5, 0, 1)]
    )  # fmt: skip


def _ball() -> tuple[Any, Any]:
    arc = np.linspace(-math.pi / 2, math.pi / 2, 13)
    return _round([(math.cos(a), math.sin(a), math.cos(a), math.sin(a)) for a in arc])


def _ring(size: tuple[float, float, float]) -> tuple[Any, Any]:
    """Vòng dẹt đứng (gọng kính): bán kính ngang, bề dày, bán kính dọc."""
    points, normals = [], []
    wide, thick, high = size
    around, tube = np.linspace(0, math.tau, 33), np.linspace(0, math.tau, 9)

    def spot(a: float, b: float) -> tuple[Any, Any]:
        out = np.array([math.cos(a), math.sin(a), 0.0])
        normal = out * math.cos(b) + np.array([0.0, 0.0, math.sin(b)])
        return np.array([wide, high, 0.0]) * out + normal * thick, normal

    for a0, a1 in itertools.pairwise(around):
        for b0, b1 in itertools.pairwise(tube):
            quad = [spot(a0, b0), spot(a1, b0), spot(a1, b1), spot(a0, b1)]
            for i in (0, 1, 2, 0, 2, 3):
                points.append(quad[i][0])
                normals.append(quad[i][1])
    return np.array(points), np.array(normals)


def vertices(name: str) -> Any:
    """[vị trí, pháp tuyến, màu] của một món, sẵn sàng ghi ra GPU."""
    out = []
    for kind, centre, size, color in THINGS[name]:
        if kind == "box":
            at, normal = _box()
            scale = np.array(size)
        elif kind == "ball":
            at, normal = _ball()
            scale = np.array(size)
        elif kind == "ring":
            at, normal = _ring(size)
            scale = np.ones(3)
        else:  # tube: (bán kính trên, cao, bán kính dưới)
            at, normal = _tube(size[2], size[0])
            scale = np.array([1.0, size[1], 1.0])
        normal = normal / scale
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
        rgb = np.array([(color >> 16) & 255, (color >> 8) & 255, color & 255]) / 255
        out.append(np.hstack([at * scale + np.array(centre), normal, np.tile(rgb, (len(at), 1))]))
    return np.vstack(out).astype("f4")
