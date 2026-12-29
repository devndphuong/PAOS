# ruff: noqa: PLR2004
"""Vị trí và việc làm của từng người theo thời gian: đi, chạy, ngồi, cầm, đưa, ôm (ADR-0054).

Hàm thuần theo thời gian như `acting`: các cảnh quay dựng song song vẫn khớp nhau. Đơn vị mét, sân
khấu trải theo trục x, khán giả ở phía +z."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from providers.local_toon.acting import smooth

_OFF = 1.1  # đi ra tới đâu thì khuất hẳn khung hình, tính từ mép người ngoài cùng
_MOVES = {"walk_in", "walk_to", "walk_away", "run_in", "run_to", "run_away", "step_back"}
_NEAR = {"shake_hands": 0.66, "hug": 0.3, "pat": 0.55, "give": 0.72}
STRIDE = {False: 0.86, True: 1.75}  # quãng đường một chu kỳ hai bước: đi, chạy


@dataclass
class State:
    """Một người tại một thời điểm."""

    x: float = 0.0
    present: bool = True
    heading: float = 0.0  # -1 nhìn trái .. 1 nhìn phải khi đang di chuyển
    turning: float = 0.0  # mức quay theo hướng đi thay vì quay về bạn diễn
    gait: float = 0.0
    phase: float = 0.0
    run: bool = False
    back: bool = False
    sit: float = 0.0
    lie: float = 0.0
    crouch: float = 0.0
    hop: float = 0.0
    prop: str = ""
    lift: float = 1.0  # đồ vật đã ở trong tay tới đâu
    reach: dict[str, Any] = field(default_factory=dict)  # việc tay đang làm: loại, bạn diễn, k


@dataclass
class _Move:
    at: float
    until: float
    a: float
    b: float
    kind: str


def _ramp(t: float, start: float, length: float) -> float:
    return smooth((t - start) / max(0.05, length))


class Blocking:
    def __init__(
        self, home: dict[str, float], lines: list[dict[str, Any]], size: float, wide: float = 1.0
    ) -> None:
        """`home`: chỗ đứng ban đầu; `size`: khoảng cách chuẩn giữa hai người (mét); `wide`: người
        2D đầu to nên phải đứng cách nhau xa hơn."""
        self.home, self.gap, self.wide = home, size, wide
        self.acts = sorted(
            (x["act"] for x in lines if x.get("act") and x["act"]["character"] in home),
            key=lambda a: a["start"],
        )
        self.moves: dict[str, list[_Move]] = {n: [] for n in home}
        self.away: set[str] = set()
        # ai đã nói hay làm gì trong cảnh rồi thì đang có mặt, không thể "đi vào" lần nữa
        self.since: dict[str, float] = {}
        for line in lines:
            act = line.get("act") or {}
            doings = [
                (line.get("speaker"), line.get("start")),
                (act.get("character"), act.get("start")),
            ]
            for name, at in doings:
                if name in home and at is not None:
                    self.since[name] = min(self.since.get(name, at), at)
        self.sets: list[dict[str, Any]] = []  # ghế, giường, cửa đứng sẵn trong cảnh
        spots = dict(home)
        edge = max((abs(x) for x in home.values()), default=0.0)
        for act in self.acts:
            self._plan(act, spots, edge)

    def _plan(self, act: dict[str, Any], spots: dict[str, float], edge: float) -> None:
        who, kind = act["character"], act["action"]
        here, end = spots[who], act["start"] + act["duration"]
        side = 1.0 if self.home[who] > 0 or (self.home[who] == 0 and here > 0) else -1.0
        out = side * (edge + _OFF + self.gap)
        goal = here
        if kind in ("walk_in", "run_in"):
            fresh = who in self.away or self.since.get(who, 0.0) >= act["start"] - 0.01
            here, goal = (out if fresh else here), self.home[who]
        elif kind in ("walk_away", "run_away"):
            goal = out
            self.away.add(who)
        elif kind == "step_back":
            goal = here + side * 0.35
        elif act.get("target") in spots:
            other = spots[act["target"]]
            space = _NEAR.get(kind, 0.6) * self.wide
            way = 1.0 if here >= other else -1.0
            goal = other + way * space if abs(here - other) > space else here
        if abs(goal - here) > 0.02:
            stop = end if kind in _MOVES else act["start"] + 0.35 * act["duration"]
            self.moves[who].append(_Move(act["start"], stop, here, goal, kind))
            spots[who] = goal
            if kind == "hug":  # ôm xong thì buông ra, không đứng dính nhau nói chuyện
                away = goal + (1.0 if goal >= spots[act["target"]] else -1.0) * 0.42
                self.moves[who].append(_Move(end - 0.1, end + 0.7, goal, away, "step_back"))
                spots[who] = away
        if kind in ("sit", "lie"):
            thing = "chair" if kind == "sit" else "bed"
            self.sets.append({"kind": thing, "x": spots[who], "side": side, "who": who})
        if kind in ("open_door", "close_door"):
            self.sets.append(
                {"kind": "door", "x": spots[who] + side * 0.62, "side": side, "act": act}
            )

    # --- trạng thái -------------------------------------------------------------------------
    def state(self, name: str, t: float) -> State:
        out = State(x=self.home[name])
        self._place(name, t, out)
        for act in self.acts:
            if act["start"] > t:
                break
            if act["character"] == name:
                self._own(act, t, out)
            elif act.get("target") == name:
                self._partner(act, t, out)
        return out

    def _place(self, name: str, t: float, out: State) -> None:
        moves = self.moves[name]
        if moves and moves[0].kind in ("walk_in", "run_in") and abs(moves[0].a) > abs(out.x) + 1:
            out.x, out.present = moves[0].a, False
        gone = 0.0
        for move in moves:
            if t < move.at:
                break
            out.present = True
            u = min(1.0, (t - move.at) / max(0.1, move.until - move.at))
            # vào bước và dừng bước mềm, đoạn giữa đều
            done = smooth(u) * 0.35 + u * 0.65
            out.x = move.a + (move.b - move.a) * done
            gone += abs(out.x - move.a)
            if u >= 1.0 and move.kind in ("walk_away", "run_away"):
                out.present = False
            if u < 1.0:
                out.run = move.kind.startswith("run")
                out.back = move.kind == "step_back"
                out.gait = _ramp(t, move.at, 0.18) * (1 - _ramp(t, move.until - 0.22, 0.22))
                out.heading = math.copysign(1.0, move.b - move.a) * (-1 if out.back else 1)
                turn = _ramp(t, move.at - 0.05, 0.25) * (1 - _ramp(t, move.until - 0.1, 0.3))
                out.turning = turn
            else:
                out.turning = 0.0
                out.gait = 0.0
        out.phase = math.tau * gone / STRIDE[out.run]

    def _own(  # noqa: PLR0912 — mỗi hành động trong thư viện một nhánh
        self, act: dict[str, Any], t: float, out: State
    ) -> None:
        kind, start, length = act["action"], act["start"], act["duration"]
        k = _ramp(t, start, length * 0.8)
        u = (t - start) / length
        busy = smooth(u / 0.35) * (1 - smooth((u - 0.7) / 0.3))
        if kind == "sit":
            out.sit = k
        elif kind == "lie":
            out.lie = k
        elif kind == "stand" or kind in _MOVES:
            out.sit *= 1 - k
            out.lie *= 1 - k
        elif kind == "crouch":
            out.crouch = max(out.crouch, busy)
        elif kind == "jump" and u < 1:
            out.crouch = max(out.crouch, 0.35 * math.sin(math.pi * min(1.0, u / 0.3)))
            out.hop = 0.28 * math.sin(math.pi * min(1.0, max(0.0, (u - 0.25) / 0.6)))
        elif kind == "hold":
            out.prop, out.lift = act["prop"], k
        elif kind == "pick_up":
            out.crouch = max(out.crouch, busy)
            if u > 0.5:
                out.prop = act["prop"]
            if u < 1:
                out.reach = {"kind": "floor", "k": busy}
        elif kind == "put_down":
            out.crouch = max(out.crouch, busy)
            if u < 1:
                out.reach = {"kind": "floor", "k": busy}
            if u > 0.55:
                out.prop = ""
        elif kind == "give":
            out.prop = act["prop"] if u < 0.62 else ""
            if u < 1:
                out.reach = {"kind": "give", "with": act["target"], "k": busy}
        elif kind in ("shake_hands", "hug", "pat", "open_door", "close_door") and u < 1:
            begin = 0.35 if kind in ("shake_hands", "hug", "pat") else 0.0
            held = smooth((u - begin) / 0.2) * (1 - smooth((u - 0.85) / 0.15))
            out.reach = {"kind": kind, "with": act.get("target", ""), "k": held}

    def _partner(self, act: dict[str, Any], t: float, out: State) -> None:
        """Người được đưa đồ, bắt tay, ôm cũng phải làm phần của mình."""
        kind = act["action"]
        u = (t - act["start"]) / act["duration"]
        if kind == "give":
            if u >= 0.62:
                out.prop, out.lift = act["prop"], 1.0
            if u < 1:
                k = smooth((u - 0.2) / 0.3) * (1 - smooth((u - 0.75) / 0.25))
                out.reach = {"kind": "take", "with": act["character"], "k": k}
        elif kind in ("shake_hands", "hug") and u < 1:
            held = smooth((u - 0.4) / 0.2) * (1 - smooth((u - 0.85) / 0.15))
            out.reach = {"kind": kind, "with": act["character"], "k": held}

    def door(self, item: dict[str, Any], t: float) -> float:
        """Độ mở của cánh cửa, 0 đóng .. 1 mở."""
        act = item["act"]
        k = _ramp(t, act["start"] + 0.35 * act["duration"], act["duration"] * 0.5)
        return k if act["action"] == "open_door" else 1 - k
