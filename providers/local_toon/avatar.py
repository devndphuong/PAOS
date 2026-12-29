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

from providers.local_toon.acting import REST, Pose

_TYPES = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
_FLIP = np.diag([-1.0, 1.0, -1.0])
_FINGERS = ("Index", "Middle", "Ring", "Little")
_JOINTS = ("Proximal", "Intermediate", "Distal")
# độ gập ngón (độ) theo kiểu bàn tay: ngón trỏ, các ngón còn lại, ngón cái
_CURL = {"rest": (22, 30, 26), "open": (4, 9, 2), "fist": (72, 78, 38), "point": (2, 78, 38)}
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
            for j in range(len(centre)):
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

    def pose(self, pose: Pose, dt: float, yaw: float) -> None:
        """`yaw`: thân quay bao nhiêu về phía người đối diện (radian, theo hướng pose.turn)."""
        side = self._ease("turn", pose.turn / 0.75, dt, 0.16)
        look = self._ease("gaze", pose.gaze, dt, 0.05) * 1.4
        self._root_turn = rot("y", yaw * side)
        self._root_at = np.array([self.x + pose.sway * 0.0011, pose.hop * 0.0011, 0.0])
        drop = self._ease("drop", pose.nod, dt, 0.05)
        lean = pose.lean * 1.6 + 0.05 * drop
        sway = pose.sway * 0.0028
        self._set("hips", rot("z", sway))
        self._set("spine", rot("x", lean * 0.6) @ rot("z", -sway * 1.6))
        self._set("chest", rot("x", lean * 0.4 - 0.012 * pose.breath))
        self._set("upperChest", rot("x", -0.01 * pose.breath) @ rot("y", 0.10 * side))
        head = rot("y", 0.07 * side) @ rot("x", 0.13 * drop) @ rot("z", -0.55 * pose.roll)
        self._set("neck", head)
        self._set("head", head)
        eyes = rot("y", 0.10 * look) @ rot("x", 0.05 * max(0.0, drop))
        self._set("leftEye", eyes)
        self._set("rightEye", eyes)
        near = "left" if pose.facing > 0 else "right"
        for hand in ("left", "right"):
            mine = hand == near
            goal = pose.near if mine else pose.far
            raised = pose.hand == "open" and goal[1] > 500
            kind = pose.hand if mine or raised else "rest"
            self._shrug(hand, goal)
            self._arm(hand, goal, kind, pose)
            self._hand(hand, kind if goal[1] > 500 else "rest", dt)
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

    def _arm(self, hand: str, goal: tuple[float, float], kind: str, pose: Pose) -> None:
        sign = 1.0 if hand == "left" else -1.0
        parent, _ = self._chain(f"{hand}Shoulder")
        _, start = self._chain(f"{hand}UpperArm")
        body, _ = self._chain("chest")
        frame = body @ _FLIP  # hệ thân: +Z trước mặt, +X tay trái
        aim = self._target(hand, goal)
        spine = self._root_at + self._root_turn @ np.array([0.0, 0.0, 0.0])
        wrist = spine + self._root_turn @ np.array([0.0, aim[1], 0.0])
        wrist = wrist + frame @ np.array([aim[0], 0.0, aim[2]])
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
        shut = 1 - pose.lids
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

    def placed(self, joints: Any) -> Any:
        """Ma trận xương để vẽ, đã thu nhỏ theo tuổi quanh chỗ đứng."""
        if self.size == 1.0:
            return self.world[joints]
        shrink = np.diag([self.size, self.size, self.size, 1.0])
        shrink[0, 3] = self.x * (1 - self.size)
        return shrink @ self.world[joints]

    def at(self, bone: str) -> Any:
        return self.world[self.model.bone[bone], :3, 3]
