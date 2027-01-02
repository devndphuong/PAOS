# ruff: noqa: RUF001 — dấu hai chấm của người dùng có nhiều dạng
"""Hiểu một đề bài dán vào màn Hoạt hình kể chuyện rồi tự chọn hình thức, ngôn ngữ, khung hình
(ADR-0080). Bằng luật, không hỏi mô hình, nên trả lời ngay và lần nào cũng như nhau."""

from __future__ import annotations

import re
from typing import Any

from agents.dialogue import parse
from agents.dialogue.language import LANGUAGES, VIETNAMESE, detect
from agents.lesson import reader, talk, troupe

_FORMS = (
    ("debate", r"tranh luận|tranh biện|phản biện|đồng ý hay không"),
    ("news", r"bản tin|tin tức|thời sự|điểm tin"),
    ("comparison", r"so sánh|khác nhau|nên chọn .* hay"),
    ("documentary", r"phim tài liệu|tài liệu về|lịch sử (?:của|về)|tiểu sử"),
    ("product", r"quảng cáo|giới thiệu sản phẩm|bán hàng|ra mắt sản phẩm"),
    ("story", r"kể chuyện|câu chuyện|truyện|cổ tích|ngày xưa|ngày xửa"),
    ("analysis", r"phân tích|đánh giá|vì sao|tại sao"),
    ("concept", r"khái niệm|là gì|nghĩa là|giải thích"),
    ("education", r"bài học|dạy|hướng dẫn|bài giảng|cách (?:làm|nấu|dùng|học)"),
)
_LANGUAGE = {
    "ja": r"tiếng nhật|日本語", "en": r"tiếng anh|english", "ko": r"tiếng hàn|한국어",
    "zh": r"tiếng trung|tiếng hoa|中文",
}  # fmt: skip
# "nói tiếng Nhật", "bằng tiếng Hàn", "dịch sang tiếng Anh": ngôn ngữ của VIDEO, không phải chủ đề
_SPOKEN = r"(?:nói|bằng|lồng|dịch (?:sang|ra)|giọng(?: đọc)?|lời thoại)\s+(?:{})"
_GLOSS = re.compile(r"(?:nghĩa|phụ đề|dịch|chú thích|thêm)[^.\n]{0,24}tiếng anh", re.I)
_FRAMES = (("9:16", r"tik ?tok|reels?|shorts?|dọc|9:16"), ("16:9", r"youtube|ngang|16:9"))
_MINUTES = re.compile(r"(\d{1,3})\s*(phút|giây)", re.I)
_LENGTHS = (30, 60, 120, 180)
_TALE = 120  # dài chừng này từ mà không dặn gì thì coi là một câu chuyện
_SCENE = re.compile(r"^\W*(?:bối cảnh|địa điểm|nơi chốn|khung cảnh)\s*[:：]\s*(.+)$", re.I | re.M)
_LABELS = re.compile(
    r"^(?:bối cảnh|địa điểm|hội thoại|nội dung|chủ đề|mục tiêu|đối tượng|yêu cầu|lưu ý|hình ảnh|"
    r"kịch bản|kết thúc|nhân vật|thời lượng|từ vựng|nền tảng|phong cách|mẫu câu|ngữ pháp|tư liệu)$",
    re.I,
)


def _turns(text: str) -> list[dict[str, Any]]:
    """Lời thoại có ghi tên người nói; nhãn mục và lời dặn không phải lời thoại."""
    rows = []
    for raw in text.splitlines():
        found = parse._NAMED.match(raw.strip())
        if not found or _LABELS.match(found.group(1).strip()):
            continue
        rows += [{**x, "text": x["original"]} for x in parse.dialogue(raw.strip()) if x["speaker"]]
    return rows if len({r["speaker"] for r in rows}) > 1 else []


def _spoken_language(text: str, turns: list[dict[str, Any]]) -> str:
    if turns:
        return detect(" ".join(t["text"] for t in turns))
    low = text.lower()
    found = detect(text)
    asked = [k for k, rule in _LANGUAGE.items() if re.search(_SPOKEN.format(rule), low)]
    asked = [k for k in asked if not (k == "en" and _GLOSS.search(low))]
    return asked[0] if asked else found


def understand(text: str) -> dict[str, Any]:  # noqa: PLR0915 — đọc lần lượt từng ý
    """{text, translation, settings, title, people, scene, said}. `said` kể lại điều máy hiểu."""
    low = text.lower()
    paper = reader.read(text)
    turns = (
        [{"speaker": p["speaker"], "text": p["ja"], "vi": str(p.get("vi") or ""),
          "note": p.get("note") or ""} for p in paper.phrases if p.get("speaker")]
        if paper.talk else _turns(text)
    )  # fmt: skip
    language = _spoken_language(text, turns)
    settings: dict[str, Any] = {"language": language, "style": "puppet"}
    settings["english"] = bool(_GLOSS.search(low)) and language != "en"
    frames = [a for a, rule in _FRAMES if re.search(rule, low)]
    settings["frames"] = frames or ["9:16", "16:9"]
    said: list[str] = []
    scene = _SCENE.search(text)
    title = "" if parse._NAMED.match(paper.title) else paper.title  # dòng đầu đã là lời thoại
    out: dict[str, Any] = {
        "title": title, "scene": scene[1].strip(" .") if scene else paper.scene,
        "text": text.strip(), "translation": "", "people": {},
    }  # fmt: skip
    if turns:
        speakers = list(dict.fromkeys(t["speaker"] for t in turns))
        settings["form"] = "conversation"
        known = [
            t.get("vi")
            or (talk.meaning(t["text"], speakers, paper.vocab)[0] if language == "ja" else "")
            for t in turns
        ]
        native = [f"{t['speaker']}: {t['text']}" for t in turns]
        if language == "vi":
            out["text"] = "\n".join(native)
        elif all(known):
            out["text"] = "\n".join(
                f"{t['speaker']}: {v}" for t, v in zip(turns, known, strict=True)
            )
            out["translation"] = "\n".join(native)
            settings["given"] = True
        else:  # chỉ có lời gốc: giữ nguyên, nghĩa do máy dịch thêm ở bước sau
            out["text"] = "\n".join(native)
            settings["given"] = True
        out["title"] = out["title"] or f"Hội thoại giữa {' và '.join(speakers[:2])}"
        out["people"] = {s: troupe.gender_of(s) for s in speakers}
        for name, person in zip(speakers, troupe.wanted(text), strict=False):
            out["people"][name] = person
        said.append(f"Hội thoại {len(turns)} lời giữa {', '.join(speakers)}, giữ nguyên từng chữ")
    else:
        hits = [(m.start(), k) for k, rule in _FORMS if (m := re.search(rule, low))]
        settings["form"] = (
            min(hits)[1] if hits else ("story" if len(text.split()) > _TALE else "education")
        )
        length = _MINUTES.search(low)
        if length:
            seconds = int(length[1]) * (60 if length[2] == "phút" else 1)
            settings["length"] = min(_LENGTHS, key=lambda x: abs(x - seconds))
        said.append("Viết kịch bản mới từ nội dung này")
    said.append(f"Video nói {LANGUAGES[language].name}")
    if settings["english"]:
        said.append("Có nghĩa tiếng Anh bên dưới")
    if out["scene"]:
        said.append(f"Bối cảnh: {out['scene']}")
    said.append(f"Khung {' và '.join(settings['frames'])}")
    return {**out, "settings": settings, "said": said}


async def gloss(script: dict[str, Any], english: bool, translate: Any, notes: list[str]) -> None:
    """Thêm nghĩa Việt cho lời không có bản Việt, và nghĩa Anh khi người dùng chọn. Lời đã có
    nghĩa do người dùng sửa thì giữ nguyên."""
    language = str(script.get("language") or "vi")
    lines = script["lines"]
    speakers = list(dict.fromkeys(x["speaker"] for x in lines))
    names = talk.katakana_names([x["spoken"] for x in lines], speakers) if language == "ja" else {}
    terms = {"terms": [{"from": k, "to": v} for k, v in names.items()]} if names else {}
    failed = False
    for line in lines:
        text = str(line["spoken"])
        sure = talk.meaning(text, speakers, []) if language == "ja" else ("", "")
        wants = {
            "meaning": language != "vi" and not VIETNAMESE.search(str(line["original"])),
            "english": english and language != "en",
        }
        for (key, wanted), known, target in zip(wants.items(), sure, ("vi", "en"), strict=True):
            if line.get(f"{key}_of") != text:
                line.pop(key, None)  # lời đã đổi thì nghĩa cũ không còn đúng
            if not wanted or line.get(key):
                continue
            try:
                made = known or await translate(
                    {"text": text, "source": language, "target": target, **terms}
                )
            except Exception:
                failed = True
                continue
            line[key] = str(made).strip()
            line[f"{key}_of"] = text
    if failed:
        notes.append("Chưa thêm được nghĩa cho một số lời: máy chưa cài bộ dịch hoặc đang bận")
