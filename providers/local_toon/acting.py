# ruff: noqa: PLR2004
"""Diễn xuất: tại giây t mỗi nhân vật mang nét mặt, dáng và cử chỉ gì (ADR-0051).

Hàm thuần theo thời gian: các cảnh quay dựng song song vẫn khớp nhau, dựng lại ra y hệt."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from typing import Any

from providers.local_toon import lipsync

# brow: nhướng(+)/hạ(-), tilt: đầu mày trong nhếch lên (buồn +) hay chúi xuống (giận -)
_KEYS = ("brow", "tilt", "eye", "smile", "blush", "tear", "sweat", "anger", "shut", "drop", "zest")
_FACE: dict[str, tuple[float, ...]] = {
    #            brow tilt  eye  smile blush tear sweat anger shut drop zest
    "neutral": (0.0, 0.0, 1.0, 0.25, 0.2, 0, 0, 0, 0, 0.0, 0.5),
    "happy": (0.35, 0.05, 1.0, 1.0, 0.55, 0, 0, 0, 0, -0.1, 1.0),
    "laugh": (0.5, 0.05, 1.0, 1.0, 0.7, 0, 0, 0, 1, -0.3, 1.4),
    "sad": (0.05, 0.8, 0.72, -0.75, 0.1, 0, 0, 0, 0, 0.6, 0.25),
    "cry": (0.1, 1.0, 0.6, -1.0, 0.4, 1, 0, 0, 0, 0.7, 0.6),
    "angry": (-0.6, -1.0, 0.85, -0.8, 0.35, 0, 0, 1, 0, 0.1, 1.2),
    "surprised": (1.0, 0.1, 1.28, 0.0, 0.25, 0, 0, 0, 0, -0.3, 1.2),
    "worried": (0.2, 0.75, 1.0, -0.45, 0.1, 0, 1, 0, 0, 0.25, 0.5),
    "shy": (0.15, 0.45, 0.8, 0.45, 1.0, 0, 0, 0, 0, 0.5, 0.35),
    "thinking": (0.3, -0.15, 0.85, -0.1, 0.15, 0, 0, 0, 0, 0.1, 0.35),
    "loving": (0.25, 0.3, 0.85, 0.85, 1.0, 0, 0, 0, 0, 0.1, 0.6),
    "scared": (0.7, 0.9, 1.25, -0.7, 0.0, 0, 1, 0, 0, 0.0, 1.0),
}
# tay phải (phía người đối diện) và tay trái: (ngang, cao) tính từ giữa thân, chân ở 0
REST = (124.0, 466.0)
_POSES: dict[str, tuple[tuple[float, float], tuple[float, float] | None, str]] = {
    "wave": ((178, 985), None, "open"),
    "point": ((232, 742), None, "point"),
    "shrug": ((196, 700), (196, 700), "open"),
    "hands_hips": ((104, 566), (104, 566), "fist"),
    "think": ((34, 806), (52, 640), "fist"),
    "cover_mouth": ((22, 838), None, "open"),
    "hand_on_chest": ((22, 690), None, "open"),
    "arms_up": ((178, 1060), (178, 1060), "open"),
    "facepalm": ((26, 912), None, "open"),
}


@dataclass
class Pose:
    face: dict[str, float]
    mouth: float = 0.0
    wide: float = 0.0
    lids: float = 1.0
    turn: float = 0.0
    gaze: float = 0.0
    roll: float = 0.0
    nod: float = 0.0
    sway: float = 0.0
    breath: float = 0.0
    hop: float = 0.0
    lean: float = 0.0
    near: tuple[float, float] = REST
    far: tuple[float, float] = REST
    hand: str = "rest"
    emotion: str = "neutral"
    t: float = 0.0
    facing: int = 1


def _noise(seed: str, index: int) -> float:
    digest = hashlib.blake2b(f"{seed}:{index}".encode(), digest_size=4).digest()
    return int.from_bytes(digest, "big") / 0xFFFFFFFF


def smooth(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def spring(x: float) -> float:
    """Tới đích hơi quá đà rồi về: cử chỉ có lực, không trôi đều."""
    x = min(1.0, max(0.0, x)) - 1
    return 1 + 2.2 * x**3 + 1.2 * x**2


@dataclass
class Actor:
    """Một nhân vật và mọi mốc diễn của người đó trong cả video."""

    name: str
    x: float
    facing: int
    manner: str
    energy: float
    others: dict[str, float]  # tên -> vị trí ngang
    beats: list[dict[str, Any]] = field(default_factory=list)  # đổi cảm xúc
    lines: list[dict[str, Any]] = field(default_factory=list)  # lời của chính người này
    heard: list[dict[str, Any]] = field(default_factory=list)  # lời của người khác

    def prepare(self, lines: list[dict[str, Any]]) -> None:
        for line in lines:
            if line["speaker"] == self.name:
                self.lines.append(line)
                self.beats.append({"at": line["start"] - 0.18, "emotion": line["emotion"]})
            elif self.name in (line.get("shows") or []):
                self._mime(line)
            elif line["speaker"] in self.others:
                self.heard.append(line)
                aimed = line.get("to") in ("", self.name)
                # người nghe hiểu ra giữa câu rồi mới phản ứng, không đổi mặt cùng lúc với người nói
                delay = (0.35 + 0.2 * _noise(self.name, line["n"])) * (line["end"] - line["start"])
                feel = line.get("listener") or "neutral"
                if aimed or feel in ("laugh", "surprised"):
                    self.beats.append({"at": line["start"] + delay, "emotion": feel})
        self.beats.sort(key=lambda b: b["at"])

    def _mime(self, line: dict[str, Any]) -> None:
        """Lời kể ngoài hình về nhân vật này: diễn đúng việc được kể, miệng không cử động."""
        mood = line.get("listener") or "neutral"
        self.beats.append({"at": line["start"] + 0.1, "emotion": mood})
        if line["shows"][0] == self.name:
            silent: dict[str, Any] = {"open": [], "wide": [], "stress": [], "emotion": mood}
            self.lines.append({**line, **silent})

    # --- từng phần --------------------------------------------------------------------------
    def _face(self, t: float) -> tuple[dict[str, float], str]:
        now, before, since = "neutral", "neutral", 9.0
        for beat in self.beats:
            if beat["at"] > t:
                break
            before, now, since = now, beat["emotion"], t - beat["at"]
        a, b = _FACE.get(before, _FACE["neutral"]), _FACE.get(now, _FACE["neutral"])
        k = smooth(since / 0.28)
        # sau 2,5 giây nét mặt dịu bớt, không đông cứng ở mức mạnh nhất
        calm = 1.0 - 0.25 * smooth((since - 2.5) / 2.0)
        base = _FACE["neutral"]
        out = {}
        for i, key in enumerate(_KEYS):
            value = a[i] + (b[i] - a[i]) * k
            soft = key in ("brow", "tilt", "smile")
            out[key] = base[i] + (value - base[i]) * calm if soft else value
        return out, now

    def _blink(self, t: float, emotion: str) -> float:
        every = {"surprised": 5.0, "worried": 2.0, "scared": 1.8, "shy": 2.1}.get(emotion, 3.2)
        slot = int(t / every)
        at = (slot + 0.15 + 0.7 * _noise(self.name + "b", slot)) * every
        gap = abs(t - at)
        double = abs(t - at - 0.24) if _noise(self.name + "d", slot) > 0.8 else 9.0
        gap = min(gap, double)
        return smooth(gap / 0.085) if gap < 0.085 else 1.0

    def _look(self, t: float, speaking: dict[str, Any] | None) -> tuple[float, float]:
        """(xoay đầu, liếc mắt): nhìn người đang nói hoặc người mình nói với."""
        target = None
        if speaking is not None:
            target = speaking.get("to")
        else:
            recent = [x for x in self.heard if x["start"] - 0.3 <= t]
            if recent and t < recent[-1]["end"] + 1.2:
                target = recent[-1]["speaker"]
        if not self.others:  # một mình trước máy quay: nói thẳng với người xem
            glance = _noise(self.name + "g", int(t / 2.6)) > 0.8
            turn = 0.16 * self.facing + 0.07 * math.sin(t * 0.6 + self.x)
            return turn, (0.5 if glance else 0.0) * self.facing
        side = float(self.facing)
        if target in self.others:
            side = 1.0 if self.others[target] > self.x else -1.0
        turn = side * 0.75
        slot = int(t / 1.9)
        away = _noise(self.name + "g", slot) > (0.72 if speaking else 0.86)
        gaze = side * (0.15 if away else 0.75)
        return turn + 0.08 * math.sin(t * 0.9 + self.x), gaze

    def _gesture(self, t: float, pose: Pose, speaking: dict[str, Any] | None) -> None:
        line = speaking
        if line is None:  # cử chỉ tan dần sau khi nói xong
            past = [x for x in self.lines if x["end"] <= t]
            line = past[-1] if past and t - past[-1]["end"] < 0.45 else None
        if line is None:
            return
        action = line.get("action") or "talk"
        length = line["end"] - line["start"]
        into = spring((t - line["start"] + 0.05) / 0.32)
        out = 1.0 - smooth((t - line["end"] + 0.1) / 0.45)
        hold = (
            min(length, 0.9 if action == "cover_mouth" else 1.7)  # che lâu thì mất khẩu hình
            if action in ("wave", "arms_up", "cover_mouth", "facepalm")
            else length
        )
        if hold < length:
            out = min(out, 1.0 - smooth((t - line["start"] - hold) / 0.4))
        k = into * out
        if action in _POSES:
            near, far, hand = _POSES[action]
            wiggle = 26 * math.sin(t * 13) if action == "wave" else 4 * math.sin(t * 5)
            pose.near = _mix(REST, (near[0] + wiggle, near[1]), k)
            if far is not None:
                pose.far = _mix(REST, far, k)
            if k > 0.35:
                pose.hand = hand
        elif action not in ("none", "nod", "shake_head", "bow") or length > 2.2:
            pose.near, pose.far, pose.hand = self._talk_hands(t, line, k)
        if action == "nod":
            pose.nod += 0.7 * math.sin(max(0.0, t - line["start"]) * 11) * _fade(t, line, 0.9)
        elif action == "shake_head":
            pose.turn += 0.5 * math.sin((t - line["start"]) * 12) * _fade(t, line, 1.0)
        elif action == "bow":
            pose.lean += 0.32 * math.sin(math.pi * min(1.0, (t - line["start"]) / 1.4)) * into
        elif action == "shrug":
            pose.hop += 12 * k

    def _talk_hands(
        self, t: float, line: dict[str, Any], k: float
    ) -> tuple[tuple[float, float], tuple[float, float], str]:
        """Tay minh họa khi nói: mỗi nhịp một vị trí mới, có lúc nghỉ."""
        beat = 1.05 / max(0.5, self.energy)
        slot = int((t - line["start"]) / beat)
        frac = smooth(((t - line["start"]) / beat - slot) / 0.45)
        key = f"{self.name}h{line['n']}"

        def spot(i: int, tag: str) -> tuple[float, float]:
            if i < 0 or _noise(key + tag, i) < (0.18 if tag == "n" else 0.6):
                return REST
            size = 0.75 + 0.35 * self.energy
            return (
                118 + 78 * _noise(key + tag + "x", i) * size,
                585 + 150 * _noise(key + tag + "y", i) * size,
            )

        near = _mix(spot(slot - 1, "n"), spot(slot, "n"), frac)
        far = _mix(spot(slot - 1, "f"), spot(slot, "f"), frac)
        bob = 7 * math.sin(t * 7.3)
        near, far = _mix(REST, near, k), _mix(REST, far, k)
        return (near[0], near[1] + bob * k), far, "open" if near[1] > 560 else "rest"

    def pose(self, t: float) -> Pose:
        face, emotion = self._face(t)
        speaking = next((x for x in self.lines if x["start"] - 0.1 <= t < x["end"]), None)
        pose = Pose(face=face, t=t, emotion=emotion, facing=self.facing)
        zest = (
            face["zest"]
            * self.energy
            * {"calm": 0.75, "stern": 0.7, "shy": 0.7}.get(self.manner, 1.0)
        )
        phase = self.x * 0.01
        pose.lids = self._blink(t, emotion)
        pose.turn, pose.gaze = self._look(t, speaking)
        pose.breath = math.sin(t * 1.9 + phase)
        pose.sway = 7 * zest * math.sin(t * 0.85 + phase) + 2 * math.sin(t * 2.3 + phase)
        pose.roll = 0.035 * math.sin(t * 0.7 + phase * 2) + 0.05 * face["tilt"] * self.facing * (
            1 if face["tilt"] > 0 else 0
        )
        pose.nod = 0.5 * face["drop"] + 0.08 * math.sin(t * 1.3 + phase)
        pose.lean = 0.02 * self.facing
        if speaking is not None:
            inner = t - speaking["start"]
            pose.mouth = lipsync.at(speaking["open"], inner)
            pose.wide = lipsync.at(speaking["wide"], inner)
            stress = lipsync.at(speaking["stress"], inner)
            pose.nod += 0.3 * zest * (stress - 0.4)  # đầu nhấn theo chỗ lên giọng
            pose.roll += 0.03 * zest * math.sin(inner * 3.1)
            pose.lean += 0.03 * zest * self.facing
        else:
            self._listen(t, pose)
        if emotion in ("laugh", "cry"):
            pose.hop += 6 * abs(math.sin(t * 13))
        elif emotion == "scared":
            pose.sway += 2.5 * math.sin(t * 47)
        self._startle(t, pose)
        self._gesture(t, pose, speaking)
        return pose

    def _listen(self, t: float, pose: Pose) -> None:
        """Người nghe gật nhẹ ở chỗ ngắt ý, nghiêng đầu khi câu dài."""
        for line in self.heard:
            if not line["start"] <= t <= line["end"] + 0.5 or line.get("to") not in ("", self.name):
                continue
            length = line["end"] - line["start"]
            for i in range(1, int(length / 1.5) + 2):
                at = line["start"] + i * length / (int(length / 1.5) + 1)
                if 0 <= t - at < 0.6 and _noise(self.name + "k", line["n"] * 9 + i) > 0.3:
                    pose.nod += 0.45 * math.sin((t - at) / 0.6 * math.tau)
            pose.roll += 0.05 * self.facing * smooth((t - line["start"] - 1.2) / 0.8)

    def _startle(self, t: float, pose: Pose) -> None:
        for beat in self.beats:
            if beat["emotion"] in ("surprised", "scared") and 0 <= t - beat["at"] < 0.45:
                k = (t - beat["at"]) / 0.45
                pose.hop += 26 * self.energy * math.sin(math.pi * k)


def _mix(a: tuple[float, float], b: tuple[float, float], k: float) -> tuple[float, float]:
    return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k


def _fade(t: float, line: dict[str, Any], seconds: float) -> float:
    return 1.0 - smooth((t - line["start"] - seconds) / 0.3)
