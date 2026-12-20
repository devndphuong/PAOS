"""Đồ thị khối: kiểm tra và xếp thứ tự chạy. Thuần dữ liệu, không gọi gì."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MAX_NODES = 40
_VISITING, _DONE = 1, 2
# loại khối -> (cổng vào: kiểu nhận, kiểu đầu ra)
NODE_TYPES: dict[str, tuple[dict[str, str], str | None]] = {
    "image": ({}, "image"),
    "text": ({}, "text"),
    "note": ({}, None),
    "cutout": ({"image": "image"}, "image"),
    "boards": ({"outfit": "image", "model": "image", "text": "text"}, "image"),
    "video": ({"outfit": "image", "model": "image", "text": "text"}, "video"),
}
ACTION_TYPES = ("cutout", "boards", "video")


class GraphError(ValueError):
    pass


@dataclass(frozen=True)
class Node:
    id: str
    type: str
    data: dict[str, Any]
    inputs: dict[str, list[str]]  # cổng -> id các khối nối vào, theo thứ tự nối


def parse(graph: Any) -> list[Node]:
    """Các khối theo thứ tự chạy được (nguồn trước, đích sau). Ném `GraphError` nếu sai."""
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list):
        raise GraphError("Quy trình không có khối nào")
    raw = graph["nodes"]
    if not raw or len(raw) > MAX_NODES:
        raise GraphError(f"Quy trình cần từ 1 đến {MAX_NODES} khối")
    kinds: dict[str, str] = {}
    data: dict[str, dict[str, Any]] = {}
    for item in raw:
        node_id, kind = str(item.get("id") or ""), str(item.get("type") or "")
        if not node_id or node_id in kinds:
            raise GraphError("Mỗi khối cần một mã riêng")
        if kind not in NODE_TYPES:
            raise GraphError(f"Loại khối không hỗ trợ: {kind}")
        kinds[node_id], data[node_id] = kind, dict(item.get("data") or {})

    inputs: dict[str, dict[str, list[str]]] = {n: {} for n in kinds}
    for edge in graph.get("edges") or []:
        source, target = str(edge.get("from") or ""), str(edge.get("to") or "")
        port = str(edge.get("port") or "")
        if source not in kinds or target not in kinds:
            raise GraphError("Dây nối trỏ tới khối không tồn tại")
        accepts = NODE_TYPES[kinds[target]][0].get(port)
        if accepts is None or NODE_TYPES[kinds[source]][1] != accepts:
            raise GraphError(
                f"Không nối được {kinds[source]} vào cổng '{port}' của {kinds[target]}"
            )
        inputs[target].setdefault(port, []).append(source)

    ordered: list[Node] = []
    state: dict[str, int] = {}

    def visit(node_id: str) -> None:
        if state.get(node_id) == _DONE:
            return
        if state.get(node_id) == _VISITING:
            raise GraphError("Dây nối tạo thành vòng lặp")
        state[node_id] = _VISITING
        for sources in inputs[node_id].values():
            for source in sources:
                visit(source)
        state[node_id] = _DONE
        ordered.append(Node(node_id, kinds[node_id], data[node_id], inputs[node_id]))

    for node_id in kinds:
        visit(node_id)
    if not any(n.type in ACTION_TYPES for n in ordered):
        raise GraphError("Thêm ít nhất một khối Tách nền, Ảnh phong cách hoặc Video")
    return ordered
