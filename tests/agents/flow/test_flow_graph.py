"""Đồ thị khối của quy trình (ADR-0044): thứ tự chạy và các lỗi nối dây."""

from __future__ import annotations

from typing import Any

import pytest

from agents.flow.graph import GraphError, parse


def _graph(edges: list[tuple[str, str, str]], **kinds: str) -> dict[str, Any]:
    return {
        "nodes": [{"id": i, "type": t} for i, t in kinds.items()],
        "edges": [{"from": a, "to": b, "port": p} for a, b, p in edges],
    }


def test_sources_run_before_the_nodes_that_use_them() -> None:
    graph = _graph(
        [("cut", "vid", "outfit"), ("img", "cut", "image")], vid="video", cut="cutout", img="image"
    )
    order = [n.id for n in parse(graph)]
    assert order.index("img") < order.index("cut") < order.index("vid")


@pytest.mark.parametrize(
    ("graph", "message"),
    [
        ({"nodes": []}, "1 đến"),
        (_graph([], a="image"), "ít nhất một khối"),
        (_graph([("t", "c", "image")], t="text", c="cutout"), "Không nối được"),
        (_graph([("x", "c", "image")], c="cutout"), "không tồn tại"),
        (_graph([("a", "b", "image"), ("b", "a", "image")], a="cutout", b="cutout"), "vòng lặp"),
        (_graph([], a="magic"), "không hỗ trợ"),
    ],
)
def test_bad_graphs_are_rejected_with_a_reason(graph: dict[str, Any], message: str) -> None:
    with pytest.raises(GraphError, match=message):
        parse(graph)
