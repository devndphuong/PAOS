# ruff: noqa: E501 — bảng dữ liệu
"""Vật được nhắc tới trong lời thoại phải có trong hình (ADR-0059).

"Đây là quyển sách" thì người nói đang cầm sách; "kia là cái gì" thì chỉ vào một vật ở đằng xa, và
người xem thấy vật đó. Mã tra từ điển đồ vật và chữ chỉ chỗ (đây, đó, kia), không nhờ AI đoán: dạy
tiếng mà hình sai là hỏng."""

from __future__ import annotations

import re
from typing import Any, NamedTuple

# trong tay người nói, chỗ người nghe, xa cả hai, chỉ nhắc tới (không có mặt trong cảnh)
NEAR, THERE, FAR, SAID = "near", "there", "far", "said"
PLACES = (NEAR, THERE, FAR, SAID)


class Thing(NamedTuple):
    words: tuple[str, ...]  # cách gọi tiếng Việt, tên hiển thị đứng đầu
    ja: str
    ko: str
    zh: str
    en: str
    big: bool = False  # không cầm được: đứng trên sàn


def _t(words: str, ja: str, ko: str, zh: str, en: str, big: bool = False) -> Thing:
    return Thing(tuple(words.split("/")), ja, ko, zh, en, big)


THINGS: dict[str, Thing] = {
    "book": _t("quyển sách/cuốn sách/sách", "本", "책", "书", "book"),
    "notebook": _t("quyển vở/cuốn vở/tập vở/vở/sổ tay/quyển sổ", "ノート", "공책", "本子", "notebook"),
    "dictionary": _t("quyển từ điển/cuốn từ điển/từ điển", "辞書", "사전", "词典", "dictionary"),
    "dictionary_ja": _t("từ điển tiếng Nhật", "日本語の辞書", "일본어 사전", "日语词典", "Japanese dictionary"),
    "dictionary_en": _t("từ điển tiếng Anh", "英語の辞書", "영어 사전", "英语词典", "English dictionary"),
    "dictionary_vi": _t("từ điển tiếng Việt", "ベトナム語の辞書", "베트남어 사전", "越南语词典", "Vietnamese dictionary"),
    "dictionary_ko": _t("từ điển tiếng Hàn", "韓国語の辞書", "한국어 사전", "韩语词典", "Korean dictionary"),
    "dictionary_zh": _t("từ điển tiếng Trung", "中国語の辞書", "중국어 사전", "汉语词典", "Chinese dictionary"),
    "teacher_desk": _t("bàn của giáo viên/bàn giáo viên/bàn của thầy/bàn của cô", "先生の机", "선생님 책상", "老师的桌子", "teacher's desk", True),
    "desk": _t("cái bàn/bàn học/chiếc bàn/bàn", "机", "책상", "桌子", "desk", True),
    "chair": _t("cái ghế/chiếc ghế/ghế", "椅子", "의자", "椅子", "chair", True),
    "blackboard": _t("bảng đen/cái bảng/tấm bảng", "黒板", "칠판", "黑板", "blackboard", True),
    "bag": _t("cái túi/túi xách/chiếc túi/cái cặp/túi", "かばん", "가방", "包", "bag"),
    "backpack": _t("ba lô/balo/cặp sách", "リュック", "배낭", "书包", "backpack"),
    "pen": _t("cái bút/bút bi/cây bút/bút", "ペン", "펜", "笔", "pen"),
    "pencil": _t("bút chì/cây bút chì", "鉛筆", "연필", "铅笔", "pencil"),
    "eraser": _t("cục tẩy/cái tẩy/gôm", "消しゴム", "지우개", "橡皮", "eraser"),
    "ruler": _t("cái thước/thước kẻ/cây thước", "定規", "자", "尺子", "ruler"),
    "scissors": _t("cái kéo/chiếc kéo", "はさみ", "가위", "剪刀", "scissors"),
    "phone": _t("điện thoại/cái điện thoại", "電話", "전화기", "手机", "phone"),
    "laptop": _t("máy tính xách tay/laptop", "ノートパソコン", "노트북", "笔记本电脑", "laptop"),
    "computer": _t("máy tính/máy vi tính", "パソコン", "컴퓨터", "电脑", "computer", True),
    "watch": _t("đồng hồ đeo tay/đồng hồ", "時計", "시계", "手表", "watch"),
    "clock": _t("đồng hồ báo thức/đồng hồ treo tường", "目覚まし時計", "알람 시계", "闹钟", "clock"),
    "umbrella": _t("cái ô/chiếc ô/cây dù/cái dù/mang ô/cầm ô/che ô/mang dù", "傘", "우산", "雨伞", "umbrella"),
    "key": _t("chìa khóa/chìa khoá", "鍵", "열쇠", "钥匙", "key"),
    "wallet": _t("cái ví/chiếc ví/ví tiền", "財布", "지갑", "钱包", "wallet"),
    "glasses": _t("cái kính/mắt kính/kính mắt/cặp kính", "眼鏡", "안경", "眼镜", "glasses"),
    "hat": _t("cái mũ/chiếc mũ/cái nón/nón", "帽子", "모자", "帽子", "hat"),
    "shirt": _t("cái áo/chiếc áo/áo sơ mi/áo thun", "シャツ", "셔츠", "衬衫", "shirt"),
    "shoes": _t("đôi giày/đôi giầy/giày", "靴", "신발", "鞋", "shoes"),
    "gloves": _t("đôi găng tay/găng tay/đôi găng", "手袋", "장갑", "手套", "gloves"),
    "scarf": _t("khăn quàng/cái khăn/khăn len", "マフラー", "목도리", "围巾", "scarf"),
    "camera": _t("máy ảnh/máy chụp hình", "カメラ", "카메라", "照相机", "camera"),
    "newspaper": _t("tờ báo/báo giấy", "新聞", "신문", "报纸", "newspaper"),
    "letter": _t("lá thư/bức thư/phong bì", "手紙", "편지", "信", "letter"),
    "map": _t("bản đồ/tấm bản đồ", "地図", "지도", "地图", "map"),
    "picture": _t("bức tranh/tấm ảnh/bức ảnh/tấm hình", "絵", "그림", "画", "picture"),
    "money": _t("tiền mặt/tờ tiền", "お金", "돈", "钱", "money"),
    "yen": _t("tiền yên/tờ yên", "お札", "엔화", "日元", "yen"),
    "ticket": _t("tấm vé/cái vé/vé xe/vé máy bay/vé tàu", "切符", "표", "票", "ticket"),
    "gift": _t("món quà/hộp quà/quà", "プレゼント", "선물", "礼物", "gift"),
    "flower": _t("bó hoa/bông hoa/hoa tươi/hoa cúc/hoa hồng", "花", "꽃", "花", "flowers"),
    "cake": _t("bánh kem/bánh sinh nhật/bánh ngọt/cái bánh", "ケーキ", "케이크", "蛋糕", "cake"),
    "bread": _t("bánh mì/ổ bánh mì", "パン", "빵", "面包", "bread"),
    "apple": _t("quả táo/trái táo", "りんご", "사과", "苹果", "apple"),
    "banana": _t("quả chuối/trái chuối", "バナナ", "바나나", "香蕉", "banana"),
    "orange": _t("quả cam/trái cam/quả quýt", "オレンジ", "오렌지", "橙子", "orange"),
    "egg": _t("quả trứng/trứng gà", "卵", "계란", "鸡蛋", "egg"),
    "fish": _t("con cá/món cá", "魚", "생선", "鱼", "fish"),
    "chicken": _t("đùi gà/thịt gà/gà rán", "鶏肉", "치킨", "鸡肉", "chicken"),
    "rice": _t("bát cơm/chén cơm/cơm trắng", "ご飯", "밥", "米饭", "rice"),
    "noodles": _t("bát phở/tô phở/ăn phở/phở/tô mì/bát mì", "フォー", "쌀국수", "米粉", "noodles"),
    "coffee": _t("cà phê/ly cà phê/cốc cà phê/tách cà phê", "コーヒー", "커피", "咖啡", "coffee"),
    "tea": _t("cốc trà/tách trà/uống trà/trà xanh", "お茶", "차", "茶", "tea"),
    "milk": _t("cốc sữa/ly sữa/uống sữa/hộp sữa", "牛乳", "우유", "牛奶", "milk"),
    "water": _t("cốc nước/ly nước/chai nước/uống nước/nước lọc", "水", "물", "水", "water"),
    "chopsticks": _t("đôi đũa/cái đũa", "箸", "젓가락", "筷子", "chopsticks"),
    "ball": _t("quả bóng/trái bóng/đá bóng/bóng đá", "ボール", "공", "球", "ball"),
    "guitar": _t("đàn ghi ta/ghi-ta/guitar/cây đàn", "ギター", "기타", "吉他", "guitar"),
    "medicine": _t("viên thuốc/uống thuốc/hộp thuốc", "薬", "약", "药", "medicine"),
    "dog": _t("con chó/chú chó/con cún", "犬", "개", "狗", "dog", True),
    "cat": _t("con mèo/chú mèo", "猫", "고양이", "猫", "cat", True),
    "bird": _t("con chim/chú chim", "鳥", "새", "鸟", "bird"),
    "tree": _t("cái cây/cây xanh/cây to", "木", "나무", "树", "tree", True),
    "tv": _t("ti vi/tivi/cái ti vi", "テレビ", "텔레비전", "电视", "TV", True),
    "bed": _t("cái giường/chiếc giường/giường ngủ", "ベッド", "침대", "床", "bed", True),
    "door": _t("cánh cửa/cái cửa/cửa ra vào", "ドア", "문", "门", "door", True),
    "lamp": _t("bóng đèn/cái đèn/đèn bàn", "電気", "전등", "灯", "lamp"),
    "car": _t("ô tô/xe hơi/xe ô tô", "車", "자동차", "汽车", "car", True),
    "bicycle": _t("xe đạp", "自転車", "자전거", "自行车", "bicycle", True),
    "motorbike": _t("xe máy/xe gắn máy", "バイク", "오토바이", "摩托车", "motorbike", True),
    "bus": _t("xe buýt/xe bus", "バス", "버스", "公共汽车", "bus", True),
    "train": _t("tàu hỏa/tàu điện/xe lửa", "電車", "기차", "火车", "train", True),
    "plane": _t("máy bay", "飛行機", "비행기", "飞机", "airplane", True),
    "house": _t("ngôi nhà/căn nhà", "家", "집", "房子", "house", True),
    "school": _t("trường học/ngôi trường", "学校", "학교", "学校", "school", True),
    "hospital": _t("bệnh viện", "病院", "병원", "医院", "hospital", True),
}  # fmt: skip
_WORDS = sorted(
    ((w.lower(), key) for key, thing in THINGS.items() for w in thing.words),
    key=lambda x: -len(x[0]),
)
_ASKS = re.compile(r"\b(cái gì|là gì|con gì|quả gì|cây gì|gì (?:đây|đó|kia|thế|vậy))\b")
_POINT = (  # chữ chỉ chỗ; đứng trước thì được xét trước
    (FAR, re.compile(r"\b(kia|kìa|đằng kia|đằng xa|bên kia|ngoài kia)\b")),
    (THERE, re.compile(r"\b(đó|đấy|ấy)\b")),
    (NEAR, re.compile(r"\b(đây|này)\b")),
)
_ECHO = re.compile(r"\b(đúng|phải|của|vâng|không|ừ|ờ|vậy à|cảm ơn|ra vậy|thế à)\b")


def mentioned(text: str) -> str:
    """Vật đầu tiên được gọi tên trong câu; cụm dài thắng cụm ngắn (từ điển tiếng Nhật > từ điển)."""
    low = f" {text.lower()} "
    best: tuple[int, int, str] | None = None
    for word, key in _WORDS:
        found = re.search(rf"(?<!\w){re.escape(word)}(?!\w)", low)
        if found and (best is None or found.start() < best[0] - len(word)):
            best = (found.start(), len(word), key)
    return best[2] if best else ""


def pointed(text: str) -> str:
    """Chữ chỉ chỗ trong câu. "đó", "đấy" cuối câu chỉ là từ đệm nên không tính."""
    low = re.sub(r"\b(?:đó|đấy|đây|này)\s*[.!?…]*\s*$", "", text.lower().strip())
    low = re.sub(r"\b(?:thầy|cô|anh|chị|em|bạn|mày|cậu) (?:ấy|này)\b", "", low)
    first = [(m.start(), place) for place, look in _POINT if (m := look.search(low))]
    return min(first)[1] if first else ""


# chữ chỉ chỗ ở thứ tiếng đích: (gần người nói, gần người nghe, xa cả hai)
_THESE = {
    "ja": (("これ", "それ", "あれ"), ("この", "その", "あの"), ("ここ", "そこ", "あそこ")),
    "ko": (("이것", "그것", "저것"), ("이건", "그건", "저건"), ("이거", "그거", "저거")),
}
# cụm quen có "sono, sore" mà không chỉ vật nào
_FIXED = re.compile(
    r"その(?:通り|とおり|後|あと|まま|時|とき)|それ(?:で|から|に|じゃ|なら|とも)(?!す)"
)


def point_right(original: str, spoken: str, language: str) -> str:
    """Đây, đó, kia phải thành đúng これ, それ, あれ: sai chữ này là dạy sai. Chỉ sửa khi cả câu gốc
    lẫn câu dịch đều có đúng một chữ chỉ chỗ, để không đoán bừa."""
    low = original.lower()
    if language not in _THESE or not (place := pointed(original)):
        return spoken
    if sum(len(look.findall(low)) for _p, look in _POINT) != 1:
        return spoken
    kept = [m.span() for m in _FIXED.finditer(spoken)]
    row = {w: r for r in _THESE[language] for w in r}
    found = [m for m in re.finditer("|".join(sorted(row, key=len, reverse=True)), spoken)
             if not any(a <= m.start() < b for a, b in kept)]  # fmt: skip
    if len(found) != 1:
        return spoken
    word = found[0]
    right = row[word.group()][(NEAR, THERE, FAR).index(place)]
    return spoken[: word.start()] + right + spoken[word.end() :]


def asks(text: str) -> bool:
    return bool(_ASKS.search(text.lower()))


def fill(lines: list[dict[str, Any]]) -> None:
    """Gắn `thing` cho từng lời còn chưa có: vật nào, ở đâu, ai giữ, và có phải lần đầu thấy không."""
    held: dict[str, Any] | None = None  # vật đang được nói tới
    quiet = 0
    for i, line in enumerate(lines):
        text = str(line.get("original") or "")
        if line.get("thing_set"):  # người dùng đã tự chọn ở storyboard
            held = line.get("thing") or None
            continue
        key, place = mentioned(text), pointed(text)
        question = asks(text) and not key
        if question:  # "đây là cái gì?": câu trả lời ngay sau nói đó là gì
            key = next((k for x in lines[i + 1 : i + 3]
                        if (k := mentioned(str(x.get("original") or "")))), "")  # fmt: skip
        thing: dict[str, Any] | None = None
        if key:
            same = bool(held) and held["key"] == key and (not place or held["place"] == place)
            place = place or (held["place"] if held and same else _guess(text, key))
            holder = held["holder"] if held and same else _holder(lines, i, place)
            thing = {"key": key, "place": place, "holder": holder, "ask": question,
                     "new": not same or bool(held and held.get("ask"))}  # fmt: skip
            thing["point"] = place in (THERE, FAR)
            quiet = 0
        elif held and quiet < 2 and _ECHO.search(text.lower()) and len(text.split()) <= 12:  # noqa: PLR2004
            thing = {
                **held,
                "ask": False,
                "new": False,
                "point": False,
            }  # "Vâng, đúng vậy. Là của tôi."
            quiet += 1
        line["thing"] = thing
        held = thing


_IN_HAND = re.compile(r"\b(cầm|tặng|đưa|mang|mua|lấy|cho (?:cậu|bạn|em|anh|chị|cháu|con|bà|ông))\b")


def _guess(text: str, key: str) -> str:
    """Không có chữ chỉ chỗ: đang cầm, tặng, mua thì có trong tay; còn lại chỉ là nhắc tới."""
    return NEAR if _IN_HAND.search(text.lower()) and not THINGS[key].big else SAID


def _holder(lines: list[dict[str, Any]], i: int, place: str) -> str:
    me = str(lines[i]["speaker"])
    if place == NEAR:
        return me
    if place in (FAR, SAID):
        return ""
    others = [
        str(x["speaker"])
        for x in (*lines[i + 1 : i + 3], *reversed(lines[:i]))
        if x["speaker"] != me
    ]
    return others[0] if others else ""


def label(key: str, language: str) -> str:
    thing = THINGS[key]
    return thing.words[0] if language == "vi" else str(getattr(thing, language))


def clean(raw: Any) -> dict[str, Any] | None:
    """Vật người dùng chọn hay lưu từ trước, chỉ nhận những gì vẽ được."""
    if not isinstance(raw, dict):
        return None
    key, picture = str(raw.get("key") or ""), str(raw.get("picture") or "")
    if key not in THINGS and not picture:
        return None
    place = raw.get("place") if raw.get("place") in PLACES else NEAR
    return {
        "key": key if key in THINGS else "", "picture": picture, "place": place,
        "holder": str(raw.get("holder") or ""), "ask": bool(raw.get("ask")),
        "new": raw.get("new") is not False, "point": raw.get("point") is not False, "name": str(raw.get("name") or "")[:40],
    }  # fmt: skip
