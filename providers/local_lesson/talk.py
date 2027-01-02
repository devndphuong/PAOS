# ruff: noqa: PLR2004
"""Hội thoại dựng như phim: cắt cảnh theo người nói, mỗi người nói đúng lời của mình (ADR-0080).

Ba cỡ cảnh: cảnh rộng có cả hai người, cận cảnh người đang nói, và quay sang người nghe ngay trước
khi họ đáp. Mỗi người một góc máy, một tranh nền, nên mắt người xem biết ai đang nói với ai."""

from __future__ import annotations

import math
from typing import Any, ClassVar

import numpy as np
import skia

from providers.local_lesson import cast, sound, timeline
from providers.local_lesson.acting import perform
from providers.local_lesson.film import GREY, Film
from providers.local_lesson.phrases import _wrap as _greedy
from providers.local_lesson.props import CORAL, CREAM, GREEN, INK, TEAL, YELLOW, fill
from providers.local_lesson.puppet import Puppet
from providers.local_studio import audio
from providers.local_studio.gfx import clamp, ease_in_out
from providers.local_toon.captions import Type

KIND = "talk"
_TINTS = (TEAL, CORAL, GREEN, 0xFF8E6BFF)  # mỗi người một màu ở nhãn tên và chữ đang nói
_EARLY = 0.22  # máy quay sang người sắp nói trước khi họ cất lời
# cảm xúc -> dáng của người nói
_POSE: dict[str, dict[str, Any]] = {
    "greet": {"lid": "happy", "brow": 0.9, "tilt": 5, "blush": 0.3},
    "bow": {"pitch": 1.5, "hy": 34, "lid": "happy", "brow": 0.3, "tilt": 0},
    "happy": {"lid": "happy", "blush": 0.9, "brow": 0.9, "tilt": -6, "hy": -8},
    "sorry": {"pitch": 1.1, "hy": 22, "brow": -0.5, "mouth": "wave", "tilt": 4},
    "surprised": {"eye": 1.28, "brow": 1.4, "mouth": "o", "shrug": 0.8, "hy": -12},
    "sad": {"brow": -0.6, "pitch": 0.9, "tilt": 7, "mouth": "wave", "eye": 0.9},
    "ask": {"brow": 1.1, "tilt": 8, "eye": 1.08},
    "nod": {"pitch": 0.8, "lid": "happy", "brow": 0.5, "tilt": -3},
    "shake": {"brow": -0.2, "tilt": -6, "yaw": -0.3},
    "think": {"gx": 0.2, "gy": -0.9, "tilt": 9, "brow": 0.4, "mouth": "wave"},
}
# cảm xúc của người nói -> dáng của người nghe
_HEARD: dict[str, dict[str, Any]] = {
    "ask": {"brow": 0.9, "tilt": -5, "eye": 1.06}, "happy": {"lid": "happy", "tilt": 4},
    "sad": {"brow": -0.4, "tilt": 6}, "surprised": {"eye": 1.15, "brow": 0.9},
    "bow": {"lid": "", "smile": 1.0, "tilt": 3}, "sorry": {"brow": 0.5, "tilt": 5},
}  # fmt: skip
_CALM = {"lid": "", "mouth": "", "blush": 0, "eye": 1, "gx": 0, "gy": 0, "brow": 0.3, "shrug": 0,
         "pitch": 0, "hy": 0}  # fmt: skip


def build(say: timeline.Say, lesson: dict[str, Any]) -> dict[str, Any]:
    """Nhịp nói chuyện thật: hỏi xong đợi một chút, trả lời ngắn thì đáp ngay."""
    at: dict[str, float] = {"hook": 0.0}
    lines: dict[str, dict[str, Any]] = {}

    def talk(name: str, key: str, start: float, who: str, speed: float = 1.0) -> float:
        lines[name] = say(key, start, who, speed)
        return float(lines[name]["end"])

    # không có giọng dẫn đọc tên bài (màn Hoạt hình kể chuyện) thì chỉ hiện tên một nhịp ngắn
    end = (
        talk("say", "say", 0.15, "") if "say" in lesson["told"] else 1.5 if lesson["hook"] else 0.3
    )
    turns = lesson["turns"]
    for n, turn in enumerate(turns):
        before = turns[n - 1] if n else {}
        gap = 0.45 if not n else 0.62 if before.get("mood") == "ask" else 0.3
        gap += 0.25 if turn.get("mood") in ("think", "sad") else 0.0
        at[f"t{n}"] = end + gap - (_EARLY if n else 0.05)
        end = talk(f"t{n}", f"t{n}", end + gap, turn["who"], float(turn.get("rate") or 1.0))
    if lesson.get("recap"):
        at["recap"] = end + 0.6
        end = at["recap"] + 0.35
        for n in range(len(lesson["recap"])):
            end = talk(f"r{n}", f"r{n}", end + 0.3, "", timeline.EASY)
            end = talk(f"m{n}", f"m{n}", end + 0.12, "") if f"m{n}" in lesson["told"] else end + 0.5
    if lesson.get("ask"):
        at["ask"] = end + 0.5
        end = talk("ask", "ask", at["ask"] + 0.15, "") + 2.6
    else:
        end += 1.3
    return {"at": at, "lines": lines, "seconds": round(end * timeline.FPS) / timeline.FPS}


def shots(lesson: dict[str, Any], plan: dict[str, Any]) -> list[str]:
    """Cỡ cảnh của từng lượt: mở đầu và kết thúc rộng, ở giữa cận, lâu lâu lùi ra cho dễ thở."""
    turns, out, close = lesson["turns"], [], 0
    for n, turn in enumerate(turns):
        line = plan["lines"][f"t{n}"]
        brief = line["end"] - line["start"] < 1.1
        greeting = turn.get("mood") in ("bow", "greet") and n < 2
        wide = not turn["who"] or n == 0 or greeting or n == len(turns) - 1 or close >= 3
        wide = wide and not (out and out[-1] == "wide" and n > 1 and not brief and turn["who"])
        out.append("wide" if wide else "close")
        close = 0 if wide else close + 1
    return out


def _wrap(text: str, most: int) -> list[str]:
    """Các dòng dài gần bằng nhau: không để một chữ đứng lẻ ở dòng cuối."""
    rows = _greedy(text, most)
    while len(rows) > 1 and len(tighter := _greedy(text, most - 1)) == len(rows):
        rows, most = tighter, most - 1
    return rows


class Talk(Film):
    W, H = 1080, 1920
    MIDDLE, ROOM, REACH = 540, 940, 980
    # cảnh rộng: chỗ đứng từng người; cận cảnh: (x khi ở bên trái, x khi ở bên phải, y, cỡ)
    PAIR: ClassVar = ((292, 1250, 0.74, "left"), (792, 1250, 0.74, "right"))
    CLOSE: ClassVar = (540, 540, 800, 1.2)
    CAPTION: ClassVar = (40, 1000, 1610)  # mép trái, bề rộng, đáy thẻ phụ đề
    ABOVE: ClassVar = 790  # cảnh rộng khung dọc: thẻ chữ nằm trên đầu hai người; 0 là nằm dưới
    TITLE: ClassVar = (270, 150)
    SIZE, MOST_ROWS = 84, 2
    RECAP: ClassVar = (
        1000,
        850,
        130,
    )  # bề rộng thẻ, chiều cao dành cho thẻ, mỗi câu thêm lùi xuống
    REST: ClassVar = None  # chỗ đứng lúc nhắc lại; None là như cảnh rộng
    DROP = 0  # lúc hiện tên bài, người lùi xuống chừng này để không đè lên chữ

    def __init__(self, job: dict[str, Any], surface: Any) -> None:
        self.lesson, self.plan = job["lesson"], job["plan"]
        self.at, self.lines = self.plan["at"], self.plan["lines"]
        self.seconds = float(self.plan["seconds"])
        self.order = timeline.segments(self.plan)
        self.type = Type()
        self.c: Any = None
        context = surface._gr if surface.gpu else None
        self.key = self.lesson["cast"]
        self.puppets = {who: Puppet(name, context) for who, name in self.key.items()}
        self.shots = shots(self.lesson, self.plan)
        self.language = str(self.lesson.get("language") or "ja")
        self._photos: dict[tuple[str, float], Any] = {}
        self._prepare()

    # --- diễn xuất --------------------------------------------------------------------------
    def _side(self, who: str) -> str:
        """Người nói lẻ đứng trái, người nói chẵn đứng phải; giữ nguyên suốt video."""
        return "right" if list(self.key).index(who) % 2 else "left"

    def _partner(self, n: int) -> str:
        """Người đang nghe ở lượt `n`: người nói gần nhất trước hoặc sau đó."""
        turns = self.lesson["turns"]
        who = turns[n]["who"]
        near = sorted(range(len(turns)), key=lambda k: (abs(k - n), k > n))
        return next((turns[k]["who"] for k in near if turns[k]["who"] not in ("", who)), "")

    def _toward(self, who: str) -> float:
        side = self._side(who)
        mirrored = cast.SPEC[self.key[who]]["cut"] not in ("", side)
        return (1 if side == "left" else -1) * (-1 if mirrored else 1)

    def _prepare(self) -> None:
        moods: dict[str, list[tuple[float, dict[str, Any]]]] = {
            who: [(0.0, {**_CALM, "yaw": 0.4, "tilt": 4, "brow": 0.7}),
                  (0.9, {"lid": "happy", "blush": 0.4, "tilt": -3})]
            for who in self.key
        }  # fmt: skip
        waves: dict[str, list[tuple[float, float]]] = {who: [(0.1, 1.5)] for who in self.key}
        for n, turn in enumerate(self.lesson["turns"]):
            line, who, mood = self.lines[f"t{n}"], turn["who"], turn.get("mood") or ""
            start, end = line["start"], line["end"]
            sway = 3 if n % 4 < 2 else -3
            for other in self.key:
                if other == who:
                    continue
                heard = _HEARD.get(mood, {"tilt": sway, "brow": 0.45})
                moods[other].append((start + 0.25, {**_CALM, "yaw": 0.55, "gx": 0.7, **heard}))
            if not who:
                continue
            calm = {**_CALM, "yaw": 0.5, "gx": 0.6, "tilt": -sway, "brow": 0.6}
            moods[who].append((start - 0.18, calm))
            pose = _POSE.get(mood, {})
            if mood in ("bow", "sorry"):  # cúi sau khi nói được nửa câu, rồi ngẩng lên cười
                moods[who].append((start + (end - start) * 0.45, {**calm, **pose}))
                moods[who].append((end + 0.18, {**_CALM, "yaw": 0.5, "lid": "happy", "blush": 0.5}))
            else:
                moods[who].append((start + 0.05, {**calm, **pose}))
                moods[who].append((end, {"mouth": "", "hy": 0, "pitch": 0, "eye": 1}))
            if mood in ("greet", "happy") or (mood == "bow" and n < 2):
                waves[who].append((start - 0.1, min(end + 0.3, start + 1.8)))
        last = self.at.get("ask", self.lines[self._last()]["end"] + 0.2)
        if "recap" in self.at:  # cùng nhìn lên thẻ chữ, gật theo từng câu nhắc lại
            last = max(last if "ask" in self.at else 0.0, self.seconds - 1.6)
            self._listen(moods)
        for who in self.key:
            away = {**_CALM, "yaw": 0.1, "lid": "happy", "blush": 0.6, "tilt": 4}
            moods[who].append((last, away))
            waves[who].append((self.seconds - 1.5, self.seconds))
        self.acts = {}
        for seed, (who, mood) in enumerate(moods.items()):
            way = self._toward(who)
            for _start, pose in mood:
                pose |= {k: pose[k] * way for k in ("yaw", "gx") if k in pose}
            mine = [x for x in self.lines.values() if x["who"] == who]
            self.acts[who] = perform(
                mood, mine, self.seconds, seed=3 + 5 * seed, waving=waves[who], frozen=[]
            )

    def _listen(self, moods: dict[str, list[tuple[float, dict[str, Any]]]]) -> None:
        for k, who in enumerate(self.key):
            moods[who].append((self.at["recap"], {**_CALM, "yaw": 0.5, "gx": 0.6, "brow": 0.7}))
            for n in range(len(self.lesson["recap"])):
                line = self.lines[f"r{n}"]
                lean = 4 if (n + k) % 2 else -4
                moods[who].append(
                    (line["start"] + 0.15 * k, {"tilt": lean, "lid": "", "brow": 0.9})
                )
                moods[who].append((line["end"] + 0.1 * k, {"pitch": 0.9, "hy": 14}))
                moods[who].append((line["end"] + 0.35, {"pitch": 0, "hy": 0, "lid": "happy"}))

    def _last(self) -> str:
        return f"t{len(self.lesson['turns']) - 1}"

    # --- cảnh -------------------------------------------------------------------------------
    def _scene(self, name: str) -> Any:
        if name[0] == "t":
            return lambda t, u: self._turn(int(name[1:]), t, u)
        return {"hook": self._open, "recap": self._recap, "ask": self._close}[name]

    def draw(self, canvas: Any, t: float) -> None:
        """Cắt cảnh gọn như phim, không rung hay phóng như bài "nói sai, sửa đúng"."""
        self.c = canvas
        name, start = [(k, a) for k, a in self.order if a <= t][-1]
        self._scene(name)(t, t - start)
        canvas.drawRect(
            skia.Rect.MakeXYWH(0, self.H - 12, self.W * t / self.seconds, 12), fill(CORAL)
        )

    def _seat(self, who: str, x: float, size: float, side: str) -> tuple[float, float]:
        """(x, cỡ) sao cho mép tranh bị cắt cụt luôn nằm ngoài khung hình."""
        spec = cast.SPEC[self.key[who]]
        wide = (spec["crop"][2] - spec["crop"][0]) * cast.ZOOM
        before = spec["head"][0]
        if side and spec["cut"] not in ("", side):  # tranh được lật
            before = wide - before
        after = wide - before
        if self.H > self.W and size > 1:  # cận cảnh khung dọc: thân người phải phủ kín bề ngang
            size = max(size, (self.W + 24) / wide)
            return min(before * size - 8, max(self.W - after * size + 8, x)), size
        if side == "left":
            return min(x, before * size - 8), size
        return max(x, self.W - after * size + 8), size

    def _back(self, view: str, zoom: float, blur: float, dark: float, t: float, place: str) -> None:
        places = self.lesson.get("places") or {}
        wanted = (f"{place}{view}", f"{place}wide", view, next(iter(places), "wide"))
        self.place(next((k for k in wanted if k in places), "wide"), zoom, blur, dark, t)

    def _two(
        self,
        t: float,
        u: float,
        speaker: str,
        place: str = "",
        n: int = 0,
        *,
        drop: float = 0,
        pair: Any = None,
    ) -> None:
        """Cảnh rộng: người nói và người nghe; ai đang nói thì nhích lên trước."""
        self._back("wide", 1.05 + 0.012 * u, 3, 0.03, t, place)
        people = list(self.key)
        if len(people) > 2 and speaker:
            people = [speaker, self._partner(n) or next(p for p in people if p != speaker)]
        people = sorted(people[:2], key=self._side)
        if len(people) == 1:
            x, y, size, _side = (pair or self.PAIR)[0]
            self.person(
                people[0], t, self.MIDDLE if self.H > self.W else x, y + drop, size * 1.15, "left"
            )
            return
        spots = dict(zip(people, pair or self.PAIR, strict=False))
        for who in sorted(people, key=lambda p: p == speaker):
            x, y, size, side = spots[who]
            grow = 1.05 if who == speaker else 1.0
            x, size = self._seat(who, x, size * grow * (1 + 0.006 * u), side)
            self.person(who, t, x, y + drop, size, side)

    def _one(self, who: str, t: float, u: float, place: str = "") -> None:
        """Cận cảnh: máy tiến chậm vào người đang nói, nền sau lưng họ nhòe hơn."""
        side = self._side(who)
        self._back(side, 1.12 + 0.02 * u, 9, 0.04, t, place)
        left, right, y, size = self.CLOSE
        push = 1 + 0.035 * ease_in_out(clamp(u / 4.0))
        x, size = self._seat(who, left if side == "left" else right, size * push, side)
        self.person(who, t, x, y, size, side)

    def _turn(self, n: int, t: float, u: float) -> None:
        turn, line = self.lesson["turns"][n], self.lines[f"t{n}"]
        who, place = turn["who"], turn.get("place") or ""
        if self.shots[n] == "wide" or not who:
            self._two(t, u, who, place, n)
        else:
            self._one(who, t, u, place)
        self._caption(turn, line, t, who)

    def _open(self, t: float, u: float) -> None:
        first = (self.lesson["turns"][0].get("place") or "") if self.lesson["turns"] else ""
        self._two(t, u, "", first, drop=self.DROP)
        for i, words in enumerate(self.lesson["hook"]):
            y = self.TITLE[0] + i * self.TITLE[1]
            self.slam(words, self.MIDDLE, y, 118, u + 1, CREAM if i else YELLOW, -2)
        for n, who in enumerate(sorted(self.key, key=self._side)[:2]):
            x, y, size, _side = self.PAIR[n]
            self._name(who, x, min(y + self.DROP + 560 * size, self.H - 90), u - 0.35 - 0.2 * n)

    def _name(self, who: str, x: float, y: float, u: float, size: float = 52) -> None:
        name = self.lesson["names"].get(who) or ""
        if not name or u < 0:
            return
        font = self.fitted(name, size, 420)
        wide, tall = font.measureText(name) + 60, size * 1.6
        x = min(self.W - wide / 2 - 16, max(wide / 2 + 16, x))
        with self.pop(x, y, u):
            tint = _TINTS[list(self.key).index(who) % len(_TINTS)]
            self.card(x - wide / 2, y - tall / 2, wide, tall, tint, tall / 2)
            self.text(name, x, y + size * 0.34, font, CREAM)

    # --- phụ đề -----------------------------------------------------------------------------
    def _rows(
        self, line: dict[str, Any], size: float, room: float
    ) -> tuple[float, list[list[dict[str, Any]]]]:
        """(cỡ chữ, các dòng). Hơi dài thì thu nhỏ để vừa một dòng; dài hẳn thì chia các dòng gần
        bằng nhau, không để một chữ đứng lẻ."""
        words = [w for chunk in line["chunks"] for w in chunk]

        def measured(at: float) -> list[float]:
            big, low = self.font(at, self.language, "Bold"), self.font(at * 0.34, "vi", "Bold")
            space = at * (0.16 if self.language in ("ja", "zh") else 0.28)
            return [
                max(big.measureText(w["w"]), low.measureText(w.get("low") or "")) + space
                for w in words
            ]

        total = sum(measured(size))
        if total > room and total <= room * 1.32:
            size *= room / total * 0.995
        while sum(measured(size)) > room * self.MOST_ROWS * 0.94 and size > 42:
            size *= 0.94
        wides = measured(size)
        count = max(1, math.ceil(sum(wides) / room))
        goal = sum(wides) / count
        rows: list[list[dict[str, Any]]] = [[]]
        used = 0.0
        for word, wide in zip(words, wides, strict=True):
            full = used + wide > room or (used + wide / 2 > goal and len(rows) < count)
            if rows[-1] and full:
                rows.append([])
                used = 0.0
            rows[-1].append({**word, "wide": wide})
            used += wide
        return size, rows

    def _caption(self, turn: dict[str, Any], line: dict[str, Any], t: float, who: str) -> None:
        if self.lesson.get("bare"):  # người dùng chọn không phụ đề
            return
        left, width, bottom = self.CAPTION
        room = width - 70
        size, rows = self._rows(line, float(self.SIZE), room)
        readings = any(w.get("low") for r in rows for w in r)
        ruby = any(over for r in rows for w in r for _b, over in w.get("parts") or [])
        step = size * (1.14 + (0.42 if readings else 0) + (0.36 if ruby else 0))
        mean = turn.get("vi") or ""
        mean = "" if mean == turn["text"] else mean
        small, tiny = size * 0.6, size * 0.5
        below = [(r, small, INK) for r in _wrap(mean, int(room / small * 1.75))] if mean else []
        if self.lesson.get("english") and turn.get("en"):
            below += [(r, tiny, GREY) for r in _wrap(turn["en"], int(room / tiny * 1.75))]
        tall = 52 + len(rows) * step + sum(s * 1.34 for _r, s, _c in below) + 30
        n = self.lesson["turns"].index(turn)
        if self.ABOVE and (self.shots[n] == "wide" or not who):
            bottom = self.ABOVE
        top = bottom - tall
        u = t - line["start"] + 0.12
        if u < 0:
            return
        with self.pop(left + width / 2, top + tall / 2, u + 0.12):
            self.card(left, top, width, tall)
            y = top + 40 + size * (0.92 + (0.36 if ruby else 0))
            tint = _TINTS[list(self.key).index(who) % len(_TINTS)] if who else GREY
            for row in rows:
                self._words(row, left + width / 2, y, size, t - line["start"], tint)
                y += step
            y += -step + size * (0.72 if readings else 0.34) + small * 0.95
            for text, s, color in below:
                self.text(text, left + width / 2, y, self.fitted(text, s, room), color)
                y += s * 1.34
        if who:
            x = left + 110 if self._side(who) == "left" else left + width - 110
            self._name(who, x, top - 6, u + 0.12, 46)

    def _words(
        self, row: list[dict[str, Any]], middle: float, y: float, size: float, inner: float,
        tint: int,
    ) -> None:  # fmt: skip
        big = self.font(size, self.language, "Bold")
        over_font, low_font = (
            self.font(size * 0.34, self.language),
            self.font(size * 0.34, "vi", "Bold"),
        )
        x = middle - sum(w["wide"] for w in row) / 2
        for word in row:
            on = word["start"] <= inner < word["end"]
            center = x + word["wide"] / 2
            if on:
                box = skia.Rect.MakeXYWH(x + 2, y - size * 0.86, word["wide"] - 4, size * 1.1)
                self.c.drawRoundRect(box, 14, 14, fill(YELLOW))
            at = center - big.measureText(word["w"]) / 2
            for base, over in word.get("parts") or [[word["w"], ""]]:
                part = big.measureText(base)
                self.c.drawString(base, at, y, big, fill(INK))
                if over:
                    self.text(over, at + part / 2, y - size * 0.95, over_font, tint)
                at += part
            if word.get("low"):
                self.text(word["low"], center, y + size * 0.52, low_font, tint if on else GREY)
            x += word["wide"]

    # --- phần kết ---------------------------------------------------------------------------
    def _recap(self, t: float, u: float) -> None:
        rows, lines = self.lesson["recap"], self.lines
        place = self.lesson["turns"][-1].get("place") or ""
        width, room, sink = self.RECAP
        drop = sink * max(0, len(rows) - 2)  # nhiều câu thì người lùi xuống nhường chỗ
        self._two(t, u, "", place, drop=min(drop, 2.5 * sink), pair=self.REST)
        room += min(drop, 2.5 * sink)
        english = bool(self.lesson.get("english"))
        step = min(310.0 if english else 280.0, (room - 210) / len(rows))
        top = max(200.0, (room - step * len(rows)) / 2 + 60)
        self.slam("NHỚ CÂU NÀY!" if len(rows) == 1 else f"NHỚ {len(rows)} CÂU NÀY!",
                  self.W / 2, top - 62, 104, u, YELLOW, -2)  # fmt: skip
        left = (self.W - width) / 2
        for n, row in enumerate(rows):
            line, at = lines[f"r{n}"], top + n * step
            on = line["start"] - 0.1 <= t < lines.get(f"m{n}", line)["end"] + 0.15
            with self.pop(self.W / 2, at + step / 2, t - line["start"] + 0.35):
                self.card(left, at, width, step - 34, YELLOW if on else CREAM)
                tall = step - 34
                size = min(86.0, tall * 0.34)
                self._line(row["text"], self.W / 2, at + tall * 0.42, size, width - 80)
                self.text(row["vi"], self.W / 2, at + tall * (0.68 if english else 0.78),
                          self.fitted(row["vi"], size * 0.62, width - 80))  # fmt: skip
                if english and row.get("en"):
                    font = self.fitted(row["en"], size * 0.5, width - 80)
                    self.text(row["en"], self.W / 2, at + tall * 0.9, font, GREY)

    def _line(self, text: str, x: float, y: float, size: float, room: float) -> None:
        self.text(text, x, y, self.fitted(text, size, room, self.language))

    def _close(self, t: float, u: float) -> None:
        self._two(t, u, "")
        left, width, bottom = self.CAPTION
        rows = _wrap(self.lesson["ask"], 26)
        size = min(70.0, 230 / len(rows))
        tall = len(rows) * size * 1.3 + 70
        with self.pop(left + width / 2, bottom - tall / 2, u):
            self.card(left, bottom - tall, width, tall, YELLOW)
            for i, row in enumerate(rows):
                y = bottom - tall + 42 + size * (0.9 + 1.3 * i)
                self.text(row, left + width / 2, y, self.fitted(row, size, width - 70))
        if u > 1.2:
            words, y = "Viết câu trả lời ở bình luận", bottom + 62 + 5 * math.sin(t * 5)
            font = self.fitted(words, 46, width - 100)
            wide = font.measureText(words) + 70
            with self.pop(left + width / 2, y, u - 1.2):
                self.card(left + (width - wide) / 2, y - 42, wide, 84, CORAL, 42)
                self.text(words, left + width / 2, y + 16, font, CREAM)


class Wide(Talk):
    W, H = 1920, 1080
    MIDDLE, ROOM, REACH = 960, 1500, 1500
    PAIR: ClassVar = ((470, 440, 0.72, "left"), (1450, 440, 0.72, "right"))
    CLOSE: ClassVar = (470, 1450, 540, 0.98)
    CAPTION: ClassVar = (310, 1300, 1040)
    ABOVE: ClassVar = 0
    TITLE: ClassVar = (150, 125)
    DROP = 270
    SIZE, MOST_ROWS = 74, 2
    RECAP: ClassVar = (880, 1000, 0)
    REST: ClassVar = ((240, 470, 0.72, "left"), (1680, 470, 0.72, "right"))

    def _caption(self, turn: dict[str, Any], line: dict[str, Any], t: float, who: str) -> None:
        """Cận cảnh khung ngang: người một bên, lời thoại bên kia, như hai trang sách."""
        n = self.lesson["turns"].index(turn)
        if who and self.shots[n] == "close":
            kept = self.CAPTION
            left = 850 if self._side(who) == "left" else 70
            self.CAPTION = (left, 1000, 720)  # type: ignore[misc]
            try:
                super()._caption(turn, line, t, who)
            finally:
                self.CAPTION = kept  # type: ignore[misc]
            return
        super()._caption(turn, line, t, who)


class Panel(Wide):
    """Nửa hình của kiểu "hiện tất cả nội dung": chữ đã nằm ở bảng bên cạnh nên hình không có chữ.

    Luôn thấy cả hai người; ai nói thì máy tiến về phía người đó, không để trống nửa khung."""

    W, H = 1789, 1080  # đúng tỉ lệ phần hình của khung dọc, `transcript.windows`
    SCALE = 652 / 1080
    MIDDLE, ROOM, REACH = 894, 1400, 1400
    PAIR: ClassVar = ((470, 540, 0.84, "left"), (1320, 540, 0.84, "right"))

    def draw(self, canvas: Any, t: float) -> None:
        canvas.save()
        canvas.scale(self.SCALE, self.SCALE)
        super().draw(canvas, t)
        canvas.restore()

    def _turn(self, n: int, t: float, u: float) -> None:
        turn = self.lesson["turns"][n]
        who, place = turn["who"], turn.get("place") or ""
        left = not who or self._side(who) == "left"
        if self.shots[n] == "wide" or not who:
            self._two(t, u, who, place, n)
        else:
            near = 1.15 + 0.04 * ease_in_out(clamp(u / 4.0))
            x, y, _size, _at = self.PAIR[0 if left else 1]
            self.c.save()
            self.c.translate(x, y)
            self.c.scale(near, near)
            self.c.translate(-x, -y)
            self._two(t, u, who, place, n)
            self.c.restore()
        if who:
            self._name(who, self.W * (0.14 if left else 0.86), self.H - 110, u + 1, 62)


class SidePanel(Panel):
    """Khung ngang: hình gần vuông bên trái, bảng chữ bên phải."""

    W, H = 1076, 1080
    SCALE = 1.0
    MIDDLE, ROOM, REACH = 538, 940, 980
    PAIR: ClassVar = ((280, 560, 0.7, "left"), (796, 560, 0.7, "right"))
    DROP = 190


def track(plan: dict[str, Any], voices: list[tuple[float, Any]], seed: int) -> Any:
    """Nhạc nhẹ hẳn khi có người nói; không tiếng "bụp" ở mỗi câu như bài học."""
    at, seconds, lines = plan["at"], plan["seconds"], plan["lines"]
    effects = [(0.1, "pop")]
    effects += [(at[k] - 0.14, "whoosh") for k in ("recap", "ask") if k in at]
    effects += [(x["start"] - 0.1, "pop") for k, x in lines.items() if k[0] == "r"]
    bed = np.array(sound.compose_track("cute", seconds, seed)[0])
    x = np.arange(len(bed)) / audio.SR
    level = np.full(len(bed), 0.72)
    for line in lines.values():
        level[(x >= line["start"] - 0.1) & (x < line["end"] + 0.1)] = 0.4
    window = int(0.25 * audio.SR)
    soft = np.convolve(level, np.ones(window) / window, "same")
    mixed, _voice = audio.mix(seconds, voices, effects, bed * soft, 3)
    return np.clip(np.array(mixed), -1, 1)
