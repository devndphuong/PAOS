"""Kiểu phụ đề "hiện tất cả nội dung" (ADR-0054): hình một bên, toàn bộ lời thoại một bên.

Mỗi lời gồm chữ của ngôn ngữ đã chọn kèm cách đọc, rồi dòng tiếng Việt. Từ đã nói được tô nền, bảng
cuộn theo tiếng. Vẽ thành luồng hình riêng rồi ghép vào video, nên cảnh quay vẫn dùng lại được."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import skia

from providers.local_studio.gfx import ease_in_out
from providers.local_toon.captions import Captions, _wide, lay_out

_BACK, _INK, _VI, _EN = 0xFF0B0D13, 0xFFECEFF5, 0xFFEBCB6A, 0xFF9DB7DA
_SAID, _NOW = 0x4D3E6DB4, 0xD93D78D8
_SCROLL = 0.45  # giây để cuộn tới lời kế tiếp


def windows(width: int, height: int) -> tuple[tuple[int, int], tuple[int, int, int, int]]:
    """((rộng, cao) của hình, (x, y, rộng, cao) của bảng chữ). Số chẵn vì bộ nén hình đòi vậy."""
    if width > height:
        scene = round(width * 0.56 / 2) * 2
        return (scene, height), (scene, 0, width - scene, height)
    share = 0.34 if height > width else 0.5
    tall = round(height * share / 2) * 2
    return (width, tall), (0, tall, width, height - tall)


class Transcript:
    def __init__(self, job: dict[str, Any], lines: list[dict[str, Any]], width: int, height: int):
        self.w, self.h, self.lines = width, height, lines
        self.unit = min(width, height * 0.9) / 1080
        self.language = str(job.get("language") or "vi")
        big = {"small": 0.84, "medium": 1.0, "large": 1.2}
        how = job.get("captions") or {}
        # điện thoại xem gần: chữ nhỏ, thanh, nhiều khoảng thở
        phone = bool(job.get("phone"))
        wanted = (47 if phone else 56) * big.get(how.get("size"), 1.0)
        self.size = wanted * max(self.unit, width / 1080 * 0.92)
        reader = {**job, "width": width, "height": height, "lines": lines}
        self.reader = Captions(reader, {})
        self.reader.edge, self.reader.light, self.reader.weight = 0.0, "Regular", "Regular"
        self.reader.hush = (0xFFB9C4D6, 0xFF93A1B8)  # cách đọc lùi lại sau chữ chính
        self.font = self.reader.type.get(self.size, self.language, how.get("font") or "", "Regular")
        self.soft = self.reader.type.get(self.size * 0.7, "vi", weight="Regular")
        self.margin = width * 0.058
        self.english = bool(how.get("english"))
        self.both = bool(how.get("second")) or self.language != "vi"
        self.blocks = self._lay_out()
        self.total = self.blocks[-1]["bottom"] if self.blocks else 0.0

    def _lay_out(self) -> list[dict[str, Any]]:
        out, y = [], self.size * 0.5
        room = self.w - 2 * self.margin
        for line in self.lines:
            words = [w for chunk in line["chunks"] for w in chunk]
            words, above, under = self.reader._readings(words, self.font)
            loose = 1.25 if under else 1.0
            rows = _left(words, self.font, room, loose)
            step = self.size * 1.34 + above + under
            top = y
            first = y + above + self.size * 1.05
            y = first + (len(rows) - 1) * step + under + self.size * 0.42
            under_it = [str(line.get("original") or "")] if self.both else []
            if self.english:
                under_it.append(str(line.get("english") or ""))
            meaning: list[str] = []
            count = []  # mỗi thứ tiếng chiếm mấy dòng, để tô màu riêng
            for text in under_it:
                native = [{"w": w} for w in text.split()]
                rows_of = lay_out(native, self.soft, room) if native else []
                meaning += [" ".join(w["w"] for w, _x in row) for row in rows_of]
                count.append(len(rows_of))
            native_rows = count[0] if self.both else 0
            lower = y + self.size * 0.62
            y += len(meaning) * self.size * 1.0
            out.append(
                {"line": line, "rows": rows, "top": top, "first": first, "step": step,
                 "under": under, "meaning": meaning, "native": native_rows,
                 "lower": lower, "bottom": y + self.size * 0.3}
            )  # fmt: skip
            y += self.size * 0.62
        return out

    # --- theo thời gian ---------------------------------------------------------------------
    def current(self, t: float) -> int:
        """Lời đang nói, hoặc lời vừa nói xong trong lúc nghỉ."""
        found = [i for i, x in enumerate(self.lines) if x["start"] - 0.25 <= t]
        return found[-1] if found else 0

    def offset(self, t: float) -> float:
        """Bảng đã cuộn bao nhiêu: lời đang nói nằm gần đỉnh, còn thấy một phần lời trước."""
        if self.total <= self.h:
            return 0.0
        now = self.current(t)
        goal = self._goal(now)
        if now == 0:
            return goal
        k = ease_in_out(min(1.0, max(0.0, (t - self.lines[now]["start"] + 0.25) / _SCROLL)))
        before = self._goal(now - 1)
        return before + (goal - before) * k

    def _goal(self, index: int) -> float:
        if index == 0:
            return 0.0
        lead = min(self.h * 0.16, self.size * 2.4)
        return min(max(0.0, self.blocks[index]["top"] - lead), max(0.0, self.total - self.h))

    def state(self, t: float) -> tuple[Any, ...]:
        """Đổi thì mới phải vẽ lại: phần lớn khung hình giống hệt khung trước."""
        now = self.current(t)
        inner = t - self.lines[now]["start"] if self.lines else 0.0
        words = [w for row in self.blocks[now]["rows"] for w, _x in row]
        said = sum(inner >= w["start"] - 0.02 for w in words)
        live = said and inner < words[said - 1]["end"] + 0.04
        return now, said, bool(live), round(self.offset(t), 1)

    # --- vẽ ---------------------------------------------------------------------------------
    def draw(self, c: Any, t: float) -> None:
        c.clear(_BACK)
        now, said, live, shift = self.state(t)
        c.save()
        c.translate(0, -shift)
        for i, block in enumerate(self.blocks):
            if block["bottom"] < shift or block["top"] > shift + self.h:
                continue
            faded = i < now
            c.saveLayerAlpha(None, 120 if faded else 255)
            self._block(c, block, said if i == now else 0, live and i == now)
            c.restore()
        c.restore()
        edge = self.size * 0.7
        for y, a, b in ((0.0, _BACK, 0x000B0D13), (self.h - edge, 0x000B0D13, _BACK)):
            if (y == 0 and shift < 1) or (y > 0 and shift + self.h >= self.total - 1):
                continue
            shade = skia.GradientShader.MakeLinear(
                [skia.Point(0, y), skia.Point(0, y + edge)], [a, b]
            )
            c.drawRect(skia.Rect.MakeXYWH(0, y, self.w, edge), skia.Paint(Shader=shade))

    def _block(self, c: Any, block: dict[str, Any], said: int, live: bool) -> None:
        count, size, font = 0, self.size, self.font
        for r, row in enumerate(block["rows"]):
            y = block["first"] + r * block["step"]
            for word, x in row:
                count += 1
                wide = _wide(word, font)
                spare = (wide - font.measureText(word["w"])) / 2
                spot = self.margin + x + spare
                if count <= said:
                    box = skia.Rect.MakeLTRB(
                        self.margin + x - size * 0.12, y - size * 0.92,
                        self.margin + x + wide + size * 0.12, y + size * 0.24,
                    )  # fmt: skip
                    tone = _NOW if live and count == said else _SAID
                    c.drawRoundRect(
                        box, size * 0.14, size * 0.14, skia.Paint(Color=tone, AntiAlias=True)
                    )
                c.drawString(word["w"], spot, y, font, skia.Paint(Color=_INK, AntiAlias=True))
                if "wide" in word:
                    self.reader._sounds(c, word, spot, y, font, True)
        for i, text in enumerate(block["meaning"]):
            y = block["lower"] + i * size * 1.0
            tone = _VI if i < block["native"] else _EN
            c.drawString(text, self.margin, y, self.soft, skia.Paint(Color=tone, AntiAlias=True))


def _left(
    words: list[dict[str, Any]], font: Any, room: float, loose: float
) -> list[list[tuple[Any, float]]]:
    """Dòng canh trái, đầy dòng rồi mới xuống (khác phụ đề trên hình là chia đều)."""
    rows = lay_out(words, font, 1e9, loose)[0] if words else []
    out: list[list[tuple[Any, float]]] = [[]]
    start = 0.0
    for word, x in rows:
        if out[-1] and x - start + _wide(word, font) > room:
            out.append([])
            start = x
        out[-1].append((word, x - start))
    return out


def render(  # noqa: PLR0917 — một lệnh ghép: nguồn, đích, cỡ, thời lượng
    ffmpeg: str, job: dict[str, Any], lines: list[dict[str, Any]], scenes: Path, out: Path,
    size: tuple[int, int], total: float, fps: int,
) -> None:  # fmt: skip
    """Ghép bảng chữ vào cạnh (hoặc dưới) phần hình đã dựng."""
    _scene, (x, y, w, h) = windows(*size)
    sheet = Transcript({**job, "phone": size[1] > size[0]}, lines, w, h)
    surface = skia.Surface(w, h)
    canvas = surface.getCanvas()
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(scenes)]
    cmd += ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-"]
    graph = f"[0:v]pad={size[0]}:{size[1]}:0:0:color=0x0B0D13[a];[a][1:v]overlay={x}:{y}:shortest=1"
    cmd += ["-filter_complex", graph, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
    cmd += ["-pix_fmt", "yuv420p", "-r", "30", "-t", f"{total:.3f}", str(out)]
    encoder = subprocess.Popen(cmd, stdin=subprocess.PIPE)  # noqa: S603
    try:
        assert encoder.stdin is not None  # noqa: S101
        last: tuple[Any, ...] = ()
        pixels = b""
        for i in range(round(total * fps) + 1):
            now = sheet.state(i / fps)
            if now != last:
                sheet.draw(canvas, i / fps)
                raw = surface.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType)
                pixels, last = raw.tobytes(), now
            try:
                encoder.stdin.write(pixels)
            except (BrokenPipeError, OSError):
                break  # ffmpeg đủ thời lượng thì tự đóng
        encoder.stdin.close()
        if encoder.wait(timeout=900) != 0:
            raise RuntimeError("Không ghép được bảng lời thoại")
    finally:
        if encoder.poll() is None:
            encoder.kill()
