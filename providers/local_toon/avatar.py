# ruff: noqa: PLR2004
"""Nhân vật 3D chuẩn VRM 0.x: đọc file, đặt dáng bằng xương, tóc và váy đung đưa (ADR-0052).

Quy ước: mét, Y hướng lên, nhân vật quay mặt về +Z (phía máy quay), tay trái ở +X. File VRM 0.x quay
mặt về -Z nên mọi phép quay được đổi trục khi đưa vào xương."""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from typing import Any

import numpy as np

from providers.local_toon.acting import REST, Pose, smooth
from providers.local_toon.blocking import State

_TYPES = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
_HOLD = (112.0, 640.0)  # tay cầm đồ ở ngang bụng
_FLIP = np.diag([-1.0, 1.0, -1.0])
_FINGERS = ("Index", "Middle", "Ring", "Little")
_JOINTS = ("Proximal", "Intermediate", "Distal")
# độ gập ngón (độ) theo kiểu bàn tay: ngón trỏ, các ngón còn lại, ngón cái
_CURL = {
    "rest": (22, 30, 26),
    "open": (4, 9, 2),
    "fist": (72, 78, 38),
    "point": (2, 78, 38),
    "grip": (58, 62, 30),
}
# nét mặt -> (nhóm mắt, nhóm mày, nhóm miệng, độ mạnh)
_MOOD = {
    "happy": ("Joy", "Joy", "Joy", 0.45), "laugh": ("Joy", "Joy", "Joy", 1.0),
    "sad": ("Sorrow", "Sorrow", "Sorrow", 0.75), "cry": ("Sorrow", "Sorrow", "Sorrow", 1.0),
    "angry": ("Angry", "Angry", "Angry", 0.9),
    "surprised": ("Surprised", "Surprised", "Surprised", 0.8),
    "worried": ("Sorrow", "Sorrow", "Down", 0.5), "shy": ("Fun", "Sorrow", "Fun", 0.45),
    "thinking": ("", "Surprised", "Down", 0.35), "loving": ("Fun", "Joy", "Fun", 0.7),
    "scared": ("Surprised", "Sorrow", "Sorrow", 0.8), "neutral": ("", "Joy", "Fun", 0.42),
}  # fmt: skip


def rot(axis: str, angle: float) -> Any:
    c, s = math.cos(angle), math.sin(angle)
    if axis == "x":
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis == "y":
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def _unit(v: Any) -> Any:
    return v / max(1e-9, float(np.linalg.norm(v)))


def _aim(rest: Any, way: Any, pole: Any) -> Any:
    """Phép quay đưa một khúc chân từ hướng gốc `rest` về `way`, đầu gối chĩa về `pole`."""
    a = _unit(rest)
    front = np.array([0.0, 0.0, 1.0])
    b = _unit(front - a * float(front @ a))
    pole = _unit(pole - way * float(pole @ way))
    return np.stack([way, pole, np.cross(way, pole)], 1) @ np.stack([a, b, np.cross(a, b)], 1).T


def _mix2(a: tuple[float, float], b: tuple[float, float], k: float) -> tuple[float, float]:
    return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k


def _from_quat(q: list[float]) -> Any:
    x, y, z, w = q
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


class Model:
    """Dữ liệu tĩnh của một file VRM."""

    def __init__(self, path: Path) -> None:
        raw = path.read_bytes()
        size = struct.unpack("<I", raw[12:16])[0]
        self.doc: dict[str, Any] = json.loads(raw[20 : 20 + size])
        self._bin = memoryview(raw)[28 + size :]
        self.vrm: dict[str, Any] = self.doc["extensions"]["VRM"]
        nodes = self.doc["nodes"]
        count = len(nodes)
        self.parent = np.full(count, -1)
        for i, node in enumerate(nodes):
            for child in node.get("children", []):
                self.parent[child] = i
        self.children = [list(n.get("children", [])) for n in nodes]
        self.offset = np.array([n.get("translation", [0, 0, 0]) for n in nodes], float)
        self.turn = np.array([_from_quat(n.get("rotation", [0, 0, 0, 1])) for n in nodes], float)
        depth = np.zeros(count, int)
        order = sorted(range(count), key=self._depth_of)
        for i in order:
            depth[i] = 0 if self.parent[i] < 0 else depth[self.parent[i]] + 1
        self.levels = [np.flatnonzero(depth == d) for d in range(depth.max() + 1)]
        self.bone = {b["bone"]: b["node"] for b in self.vrm["humanoid"]["humanBones"]}
        self.rest = self.offset.copy()
        for level in self.levels[1:]:
            self.rest[level] = self.rest[self.parent[level]] + self.offset[level]

    def _depth_of(self, i: int) -> int:
        deep = 0
        while self.parent[i] >= 0:
            i, deep = int(self.parent[i]), deep + 1
        return deep

    def array(self, index: int) -> Any:
        acc = self.doc["accessors"][index]
        view = self.doc["bufferViews"][acc["bufferView"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        width = _WIDTH[acc["type"]]
        data = np.frombuffer(self._bin, _TYPES[acc["componentType"]], acc["count"] * width, start)
        return data.reshape(-1, width) if width > 1 else data

    def image(self, texture: int) -> bytes:
        image = self.doc["images"][self.doc["textures"][texture]["source"]]
        view = self.doc["bufferViews"][image["bufferView"]]
        start = view.get("byteOffset", 0)
        return bytes(self._bin[start : start + view["byteLength"]])

    def morph_names(self) -> dict[str, int]:
        """Tên ngắn (`MTH_A`, `EYE_Close`...) -> chỉ số biến hình của mặt."""
        part = self.doc["meshes"][0]["primitives"][0]
        names = (part.get("extras") or {}).get("targetNames") or [
            t["extra"]["name"] for t in part["targets"]
        ]
        return {n.rpartition("Fcl_")[2]: i for i, n in enumerate(names) if "Fcl_" in n}


class Springs:
    """Tóc, váy, dây: mỗi khúc là một con lắc có lò xo kéo về dáng gốc (thuật toán VRM)."""

    def __init__(self, model: Model) -> None:
        info = model.vrm.get("secondaryAnimation") or {}
        groups = info.get("colliderGroups") or []
        balls = [(g["node"], c, i) for i, g in enumerate(groups) for c in g["colliders"]]
        self.ball_node = np.array([b[0] for b in balls], int)
        self.ball_at = np.array(
            [[b[1]["offset"]["x"], b[1]["offset"]["y"], -b[1]["offset"]["z"]] for b in balls], float
        ).reshape(-1, 3)
        self.ball_r = np.array([b[1]["radius"] for b in balls], float)
        rows: dict[int, tuple[float, ...]] = {}
        hits: dict[int, Any] = {}
        for group in info.get("boneGroups") or []:
            allowed = set(group.get("colliderGroups") or [])
            mask = np.array([b[2] in allowed for b in balls], bool)
            todo = list(group["bones"])
            while todo:
                n = todo.pop()
                rows[n] = (
                    group["stiffiness"], group["dragForce"], group["gravityPower"],
                    group["hitRadius"],
                )  # fmt: skip
                hits[n] = mask
                todo += model.children[n]
        self.level = [np.array([n for n in lv if n in rows], int) for lv in model.levels]
        count = len(model.parent)
        self.stiff, self.drag, self.pull, self.radius = (np.zeros(count) for _ in range(4))
        self.hit = np.zeros((count, len(balls)), bool)
        self.axis = np.zeros((count, 3))
        self.length = np.ones(count)
        for n, (stiff, drag, pull, radius) in rows.items():
            self.stiff[n], self.drag[n], self.pull[n], self.radius[n] = stiff, drag, pull, radius
            self.hit[n] = hits[n]
            kids = model.children[n]
            way = model.offset[kids[0]] if kids else _unit(model.offset[n]) * 0.07
            self.length[n] = max(1e-4, float(np.linalg.norm(way)))
            self.axis[n] = way / self.length[n]
        self.now: Any = None
        self.before: Any = None

    def step(self, ids: Any, at: Any, base: Any, world: Any, dt: float) -> Any:
        """Phép quay thế giới mới của các khúc `ids` (gốc ở `at`, dáng gốc `base`)."""
        rest_way = np.einsum("nij,nj->ni", base, self.axis[ids])
        reach = self.length[ids][:, None]
        now, before = self.now[ids], self.before[ids]
        tip = now + (now - before) * (1 - self.drag[ids])[:, None]
        tip += rest_way * (self.stiff[ids] * dt)[:, None]
        tip[:, 1] -= self.pull[ids] * dt
        tip = at + _rows(tip - at) * reach
        if len(self.ball_node):
            spots = world[self.ball_node]
            centre = spots[:, :3, 3] + np.einsum("nij,nj->ni", spots[:, :3, :3], self.ball_at)
            # xét mọi khối cùng lúc; phần lớn khung hình không lọn nào chạm vào đâu
            apart = tip[:, None] - centre[None]
            limit = self.radius[ids][:, None] + self.ball_r[None]
            touch = self.hit[ids] & (np.einsum("nmk,nmk->nm", apart, apart) < limit * limit)
            for j in np.flatnonzero(touch.any(0)):
                gap = tip - centre[j]
                far = np.linalg.norm(gap, axis=1)
                need = self.radius[ids] + self.ball_r[j]
                bad = self.hit[ids, j] & (far < need)
                if bad.any():
                    out = centre[j] + gap[bad] / np.maximum(far[bad], 1e-6)[:, None]
                    out = centre[j] + (out - centre[j]) * need[bad][:, None]
                    tip[bad] = at[bad] + _rows(out - at[bad]) * reach[bad]
        self.before[ids], self.now[ids] = now, tip
        return _swing(rest_way, _rows(tip - at)) @ base


def _rows(v: Any) -> Any:
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def _swing(a: Any, b: Any) -> Any:
    """Phép quay ngắn nhất đưa từng hướng a về b."""
    v = np.cross(a, b)
    c = np.einsum("ni,ni->n", a, b)
    k = 1 / np.maximum(1 + c, 1e-6)
    out = np.empty((len(a), 3, 3))
    x, y, z = v.T
    out[:, 0] = np.stack([c + k * x * x, k * x * y - z, k * x * z + y], 1)
    out[:, 1] = np.stack([k * x * y + z, c + k * y * y, k * y * z - x], 1)
    out[:, 2] = np.stack([k * x * z - y, k * y * z + x, c + k * z * z], 1)
    return out


class Avatar:
    """Một nhân vật trên sân khấu: nhận `Pose`, cho ra ma trận xương và độ biến hình mặt."""

    def __init__(self, model: Model, x: float = 0.0, size: float = 1.0) -> None:
        self.model, self.x, self.size = model, x, size
        self.springs = Springs(model)
        self.morphs = model.morph_names()
        self.weights = np.zeros(len(self.morphs) + 8)
        self.local = model.turn.copy()
        self.world = np.tile(np.eye(4), (len(model.parent), 1, 1))
        self._soft: dict[str, float] = {}
        rest = model.rest
        self.shoulder_y = float(rest[model.bone["leftUpperArm"], 1])
        self.head_y = float(rest[model.bone["head"], 1])
        self.upper = float(
            np.linalg.norm(rest[model.bone["leftLowerArm"]] - rest[model.bone["leftUpperArm"]])
        )
        self.fore = float(
            np.linalg.norm(rest[model.bone["leftHand"]] - rest[model.bone["leftLowerArm"]])
        )
        self.face_y = self.head_y + 0.075
        hip, knee, ankle = (
            rest[model.bone["left" + x]] for x in ("UpperLeg", "LowerLeg", "Foot")
        ) if "leftFoot" in model.bone else (np.zeros(3),) * 3  # fmt: skip
        self.thigh, self.shin = (
            float(np.linalg.norm(knee - hip)),
            float(np.linalg.norm(ankle - knee)),
        )
        self.hip_y, self.ankle_y = float(hip[1]), float(ankle[1])
        self.droop = 0.0  # mí mắt sụp
        self.hair_only = False  # tóc ghép: chỉ cần thân trên và đầu để tóc đung đưa
        self.fit: Any = None
        self.stoop = 0.0  # lưng còng của người lớn tuổi
        self.state = State(x=x)
        self.reach: dict[str, tuple[Any, float]] = {}  # tay -> (điểm trong thế giới, mức)
        self.tall = self.head_y * size  # cao tới cổ sau khi thu nhỏ, để đặt khung hình

    def reset(self) -> None:
        self._soft.clear()
        self.springs.now = None

    def _ease(self, key: str, goal: float, dt: float, tau: float) -> float:
        """Bám đích mượt: đổi người đối diện hay đổi nét mặt không bao giờ giật."""
        old = self._soft.get(key, goal)
        new = old + (goal - old) * (1 - math.exp(-dt / tau))
        self._soft[key] = new
        return new

    # --- dáng -------------------------------------------------------------------------------
    def _set(self, name: str, turn: Any) -> None:
        node = self.model.bone.get(name)
        if node is not None:
            self.local[node] = _FLIP @ turn @ _FLIP

    def _chain(self, name: str) -> tuple[Any, Any]:
        """(phép quay, vị trí) của một xương thân trên, tính riêng để đặt tay."""
        node = self.model.bone[name]
        path = []
        while node >= 0:
            path.append(node)
            node = int(self.model.parent[node])
        turn, at = self._root_turn @ _FLIP, self._root_at.copy()
        for n in reversed(path):
            at = at + turn @ self.model.offset[n]
            turn = turn @ self.local[n]
        return turn, at

    def pose(  # noqa: PLR0915 — đặt từng khúc xương từ gốc ra ngọn
        self, pose: Pose, dt: float, yaw: float, state: State | None = None
    ) -> None:
        """`yaw`: thân quay bao nhiêu về phía người đối diện (radian, theo hướng pose.turn).
        `state`: đang đứng đâu, đi, ngồi, cầm gì."""
        now = state or State(x=self.x)
        self.state = now
        side = self._ease("turn", pose.turn / 0.75, dt, 0.16)
        look = self._ease("gaze", pose.gaze, dt, 0.05) * 1.4
        side *= 1 - now.turning
        facing = yaw * side + math.radians(78) * now.heading * now.turning
        self._root_turn = rot("y", facing)
        stand = 1 - max(now.sit, now.lie)
        bob = 0.022 * now.gait * abs(math.sin(now.phase)) * (1.6 if now.run else 1.0)
        sink = now.sit * max(0.0, self.hip_y - 0.5) + now.crouch * 0.34 - bob
        x = now.x + pose.sway * 0.0011 * (0.3 + 0.7 * stand)
        self._root_at = np.array([x, pose.hop * 0.0011 * stand + now.hop - sink, 0.0])
        if now.sit > 0:  # lùi vào ghế
            self._root_at -= self._root_turn @ np.array([0.0, 0.0, 0.3 * now.sit])
        if now.lie > 0:  # nằm ngửa trên giường, đầu về phía sau hướng nhìn
            along = 1.0 if pose.facing > 0 else -1.0
            flat = rot("y", along * math.pi / 2) @ rot("x", -math.pi / 2 * now.lie)
            k = smooth(now.lie)
            self._root_turn = flat if k > 0.02 else self._root_turn
            self._root_at = np.array([x + along * 0.8 * k, 0.56 * k, 0.0])
        drop = self._ease("drop", pose.nod, dt, 0.05)
        lean = pose.lean * 1.6 + 0.05 * drop + self.stoop
        lean += now.crouch * 0.4 + now.gait * (0.2 if now.run else 0.05) * (-1 if now.back else 1)
        sway = pose.sway * 0.0028
        self._set("hips", rot("z", sway) @ rot("x", 0.4 * now.crouch))
        self._set("spine", rot("x", lean * 0.6) @ rot("z", -sway * 1.6))
        self._set("chest", rot("x", lean * 0.4 - 0.012 * pose.breath))
        self._set("upperChest", rot("x", -0.01 * pose.breath) @ rot("y", 0.10 * side))
        drop -= (self.stoop + 0.45 * now.crouch) * 3.2  # lưng cúi mà mắt vẫn nhìn thẳng
        head = rot("y", 0.07 * side) @ rot("x", 0.13 * drop) @ rot("z", -0.55 * pose.roll)
        self._set("neck", head)
        self._set("head", head)
        eyes = rot("y", 0.10 * look) @ rot("x", 0.05 * max(0.0, drop))
        self._set("leftEye", eyes)
        self._set("rightEye", eyes)
        if self.hair_only:
            self._solve(dt)
            return
        self._legs(now)
        near = "left" if pose.facing > 0 else "right"
        self.near = near
        for hand in ("left", "right"):
            mine = hand == near
            goal = pose.near if mine else pose.far
            raised = pose.hand == "open" and goal[1] > 500
            kind = pose.hand if mine or raised else "rest"
            if now.prop:  # tay gần cầm đồ, cử chỉ nhường cho tay kia
                goal = _mix2(REST, _HOLD, now.lift) if mine else pose.near
                kind = "grip" if mine else pose.hand
            if self.stoop and not mine and goal == REST and stand > 0.5:  # tay chống gậy
                goal, kind = (150.0, 560.0), "grip"
            if now.lie > 0.5 or (now.sit > 0.5 and goal == REST):
                goal, kind = ((96.0, 540.0), "rest") if now.sit > 0.5 else (REST, "rest")
            self._shrug(hand, goal)
            self._arm(hand, goal, kind, pose)
            busy = hand in self.reach and self.reach[hand][1] > 0.4
            self._hand(
                hand, "open" if busy and not now.prop else kind if goal[1] > 500 else "rest", dt
            )
        self._face(pose, dt)
        self._solve(dt)

    def _shrug(self, hand: str, goal: tuple[float, float]) -> None:
        lift = min(1.0, max(0.0, (goal[1] - 700) / 300))
        self._set(f"{hand}Shoulder", rot("z", (0.22 if hand == "left" else -0.22) * lift))

    def _target(self, hand: str, goal: tuple[float, float]) -> Any:
        """Đích cổ tay trong hệ thân người, đổi từ đơn vị sân khấu 2D."""
        sign = 1.0 if hand == "left" else -1.0
        across, up = goal
        if up > 900:  # giơ tay ngang tầm đầu, khuỷu còn gập: duỗi thẳng lên trời trông cứng
            up = 900 + (up - 900) * 0.25
            across *= 1.25
        scale = (self.upper + self.fore) / 294.0
        lift = min(1.0, max(0.0, (up - REST[1]) / 170))
        if up > 780 and across < 60:  # chạm mặt: cổ tay thấp hơn và ở trước mặt
            face = self.head_y + (up - 884) * scale * 0.75
            return np.array([sign * (across * scale + 0.045), face - 0.055, 0.15])
        y = self.shoulder_y + (up - 762) * scale
        if across < 60 and lift >= 1:  # áp lên ngực
            return np.array([sign * 0.085, y - 0.01, 0.135])
        out = 0.05 + 0.21 * lift * (1.0 if across < 170 else 0.7)
        if abs(up - 566) < 30 and across < 112:  # chống hông
            return np.array([sign * 0.165, y - 0.02, 0.03])
        width = across * scale * (1.12 - 0.12 * lift) + 0.02
        return np.array([sign * width, y, out])

    def _arm(  # noqa: PLR0915 — giải khuỷu tay rồi xoay từng khúc
        self, hand: str, goal: tuple[float, float], kind: str, pose: Pose
    ) -> None:
        sign = 1.0 if hand == "left" else -1.0
        parent, _ = self._chain(f"{hand}Shoulder")
        _, start = self._chain(f"{hand}UpperArm")
        body, _ = self._chain("chest")
        frame = body @ _FLIP  # hệ thân: +Z trước mặt, +X tay trái
        aim = self._target(hand, goal)
        if goal == REST and self.state.gait > 0:  # tay đánh ngược nhịp chân
            beat = math.sin(self.state.phase + (0 if hand == "left" else math.pi) + math.pi / 2)
            swing = (0.26 if self.state.run else 0.15) * self.state.gait
            aim = aim + np.array([0.0, 0.16 * self.state.gait * self.state.run, -swing * beat])
        spine = self._root_at + self._root_turn @ np.array([0.0, 0.0, 0.0])
        wrist = spine + self._root_turn @ np.array([0.0, aim[1], 0.0])
        wrist = wrist + frame @ np.array([aim[0], 0.0, aim[2]])
        point, k = self.reach.get(hand, (wrist, 0.0))
        if k > 0:  # với tới một điểm thật: tay bạn diễn, tay nắm cửa, đồ dưới đất
            wrist = wrist * (1 - k) + self._unscaled(point) * k
        way = wrist - start
        far = min(float(np.linalg.norm(way)), (self.upper + self.fore) * 0.985)
        far = max(far, abs(self.upper - self.fore) + 0.06)
        way = _unit(way)
        hips = abs(goal[1] - 566) < 30 and goal[0] < 112
        chest = goal[0] < 60 and 640 < goal[1] < 780
        hint = np.array([sign * 0.35, -0.75, -0.55])
        if hips or chest:  # khuỷu chìa sang bên
            hint = np.array([sign, -0.55 if chest else -0.75, -0.2])
        pole = frame @ hint
        pole = _unit(pole - way * float(pole @ way))
        cos = (self.upper**2 + far**2 - self.fore**2) / (2 * self.upper * far)
        bend = math.acos(max(-1.0, min(1.0, cos)))
        first = math.cos(bend) * way + math.sin(bend) * pole
        elbow = start + first * self.upper
        second = _unit(start + way * far - elbow)
        upper = self._frame(first, pole, sign)
        lower = self._frame(second, pole, sign)
        twist = {"open": 1.0, "point": 0.3, "fist": 0.4}.get(kind, 0.1)
        if goal[1] > 940:  # giơ cao: lòng bàn tay hướng ra trước
            twist = -0.35
        elif goal[1] > 780:
            twist = 0.2
        elif goal[0] < 60:  # đặt lên ngực
            twist = 0.0
        lower = lower @ rot("x", twist * 1.1)
        node_u, node_l = self.model.bone[f"{hand}UpperArm"], self.model.bone[f"{hand}LowerArm"]
        self.local[node_u] = parent.T @ (upper @ _FLIP)
        self.local[node_l] = (upper @ _FLIP).T @ (lower @ _FLIP)
        droop = 0.12 if goal[1] > 560 and kind != "point" else 0.0
        self._set(f"{hand}Hand", rot("z", -sign * droop + 0.05 * math.sin(pose.t * 3.1)))

    @staticmethod
    def _frame(way: Any, pole: Any, sign: float) -> Any:
        """Phép quay đưa cánh tay dang ngang (khuỷu hướng ra sau) về hướng `way`, khuỷu `pole`."""
        pole = _unit(pole - way * float(pole @ way))
        rest = np.array([[sign, 0, 0], [0, 0, -1.0], [0, sign, 0]]).T
        return np.stack([way, pole, np.cross(way, pole)], 1) @ rest.T

    def _unscaled(self, point: Any) -> Any:
        """Điểm trong sân khấu -> hệ chưa thu nhỏ theo tuổi."""
        origin = np.array([self.state.x, 0.0, 0.0])
        return (np.asarray(point, float) - origin) / self.size + origin

    def _legs(self, now: State) -> None:
        """Hai chân tới đúng chỗ đặt bàn chân: đứng yên, bước, chạy, ngồi, khuỵu gối."""
        if "leftFoot" not in self.model.bone or now.lie > 0.5:
            for side in ("left", "right"):
                for part in ("UpperLeg", "LowerLeg", "Foot"):
                    self._set(side + part, np.eye(3))
            return
        ground = np.array([self._root_at[0], now.hop, 0.0])
        frame = self._root_turn
        parent, _ = self._chain("hips")
        reach, high = (0.36, 0.17) if now.run else (0.2, 0.085)
        for side, start in (("left", 0.0), ("right", math.pi)):
            sign = 1.0 if side == "left" else -1.0
            beat = now.phase + start
            step = reach * math.cos(beat) * now.gait * (-1 if now.back else 1)
            lift = max(0.0, -math.sin(beat)) * now.gait
            ankle = self.ankle_y + high * lift + 0.05 * now.crouch
            ahead = step + 0.4 * now.sit + 0.05 * now.crouch * sign
            wide = 0.05 + 0.03 * now.sit + 0.03 * now.crouch
            foot = ground + frame @ np.array([sign * wide, 0.0, ahead]) + np.array([0, ankle, 0])
            _, hip = self._chain(side + "UpperLeg")
            knee = frame @ np.array([sign * 0.12, 0.1, 1.0])
            self._leg(side, parent, hip, foot, knee)
            tip = 0.75 * lift * (1 if now.run else 0.6) + 0.25 * now.crouch
            lower, _ = self._chain(side + "LowerLeg")
            node = self.model.bone[side + "Foot"]
            self.local[node] = lower.T @ (frame @ rot("x", tip) @ _FLIP)

    def _leg(self, side: str, parent: Any, hip: Any, foot: Any, knee: Any) -> None:
        way = foot - hip
        far = min(float(np.linalg.norm(way)), (self.thigh + self.shin) * 0.998)
        way = _unit(way)
        pole = _unit(knee - way * float(knee @ way))
        cos = (self.thigh**2 + far**2 - self.shin**2) / (2 * self.thigh * max(far, 0.05))
        bend = math.acos(max(-1.0, min(1.0, cos)))
        first = math.cos(bend) * way + math.sin(bend) * pole
        second = _unit(hip + way * far - (hip + first * self.thigh))
        names = [self.model.bone[side + x] for x in ("UpperLeg", "LowerLeg", "Foot")]
        rest = self.model.rest
        upper = _aim(_FLIP @ (rest[names[1]] - rest[names[0]]), first, pole)
        lower = _aim(_FLIP @ (rest[names[2]] - rest[names[1]]), second, pole)
        self.local[names[0]] = parent.T @ (upper @ _FLIP)
        self.local[names[1]] = (upper @ _FLIP).T @ (lower @ _FLIP)

    def face_anchor(self) -> Any:
        """Chỗ gắn kính: ngay trước hai mắt, quay theo đầu."""
        head = self.model.bone["head"]
        flip = np.eye(4)
        flip[:3, :3] = _FLIP
        eye = _FLIP @ (self.model.rest[self.model.bone["leftEye"]] - self.model.rest[head])
        flip2 = np.eye(4)
        flip2[:3, 3] = [0.0, eye[1] - 0.004, eye[2] + 0.088]
        return self.placed(np.array([head]))[0] @ flip @ flip2

    def grip(self, side: str) -> Any:
        """Chỗ nắm đồ trong lòng bàn tay, theo sân khấu (đã thu nhỏ theo tuổi)."""
        wrist = self.placed(np.array([self.model.bone[f"{side}Hand"]]))[0]
        palm = np.array([-0.075 if side == "left" else 0.075, -0.03, 0.0, 1.0])
        return (wrist @ palm)[:3]

    def _hand(self, hand: str, kind: str, dt: float) -> None:
        index, others, thumb = _CURL.get(kind, _CURL["rest"])
        sign = -1.0 if hand == "left" else 1.0
        for finger in _FINGERS:
            goal = index if finger == "Index" else others
            angle = math.radians(self._ease(hand + finger, goal, dt, 0.07))
            for joint in _JOINTS:
                self._set(f"{hand}{finger}{joint}", rot("z", sign * angle))
        angle = math.radians(self._ease(hand + "Thumb", thumb, dt, 0.07))
        for joint in _JOINTS:
            self._set(f"{hand}Thumb{joint}", rot("y", -sign * angle))

    # --- mặt --------------------------------------------------------------------------------
    def _face(self, pose: Pose, dt: float) -> None:
        eye, brow, mouth, power = _MOOD.get(pose.emotion, _MOOD["neutral"])
        want: dict[str, float] = {}
        talk = min(0.85, pose.mouth)
        if eye:
            want[f"EYE_{eye}"] = power
        want[f"BRW_{brow}"] = min(1.0, power * 1.15)
        # khi nói thì nét miệng cảm xúc nhường chỗ cho khẩu hình
        want[f"MTH_{mouth}"] = power * (1 - 0.75 * talk)
        for name in self.morphs:
            if name.startswith(("EYE_", "BRW_", "MTH_")):
                self.weights[self.morphs[name]] = self._ease(name, want.get(name, 0.0), dt, 0.09)
        wide = pose.wide
        shapes = {
            "MTH_A": 1 - abs(wide), "MTH_I": max(0.0, wide - 0.35) * 0.9,
            "MTH_E": max(0.0, min(wide, 0.7)) * 0.7, "MTH_U": max(0.0, -wide - 0.45) * 1.3,
            "MTH_O": max(0.0, min(-wide, 0.75)) * 0.95,
        }  # fmt: skip
        for name, share in shapes.items():
            if name in self.morphs:
                self.weights[self.morphs[name]] = talk * min(1.0, share)
        shut = max(1 - pose.lids, self.droop)
        closed = self._soft.get("EYE_Joy", 0.0)
        if "EYE_Close" in self.morphs:
            self.weights[self.morphs["EYE_Close"]] += shut * (1 - closed)

    # --- xương ------------------------------------------------------------------------------
    def _solve(self, dt: float) -> None:
        model, springs = self.model, self.springs
        fresh = springs.now is None
        world = self.world
        root = np.eye(4)
        root[:3, :3], root[:3, 3] = self._root_turn @ _FLIP, self._root_at
        if fresh:
            springs.now = np.zeros((len(model.parent), 3))
            springs.before = springs.now
        for depth, level in enumerate(model.levels):
            up = np.broadcast_to(root, (len(level), 4, 4)) if depth == 0 else world[
                model.parent[level]
            ]  # fmt: skip
            turn = up[:, :3, :3] @ self.local[level]
            at = up[:, :3, 3] + np.einsum("nij,nj->ni", up[:, :3, :3], model.offset[level])
            world[level, :3, :3], world[level, :3, 3] = turn, at
            swing = springs.level[depth]
            if len(swing):
                spot, base = world[swing, :3, 3], world[swing, :3, :3].copy()
                if fresh:
                    tips = (
                        spot
                        + np.einsum("nij,nj->ni", base, springs.axis[swing])
                        * (springs.length[swing][:, None])
                    )
                    springs.now[swing] = tips
                else:
                    world[swing, :3, :3] = springs.step(swing, spot, base, world, dt)
        if fresh:
            springs.before = springs.now.copy()

    def wear_on(self, other: Avatar) -> None:
        """Đặt cả bộ xương này sao cho đầu trùng đầu của `other` (tóc giả)."""
        mine, theirs = self.model.bone["head"], other.model.bone["head"]
        self.fit = other.world[theirs] @ np.linalg.inv(self.world[mine])
        self.state = other.state

    def placed(self, joints: Any) -> Any:
        """Ma trận xương để vẽ, đã thu nhỏ theo tuổi quanh chỗ đứng."""
        world = self.world[joints] if self.fit is None else self.fit @ self.world[joints]
        if self.size == 1.0:
            return world
        shrink = np.diag([self.size, self.size, self.size, 1.0])
        shrink[0, 3] = self.state.x * (1 - self.size)
        return shrink @ world

    def at(self, bone: str) -> Any:
        return self.world[self.model.bone[bone], :3, 3]
