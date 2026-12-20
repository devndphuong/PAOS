"""Nhận diện loại sản phẩm trong ảnh bằng CLIP chạy CPU (ADR-0047), hoàn toàn offline.

Chỉ để chọn sẵn loại (áo, quần, váy…) cho người bán; họ vẫn đổi được. Chưa có mô hình thì trả
None, không đoán."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from providers import media_common as mc

# (loại của PAOS, tên hiện cho người bán, mô tả cho CLIP)
LABELS: tuple[tuple[str, str, str], ...] = (
    ("ao", "áo len", "a sweater"),
    ("ao", "áo thun", "a t-shirt"),
    ("ao", "áo sơ mi", "a button-up shirt"),
    ("ao", "áo khoác", "a jacket or coat"),
    ("ao", "áo hoodie", "a hoodie"),
    ("quan", "quần dài", "a pair of trousers or jeans"),
    ("quan", "quần ngắn", "a pair of shorts"),
    ("vay", "váy liền", "a dress"),
    ("vay", "chân váy", "a skirt"),
    ("giay", "giày", "a pair of shoes or sneakers"),
    ("tui", "túi xách", "a handbag or backpack"),
    ("", "sản phẩm khác", "a household object that is not clothing"),
)
_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
_STD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)
_SIDE, _TOKENS, _END = 224, 77, 49407
_loaded: dict[str, tuple[Any, Any]] = {}
# (nhóm, mô tả) cho hai câu hỏi phụ: ảnh người có phải trẻ em không; đồ đang mặc hay trải phẳng
_AGE: tuple[tuple[str, str], ...] = (
    ("young", "a little child"),
    ("young", "a young teenager, a schoolgirl or schoolboy"),
    ("adult", "an adult woman in her twenties or thirties"),
    ("adult", "an adult man in his twenties or thirties"),
    ("none", "clothing or an object with no person"),
)
_WORN: tuple[tuple[str, str], ...] = (
    ("worn", "a photo of a person wearing clothes"),
    ("flat", "a flat lay product photo of clothing on a plain background, no person"),
)
_UNDERAGE = 0.4  # thà từ chối nhầm người trông trẻ còn hơn thay đồ cho trẻ em
_questions: dict[tuple[str, str], Any] = {}


def model_dir() -> Path | None:
    folder = mc.ai_dir() / "weights" / "clip"
    files = ("vision.onnx", "text.onnx", "tokenizer.json")
    return folder if all((folder / f).is_file() for f in files) else None


def _session(path: Path) -> Any:
    import onnxruntime  # noqa: PLC0415

    return onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"])


def _embed_texts(folder: Path, texts: list[str]) -> Any:
    from tokenizers import Tokenizer  # noqa: PLC0415

    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    text = _session(folder / "text.onnx")
    names = [i.name for i in text.get_inputs()]
    rows = []
    for sentence in texts:
        ids = tokenizer.encode(sentence).ids[:_TOKENS]
        feed = {"input_ids": np.array([ids + [_END] * (_TOKENS - len(ids))], np.int64)}
        if "attention_mask" in names:
            mask = [1] * len(ids) + [0] * (_TOKENS - len(ids))
            feed["attention_mask"] = np.array([mask], np.int64)
        rows.append(text.run(["text_embeds"], feed)[0][0])
    vectors = np.stack(rows)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def _load(folder: Path) -> tuple[Any, Any]:
    """(phiên xử lý ảnh, vector mô tả của từng nhãn) — tính một lần cho mỗi tiến trình."""
    key = str(folder)
    if key not in _loaded:
        prompts = [f"a product photo of {prompt}" for _c, _n, prompt in LABELS]
        _loaded[key] = (_session(folder / "vision.onnx"), _embed_texts(folder, prompts))
    return _loaded[key]


def _chances(folder: Path, path: Path, vectors: Any) -> Any:
    vision, _ = _load(folder)
    embed = vision.run(["image_embeds"], {vision.get_inputs()[0].name: _pixels(path)})[0][0]
    embed = embed / np.linalg.norm(embed)
    scores = vectors @ embed * 100
    chance = np.exp(scores - scores.max())
    return chance / chance.sum()


def _ask(path: Path, question: tuple[tuple[str, str], ...], name: str) -> dict[str, float] | None:
    folder = model_dir()
    if folder is None:
        return None
    key = (str(folder), name)
    if key not in _questions:
        _questions[key] = _embed_texts(folder, [f"a photo of {text}" for _g, text in question])
    totals: dict[str, float] = {}
    for (group, _text), value in zip(
        question, _chances(folder, path, _questions[key]), strict=True
    ):
        totals[group] = totals.get(group, 0.0) + float(value)
    return totals


def looks_underage(path: Path) -> bool | None:
    """True khi ảnh có vẻ là người dưới 18; None khi không kiểm được (chưa có mô hình)."""
    found = _ask(path, _AGE, "age")
    return None if found is None else found.get("young", 0.0) > _UNDERAGE


def is_worn(path: Path) -> bool:
    """Ảnh sản phẩm đang được người mặc (không phải trải phẳng)."""
    found = _ask(path, _WORN, "worn")
    return bool(found) and found["worn"] > found["flat"]


def _pixels(path: Path) -> Any:
    from PIL import Image, ImageOps  # noqa: PLC0415

    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
    flat = Image.new("RGB", image.size, (255, 255, 255))
    flat.paste(image, mask=image.split()[3])
    # đệm thành vuông thay vì cắt: ảnh đứng không mất cổ áo hay gấu quần
    side = max(flat.size)
    square = Image.new("RGB", (side, side), (255, 255, 255))
    square.paste(flat, ((side - flat.width) // 2, (side - flat.height) // 2))
    small = np.asarray(square.resize((_SIDE, _SIDE), Image.BICUBIC), np.float32) / 255
    return ((small - _MEAN) / _STD).transpose(2, 0, 1)[None].astype(np.float32)


def classify(path: Path) -> dict[str, Any] | None:
    """{category, name, confidence} hoặc None khi chưa cài mô hình."""
    folder = model_dir()
    if folder is None:
        return None
    chance = _chances(folder, path, _load(folder)[1])
    totals: dict[str, float] = {}
    for (category, _name, _prompt), value in zip(LABELS, chance, strict=True):
        totals[category] = totals.get(category, 0.0) + float(value)
    category = max(totals, key=lambda c: totals[c])
    best = max(
        (i for i, label in enumerate(LABELS) if label[0] == category), key=lambda i: chance[i]
    )
    return {"category": category, "name": LABELS[best][1], "confidence": round(totals[category], 3)}
