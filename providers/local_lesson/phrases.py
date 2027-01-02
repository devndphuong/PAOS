# ruff: noqa: PLR2004
"""Bài mẫu câu: hai nhân vật gặp nhau, mỗi câu một bối cảnh, rồi câu hỏi cuối (ADR-0077).

Dùng chung nhân vật, diễn xuất và cách vẽ chữ với bài "nói sai, sửa đúng". Một lớp vẽ cho cả hai
khung, chỉ khác bảng vị trí."""

from __future__ import annotations

import math
import re
from typing import Any, ClassVar

import numpy as np
import skia

from providers.local_lesson import cast, sound, timeline
from providers.local_lesson.acting import perform
from providers.local_lesson.film import GREY, Film
from providers.local_lesson.props import CORAL, CREAM, INK, TEAL, YELLOW, fill, path, stroke
from providers.local_studio import audio
from providers.local_studio.gfx import clamp, ease_out

KIND = "phrases"
_FULL = r"\u3000-\u30ff\u4e00-\u9fff\uff00-\uffef"
_THINK = 3.4  # giây để người xem nghĩ câu trả lời


def build(say: timeline.Say, lesson: dict[str, Any]) -> dict[str, Any]:
    """Mốc thời gian đo từ chính tiếng nói. Câu hỏi cuối đứng yên đủ lâu để đọc và nghĩ."""
    at: dict[str, float] = {"hook": 0.0}
    lines: dict[str, dict[str, Any]] = {}

    def talk(name: str, key: str, start: float, who: str, speed: float = 1.0) -> float:
        lines[name] = say(key, start, who, speed)
        return float(lines[name]["end"])

    end = talk("say", "say", 0.15, "")
    for n in range(len(lesson["phrases"])):
        at[f"p{n}"] = end + 0.35
        end = talk(f"ja{n}", f"ja{n}", at[f"p{n}"] + 0.45, "other")
        end = talk(f"vi{n}", f"vi{n}", end + 0.18, "")
        end = talk(f"slow{n}", f"ja{n}", end + 0.25, "other", timeline.SLOW)
        if lesson["phrases"][n].get("why"):
            end = talk(f"why{n}", f"why{n}", end + 0.35, "")
        end = talk(f"back{n}", f"back{n}", end + 0.3, "you", timeline.EASY)
    if lesson.get("practice"):
        at["full"] = end + 0.45
        end = at["full"] + 0.6
        for n, phrase in enumerate(lesson["phrases"]):
            key = f"me{n}" if phrase.get("reply") else f"back{n}"
            end = talk(f"full{n}", key, end + 0.12, "you")
    at["ask"] = end + 0.45
    end = talk("ask", "ask", at["ask"] + 0.15, "")
    return {
        "at": at,
        "lines": lines,
        "seconds": round((end + _THINK) * timeline.FPS) / timeline.FPS,
    }


def beats(plan: dict[str, Any], count: int) -> dict[str, list[tuple[float, dict[str, Any]]]]:
    """Nhìn `yaw`, `gx` dương là nhìn về phía người kia; `_prepare` đổi ra trái phải."""
    at, lines = plan["at"], plan["lines"]
    calm = {"lid": "", "mouth": "", "blush": 0, "eye": 1, "gx": 0, "brow": 0.3, "shrug": 0}
    other: list[tuple[float, dict[str, Any]]] = [
        (0.0, {"tilt": 5, "yaw": 0.5, "brow": 0.8, "gx": 0.5}),
        (0.9, {"lid": "happy", "blush": 0.5, "tilt": -5}),
    ]
    you: list[tuple[float, dict[str, Any]]] = [
        (0.0, {"tilt": -5, "yaw": 0.5, "brow": 1, "gx": 0.5, "eye": 1.12}),
        (1.2, {"eye": 1, "tilt": 4, "lid": "happy"}),
    ]
    for n in range(count):
        turn = 1 if n % 2 else -1
        other += [
            (at[f"p{n}"], {**calm, "tilt": 4 * turn, "yaw": 0.45, "brow": 0.9}),
            (lines[f"ja{n}"]["end"], {"lid": "happy", "blush": 0.6}),
            (
                lines[f"slow{n}"]["start"] - 0.15,
                {"lid": "", "tilt": -4 * turn, "yaw": 0, "brow": 1},
            ),
            (
                lines[f"back{n}"]["start"] - 0.1,
                {"yaw": 0.6, "gx": 0.8, "brow": 0.6, "tilt": 6 * turn},
            ),
            (lines[f"back{n}"]["end"] - 0.1, {"lid": "happy", "blush": 0.9}),
        ]
        you += [
            (at[f"p{n}"], {**calm, "yaw": 0.6, "gx": 0.8, "tilt": -4 * turn}),
            (lines[f"vi{n}"]["start"], {"mouth": "o", "eye": 1.15, "brow": 1.1}),
            (lines[f"slow{n}"]["start"], {"mouth": "", "eye": 1, "tilt": 6 * turn, "brow": 0.5}),
            (lines[f"back{n}"]["start"] - 0.1, {"yaw": 0.3, "brow": 0.9, "tilt": -3 * turn}),
            (lines[f"back{n}"]["end"], {"lid": "happy", "blush": 0.8}),
        ]
    if "full" in at:
        last = lines[f"full{count - 1}"]["end"]
        you += [(at["full"], {**calm, "yaw": 0.25, "gx": 0.3, "brow": 0.9, "tilt": -4}),
                (last, {"lid": "happy", "blush": 0.9, "tilt": 6})]  # fmt: skip
        other += [(at["full"], {**calm, "yaw": 0.6, "gx": 0.8, "tilt": 5}),
                  (last, {"lid": "happy", "blush": 0.8})]  # fmt: skip
    other.append((at["ask"], {**calm, "yaw": 0.2, "tilt": -6, "brow": 1}))
    you.append((at["ask"], {**calm, "yaw": 0.2, "tilt": 7, "gx": 0.6, "gy": -0.7, "mouth": "wave"}))
    return {"you": you, "other": other}


class Phrases(Film):
    # (x, y, cỡ, phía) của người Nhật rồi người học; thẻ câu (x, y, rộng, cao)
    PEOPLE: ClassVar = {"other": (285, 1340, 0.66, "left"), "you": (800, 1340, 0.66, "right")}
    CARD: ClassVar = (40, 372, 1000, 470)
    TITLE: ClassVar = (270, 158)  # dòng đầu, cách dòng
    ASK: ClassVar = (150, 560, 470)  # đỉnh thẻ câu hỏi, đỉnh các lựa chọn, chiều cao cả cụm
    CALL = 1690
    MORE = 60  # thẻ cả đoạn cao hơn thẻ một câu chừng này

    def _prepare(self) -> None:
        phrases = self.lesson["phrases"]
        moods = beats(self.plan, len(phrases))
        self.spots = self._seats()
        for who, mood in moods.items():
            side = self.spots[who][3]
            mirrored = cast.SPEC[self.key[who]]["cut"] not in ("", side)
            way = (1 if side == "left" else -1) * (-1 if mirrored else 1)
            for _start, pose in mood:
                pose |= {k: pose[k] * way for k in ("yaw", "gx") if k in pose}
        greet = [(0.1, 1.6)] + [
            (self.lines[f"ja{n}"]["start"] - 0.1, self.lines[f"ja{n}"]["end"] + 0.2)
            for n in range(len(phrases))
        ]
        self.acts = {
            who: perform(
                moods[who], [x for x in self.lines.values() if x["who"] == who], self.seconds,
                seed=seed, waving=greet if who == "other" else [], frozen=[],
            )
            for who, seed in (("you", 3), ("other", 8))
        }  # fmt: skip

    def _seats(self) -> dict[str, tuple[float, float, float, str]]:
        return dict(self.PEOPLE)

    def _scene(self, name: str) -> Any:
        if name[0] == "p":
            return lambda t, u: self._phrase(int(name[1:]), t, u)
        return {"hook": self._meet, "ask": self._question, "full": self._whole}[name]

    def _pair(self, t: float, u: float, speaker: str = "", grow: float = 0.0) -> None:
        """Người đang nói nhích lên trước; lúc mới vào cảnh thì mỗi người bước vào từ một bên."""
        away = (1 - ease_out(clamp(u / 0.4))) * 700 if t > 0.5 else 0
        for who in sorted(self.spots, key=lambda w: w == speaker):
            x, y, size, side = self.spots[who]
            k = size * (1.06 if who == speaker else 1.0) * (1 + grow)
            self.person(who, t, x - away if side == "left" else x + away, y, k, side)

    def _meet(self, t: float, u: float) -> None:
        self.place("s0", 1.08 + 0.02 * u, 5, 0.1, t)
        self._pair(t, u, grow=0.05)
        for i, words in enumerate(self.lesson["hook"]):
            y = self.TITLE[0] + i * self.TITLE[1]
            self.slam(words, self.MIDDLE, y, 124, u + 1, CREAM if i else YELLOW, -2)

    def _phrase(self, n: int, t: float, u: float) -> None:
        phrase, lines = self.lesson["phrases"][n], self.lines
        slow, back = lines[f"slow{n}"], lines[f"back{n}"]
        replying = t >= back["start"] - 0.12
        why = lines.get(f"why{n}")
        if why and why["start"] - 0.15 <= t and not replying:
            self._why_card(n, t, u, t - why["start"] + 0.15)
            return
        slowly = slow["start"] - 0.1 <= t < back["start"] - 0.12
        self.place(f"s{n}", 1.06 + 0.012 * u, 6, 0.06, t)
        speaking = lines[f"ja{n}"]["start"] <= t < lines[f"ja{n}"]["end"] or slowly
        self._pair(t, u, "you" if replying else "other" if speaking else "")
        x, y, w, h = self.CARD
        said = phrase.get("reply") if replying and phrase.get("reply") else phrase
        line = back if replying else slow if slowly else lines[f"ja{n}"]
        with self.pop(x + w / 2, y + h / 2, u - 0.12):
            self.card(x, y, w, h)
            self._tail("you" if replying else "other", y + h)
            if said.get("read"):
                self.sentence(_bare(line), t, y + h * 0.47, 112)
                read = f"[ {said['read']} ]"
                self.text(read, x + w / 2, y + h * 0.66, self.fitted(read, 52, w - 80), CORAL)
            else:  # đề bài không ghi cách đọc: hiện romaji máy sinh dưới từng từ
                self.sentence(line, t, y + h * 0.5, 112)
            if t >= lines[f"vi{n}"]["start"] - 0.1:
                mean = said["vi"]
                more = (
                    str(phrase.get("en") or "")
                    if self.lesson.get("english") and not said.get("reply")
                    else ""
                )
                self.text(
                    mean,
                    x + w / 2,
                    y + h * (0.82 if more else 0.87),
                    self.fitted(mean, 66 if not more else 56, w - 80),
                    INK,
                )
                if more:
                    self.text(more, x + w / 2, y + h * 0.94, self.fitted(more, 42, w - 80), GREY)
        label = str(phrase.get("label") or "").upper()
        self._pill(
            f"{n + 1}/{len(self.lesson['phrases'])}   {label}".strip(), y - 62, TEAL, u - 0.05
        )
        if slowly:
            self._pill("nghe chậm", y + h + 40, CORAL, t - slow["start"] + 0.1, 40)

    def _why_card(self, n: int, t: float, u: float, v: float) -> None:
        """Cách dùng: mẫu câu, lời giải thích, và từ mới có trong câu."""
        phrase = self.lesson["phrases"][n]
        why, x, y, w, h = phrase["why"], *self.CARD
        self.place(f"s{n}", 1.06 + 0.012 * u, 9, 0.16, t)
        self._pair(t, u)
        words = phrase.get("words") or []
        with self.pop(x + w / 2, y + h / 2, v):
            self.card(x, y, w, h)
            form = why.get("form") or phrase["ja"]
            self.card(x + 40, y + 36, w - 80, 112, YELLOW, 30)
            self._mixed(form, x + w / 2, y + 112, 62, w - 140)
            rows = _wrap(why["note"], 34)
            room = h - 206 - (84 if words else 0)
            size = min(54.0, room / (len(rows) * 1.28))
            start = y + 184 + (room - len(rows) * size * 1.28) / 2 + size * 0.95
            for i, row in enumerate(rows):
                self.text(row, x + w / 2, start + i * size * 1.28, self.fitted(row, size, w - 80))
            wide = (w - 60) / max(1, len(words))
            for i, word in enumerate(words):
                kana = word["kana"] if word["kana"] and word["kana"] != word["ja"] else ""
                text = f"{word['ja']}{f'（{kana}）' if kana else ''} {word['vi']}"  # noqa: RUF001
                with self.pop(x + 30 + wide * (i + 0.5), y + h - 46, v - 0.5 - 0.15 * i):
                    self._mixed(text, x + 30 + wide * (i + 0.5), y + h - 34, 38, wide - 30, GREY)
        self._pill(f"{n + 1}/{len(self.lesson['phrases'])}   CÁCH DÙNG", y - 62, CORAL, v)

    def _mixed(
        self, words: str, x: float, y: float, size: float, room: float, color: int = INK
    ) -> None:
        """Một dòng vừa tiếng Việt vừa chữ Nhật: mỗi đoạn dùng đúng phông của nó, không ô vuông."""
        runs = re.findall(f"[{_FULL}]+|[^{_FULL}]+", words)
        kinds = ["ja" if re.match(r"[\u3000-\uffef]", r) else "vi" for r in runs]
        wide = sum(self.font(size, k).measureText(r) for r, k in zip(runs, kinds, strict=True))
        size *= min(1.0, room / wide)
        at = x - min(wide, room) / 2
        for run, kind in zip(runs, kinds, strict=True):
            font = self.font(size, kind)
            self.c.drawString(run, at, y, font, fill(color))
            at += font.measureText(run)

    def _whole(self, t: float, u: float) -> None:
        """Nhân vật nói liền cả đoạn; câu đang nói thì sáng."""
        phrases, lines = self.lesson["phrases"], self.lines
        self.place("s0", 1.08 + 0.01 * u, 8, 0.12, t)
        self._pair(t, u, "you")
        x, y, w, h = self.CARD
        h += self.MORE
        step = (h - 40) / len(phrases)
        with self.pop(x + w / 2, y + h / 2, u - 0.05):
            self.card(x, y, w, h)
            self._tail("you", y + h)
            for i, phrase in enumerate(phrases):
                top, line = y + 20 + i * step, lines[f"full{i}"]
                if line["start"] - 0.05 <= t < line["end"] + 0.1:
                    box = skia.Rect.MakeXYWH(x + 24, top + 4, w - 48, step - 8)
                    self.c.drawRoundRect(box, 24, 24, fill(YELLOW))
                ja = phrase["ja"].strip("。")
                size = min(64.0, step * 0.44)
                self.text(ja, x + w / 2, top + step * 0.48, self.fitted(ja, size, w - 100, "ja"))
                mean = self.fitted(phrase["vi"], size * 0.62, w - 100)
                self.text(phrase["vi"], x + w / 2, top + step * 0.84, mean, GREY)
        self._pill("NÓI LIỀN CẢ ĐOẠN", y - 62, TEAL, u - 0.05)

    def _pill(self, words: str, y: float, color: int, u: float, size: float = 54) -> None:
        font = self.fitted(words, size, self.CARD[2] - 80)
        wide, tall = font.measureText(words) + 70, size * 1.75
        with self.pop(self.MIDDLE, y, u):
            self.card(self.MIDDLE - wide / 2, y - tall / 2, wide, tall, color, tall / 2)
            self.text(words, self.MIDDLE, y + size * 0.35, font, CREAM)

    def _tail(self, who: str, y: float) -> None:
        """Đuôi thẻ chỉ về người đang nói."""
        x = self.CARD[0] + self.CARD[2] * (0.25 if who == "other" else 0.75)
        lean = -30 if who == "other" else 30
        shape = (("M", x - 40, y - 5), ("L", x + lean, y + 62), ("L", x + 40, y - 5))
        self.c.drawPath(path(*shape), fill(CREAM))
        edge = skia.Path()
        edge.moveTo(x - 40, y)
        edge.lineTo(x + lean, y + 62)
        edge.lineTo(x + 40, y)
        self.c.drawPath(edge, stroke(6))

    def _question(self, t: float, u: float) -> None:
        last = len(self.lesson["phrases"]) - 1
        self.place(f"s{last}", 1.1 + 0.01 * u, 12, 0.3, t)
        self._pair(t, u)
        x, _y, w, _h = self.CARD
        top, first, room = self.ASK
        rows = _wrap(self.lesson["ask"], 25)
        size = min(76, 250 / len(rows))
        with self.pop(x + w / 2, top + 160, u - 0.05):
            self.card(x, top, w, 340, YELLOW)
            start = top + 170 - (len(rows) - 1) * size * 0.64 + size * 0.34
            for i, row in enumerate(rows):
                self.text(row, x + w / 2, start + i * size * 1.28, self.fitted(row, size, w - 80))
        phrases = self.lesson["phrases"]
        columns = 1 if len(phrases) <= 3 else 2  # nhiều câu thì chia hai cột, chỉ hiện chữ Nhật
        step = min(150.0, room / math.ceil(len(phrases) / columns))
        wide = (w - 120 + 24) / columns - 24
        for i, phrase in enumerate(phrases):
            left = x + 60 + (i % columns) * (wide + 24)
            at, ja = first + i // columns * step, phrase["ja"].strip("。")
            with self.pop(left + wide / 2, at + step * 0.42, u - 0.5 - 0.16 * i, 8):
                self.card(left, at, wide, step * 0.84, CREAM, step * 0.3)
                share = 0.5 if columns == 1 else 0.92
                beside = columns == 1 and bool(phrase.get("read"))
                big = self.fitted(ja, step * 0.4, wide * (share if beside else 0.92), "ja")
                self.text(ja, left + wide * (0.28 if beside else 0.5), at + step * 0.57, big)
                if columns == 1 and phrase.get("read"):
                    low = self.fitted(phrase["read"], step * 0.3, wide * 0.42)
                    self.text(phrase["read"], left + wide * 0.76, at + step * 0.52, low, GREY)
        if u > 1.4:
            bounce = 5 * math.sin(t * 5)
            call = "Viết câu của bạn" if self.lesson.get("drill") else "Viết câu trả lời"
            self._pill(f"{call} ở bình luận", self.CALL + bounce, CORAL, u - 1.4, 50)


class Wide(Phrases):
    W, H = 1920, 1080
    MIDDLE, ROOM = 1400, 900
    REACH = 960
    PEOPLE: ClassVar = {"other": (225, 660, 0.58, "left"), "you": (650, 660, 0.58, "right")}
    CARD: ClassVar = (930, 300, 940, 480)
    TITLE: ClassVar = (400, 155)
    ASK: ClassVar = (70, 450, 440)
    CALL = 980
    MORE = 120

    def _seats(self) -> dict[str, tuple[float, float, float, str]]:
        """Nhân vật bị bảng tranh cắt cụt một bên phải đứng sát mép; người nguyên vẹn đứng trong."""
        seats = dict(self.PEOPLE)
        if cast.SPEC[self.key["you"]]["cut"]:
            x, y, size, _ = seats["other"]
            seats["other"] = (*seats["you"][:3], "right")
            seats["you"] = (x, y, size, "left")
        return seats

    def _tail(self, who: str, y: float) -> None:
        """Thẻ nằm bên phải hai người: đuôi chỉ sang trái, lệch theo người đang nói."""
        x, mid = self.CARD[0], self.CARD[1] + self.CARD[3] * (0.5 if who == "other" else 0.68)
        self.c.drawPath(
            path(("M", x + 5, mid - 36), ("L", x - 58, mid + 10), ("L", x + 5, mid + 36)),
            fill(CREAM),
        )
        edge = skia.Path()
        edge.moveTo(x, mid - 36)
        edge.lineTo(x - 58, mid + 10)
        edge.lineTo(x, mid + 36)
        self.c.drawPath(edge, stroke(6))


def _bare(line: dict[str, Any]) -> dict[str, Any]:
    """Bỏ romaji máy sinh: bài này hiện cách đọc ghi trong kịch bản, chỉ một kiểu viết."""
    return {**line, "chunks": [[{**w, "low": ""} for w in chunk] for chunk in line["chunks"]]}


def _wrap(text: str, most: int) -> list[str]:
    rows = [""]
    for word in text.split():
        if rows[-1] and len(rows[-1]) + 1 + len(word) > most:
            rows.append("")
        rows[-1] = f"{rows[-1]} {word}".strip()
    return rows


def track(plan: dict[str, Any], voices: list[tuple[float, Any]], seed: int) -> Any:
    at, seconds, lines = plan["at"], plan["seconds"], plan["lines"]
    scenes = [v for k, v in at.items() if k != "hook"]
    effects = [(v - 0.14, "whoosh") for v in scenes] + [(v + 0.12, "pop") for v in scenes]
    effects += [(x["start"] - 0.1, "pop") for k, x in lines.items() if k.startswith("vi")]
    effects += [(x["end"] - 0.05, "shimmer") for k, x in lines.items() if k.startswith("back")]
    bed = np.array(sound.compose_track("cute", seconds, seed)[0]) * 0.75
    mixed, _voice = audio.mix(seconds, voices, effects, bed, 3)
    return np.clip(np.array(mixed), -1, 1)
