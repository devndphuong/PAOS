# ruff: noqa: E501 — bảng dữ liệu
"""Tên người viết bằng chữ của ngôn ngữ video (ADR-0059): Yuki thành ユキ, Tanaka thành 田中, Minh thành ミン.

Máy dịch hay để nguyên chữ Latin. Tên có một cách viết quen dùng nên mã tra bảng; tên Nhật viết
romaji thì đổi theo âm. Tên lạ trả về để nhờ máy dịch, và người dùng luôn sửa được."""

from __future__ import annotations

import re
import unicodedata

NEEDS = ("ja", "ko", "zh")
_COLUMN = {"ja": 0, "ko": 1, "zh": 2}
# tên: (Nhật, Hàn, Trung)
_VIETNAMESE = """
An アン 안 安|Anh アイン 아인 英|Bảo バオ 바오 宝|Bình ビン 빈 平|Chi チー 찌 芝|Cường クオン 끄엉 强|Dung ズン 중 蓉
Dũng ズン 중 勇|Duy ズイ 주이 维|Đạt ダット 닷 达|Đức ドゥック 득 德|Giang ザン 장 江|Hà ハー 하 河|Hải ハイ 하이 海
Hân ハン 헌 欣|Hằng ハン 항 姮|Hạnh ハイン 하인 幸|Hiền ヒエン 히엔 贤|Hiếu ヒエウ 히에우 孝|Hoa ホア 호아 花|Hòa ホア 호아 和
Hoàng ホアン 호앙 煌|Hồng ホン 홍 红|Hùng フン 훙 雄|Hưng フン 흥 兴|Hương フオン 흐엉 香|Huy フイ 후이 辉|Huyền フエン 후옌 玄
Khang カン 캉 康|Khánh カイン 카인 庆|Khoa コア 코아 科|Kiên キエン 끼엔 坚|Lan ラン 란 兰|Lâm ラム 럼 林|Linh リン 린 玲
Loan ロアン 로안 鸾|Long ロン 롱 龙|Ly リー 리 璃|Mai マイ 마이 梅|Minh ミン 민 明|My ミー 미 美|Nam ナム 남 南|Nga ガー 응아 娥
Ngân ガン 응언 银|Ngọc ゴック 응옥 玉|Nhi ニー 니 儿|Nhung ニュン 늉 绒|Phong フォン 퐁 风|Phúc フック 푹 福|Phương フオン 프엉 芳
Quân クアン 꾸언 军|Quang クアン 꽝 光|Quỳnh クイン 꾸인 琼|Sơn ソン 선 山|Tâm タム 떰 心|Tân タン 떤 新|Thanh タイン 타인 青
Thảo タオ 타오 草|Thắng タン 탕 胜|Thịnh ティン 틴 盛|Thu トゥー 투 秋|Thủy トゥイ 투이 水|Tí ティー 띠 小弟|Tiến ティエン 띠엔 进
Toàn トアン 또안 全|Trâm チャム 쩜 簪|Trang チャン 짱 庄|Trí チー 찌 智|Trung チュン 쭝 忠|Tú トゥー 뚜 秀|Tuấn トゥアン 뚜언 俊
Tùng トゥン 뚱 松|Uyên ウエン 우옌 鸳|Vân ヴァン 번 云|Việt ヴィエット 비엣 越|Vy ヴィー 비 薇|Yến イエン 옌 燕|Bin ビン 빈 小斌|Na ナー 나 小娜
"""
_JAPANESE = """
Tanaka 田中 다나카 田中|Sato 佐藤 사토 佐藤|Suzuki 鈴木 스즈키 铃木|Takahashi 高橋 다카하시 高桥|Watanabe 渡辺 와타나베 渡边|Ito 伊藤 이토 伊藤
Yamamoto 山本 야마모토 山本|Nakamura 中村 나카무라 中村|Kobayashi 小林 고바야시 小林|Kato 加藤 가토 加藤|Yoshida 吉田 요시다 吉田
Yamada 山田 야마다 山田|Sasaki 佐々木 사사키 佐佐木|Yamaguchi 山口 야마구치 山口|Matsumoto 松本 마쓰모토 松本|Inoue 井上 이노우에 井上
Kimura 木村 기무라 木村|Hayashi 林 하야시 林|Shimizu 清水 시미즈 清水|Saito 斎藤 사이토 斋藤|Mori 森 모리 森|Ikeda 池田 이케다 池田
Hashimoto 橋本 하시모토 桥本|Ishikawa 石川 이시카와 石川|Ogawa 小川 오가와 小川|Okada 岡田 오카다 冈田|Hasegawa 長谷川 하세가와 长谷川
Fujita 藤田 후지타 藤田|Goto 後藤 고토 后藤|Maeda 前田 마에다 前田|Kondo 近藤 곤도 近藤|Murakami 村上 무라카미 村上|Endo 遠藤 엔도 远藤
Aoki 青木 아오키 青木|Sakamoto 坂本 사카모토 坂本|Ono 小野 오노 小野|Yuki ユキ 유키 由纪|Ken ケン 켄 健|Haruto ハルト 하루토 阳翔
Sakura サクラ 사쿠라 小樱|Hana ハナ 하나 小花|Taro 太郎 다로 太郎|Hanako 花子 하나코 花子|Ichiro 一郎 이치로 一郎|Jiro 次郎 지로 次郎
Kenji ケンジ 겐지 健二|Akira アキラ 아키라 明|Aoi アオイ 아오이 葵|Yui ユイ 유이 结衣|Rin リン 린 凛|Sora ソラ 소라 空|Ren レン 렌 莲
Naomi ナオミ 나오미 直美|Emi エミ 에미 惠美|Mika ミカ 미카 美香|Miki ミキ 미키 美纪|Ayumi アユミ 아유미 步美|Hiroshi ヒロシ 히로시 浩
Takeshi タケシ 다케시 武|Makoto マコト 마코토 诚
"""
_WESTERN = """
John ジョン 존 约翰|Mary メアリー 메리 玛丽|Anna アンナ 안나 安娜|Tom トム 톰 汤姆|Peter ピーター 피터 彼得|David デイビッド 데이비드 大卫
Mike マイク 마이크 迈克|Lisa リサ 리사 丽莎|Emma エマ 엠마 艾玛|Jack ジャック 잭 杰克|Lucy ルーシー 루시 露西|Alice アリス 앨리스 爱丽丝
"""
# không phải tên riêng: để máy dịch lo (Bà, Mẹ, Thầy...)
_CALLED = frozenset(
    "ông bà bố mẹ ba má cha con cháu anh chị em cô chú bác dì cậu mợ thím thầy bé cụ người kể khách "
    "bạn sếp nhân viên giáo viên bác sĩ y tá học sinh sinh viên cậu cô nàng chàng ngoại nội già lão "
    "nhỏ lớn hai ba tư út bán hoa hàng xóm".split()
)
_SOUNDS = {
    "kya": "キャ", "kyu": "キュ", "kyo": "キョ", "sha": "シャ", "shu": "シュ", "sho": "ショ", "cha": "チャ", "chu": "チュ",
    "cho": "チョ", "nya": "ニャ", "nyu": "ニュ", "nyo": "ニョ", "hya": "ヒャ", "hyu": "ヒュ", "hyo": "ヒョ", "mya": "ミャ",
    "myu": "ミュ", "myo": "ミョ", "rya": "リャ", "ryu": "リュ", "ryo": "リョ", "gya": "ギャ", "gyu": "ギュ", "gyo": "ギョ",
    "bya": "ビャ", "byu": "ビュ", "byo": "ビョ", "pya": "ピャ", "pyu": "ピュ", "pyo": "ピョ", "shi": "シ", "chi": "チ", "tsu": "ツ",
    "ja": "ジャ", "ju": "ジュ", "jo": "ジョ", "ji": "ジ", "fu": "フ",
    **{c + v: k for c, row in {
        "": "アイウエオ", "k": "カキクケコ", "s": "サ_スセソ", "t": "タ__テト", "n": "ナニヌネノ", "h": "ハヒ_ヘホ", "m": "マミムメモ",
        "y": "ヤ_ユ_ヨ", "r": "ラリルレロ", "w": "ワ____", "g": "ガギグゲゴ", "z": "ザ_ズゼゾ", "d": "ダ__デド", "b": "バビブベボ",
        "p": "パピプペポ"}.items() for v, k in zip("aiueo", row, strict=True) if k != "_"},
}  # fmt: skip
_LETTER = r"A-Za-zÀ-ỹĐđ"


def _bare(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


def _table() -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[str, ...]]]:
    """(tra đúng chính tả, tra không dấu)."""
    exact: dict[str, tuple[str, ...]] = {}
    loose: dict[str, tuple[str, ...]] = {}
    for block in (_VIETNAMESE, _JAPANESE, _WESTERN):
        for entry in re.split(r"[|\n]", block):
            if entry.strip():
                name, *forms = entry.split()
                exact.setdefault(name.lower(), tuple(forms))
                loose.setdefault(_bare(name), tuple(forms))
    return exact, loose


_EXACT, _LOOSE = _table()


def romaji(name: str) -> str:
    """Tên Nhật viết romaji sang katakana; rỗng nếu không đọc được trọn vẹn theo âm Nhật."""
    left, out = name.lower(), ""
    while left:
        if len(left) > 1 and left[0] == left[1] and left[0] in "kstpcgdbz":
            out, left = out + "ッ", left[1:]
            continue
        size = next((n for n in (3, 2, 1) if left[:n] in _SOUNDS), 0)
        if size:
            out, left = out + _SOUNDS[left[:size]], left[size:]
        elif left[0] == "n":
            out, left = out + "ン", left[1:]
        else:
            return ""
    return out


def spell(word: str, language: str) -> str:
    """Một chữ trong tên, viết bằng chữ của ngôn ngữ đích; rỗng nếu không biết."""
    forms = _EXACT.get(word.lower()) or _LOOSE.get(_bare(word))
    if forms:
        return forms[_COLUMN[language]]
    return romaji(word) if language == "ja" and word.isascii() and len(word) > 2 else ""  # noqa: PLR2004


def table(names: list[str], language: str) -> tuple[dict[str, str], list[str]]:
    """({chữ Latin: chữ bản địa}, những chữ chưa biết cách viết) của các tên nhân vật."""
    known: dict[str, str] = {}
    unknown: list[str] = []
    if language not in NEEDS:
        return known, unknown
    for name in names:
        for word in re.findall(rf"[{_LETTER}]+", name):
            if word.lower() in _CALLED or not word[0].isupper() or word in known:
                continue
            found = spell(word, language)
            if found:
                known[word] = found
            elif word not in unknown:
                unknown.append(word)
    return known, unknown


def apply(text: str, forms: dict[str, str]) -> str:
    """Đổi mọi tên còn chữ Latin trong câu dịch, kể cả khi máy dịch đã bỏ dấu."""
    for name, native in forms.items():
        for look in dict.fromkeys((name, _bare(name).capitalize(), _bare(name).upper())):
            text = re.sub(rf"(?<![{_LETTER}]){re.escape(look)}(?![{_LETTER}])", native, text)
    return text


def leftover(text: str, names: list[str]) -> list[str]:
    """Tên nhân vật vẫn còn viết bằng chữ Latin trong câu dịch."""
    words = [w for n in names for w in re.findall(rf"[{_LETTER}]+", n) if w.lower() not in _CALLED]
    return [w for w in dict.fromkeys(words) if apply(text, {w: "\0"}) != text]


_WOMEN = frozenset(
    "an chi dung hà hân hằng hạnh hiền hoa hồng hương huyền lan linh loan ly mai my nga ngân ngọc nhi "
    "nhung phương quỳnh thảo thu thủy trâm trang uyên vân vy yến na yuki sakura hana hanako aoi yui rin "
    "naomi emi mika miki ayumi mary anna lisa emma lucy alice".split()
)


def gender(name: str) -> str:
    """Giới tính hay gặp của tên; tên lạ hoặc họ (Tanaka) thì rỗng."""
    word = name.rsplit(maxsplit=1)[-1].lower() if name.split() else ""
    if word in _WOMEN:
        return "female"
    return "male" if word in _EXACT and word not in _SURNAMES else ""


_SURNAMES = frozenset(
    entry.split()[0].lower()
    for entry in re.split(r"[|\n]", _JAPANESE.partition("|Yuki")[0])
    if entry.strip()
)


def genders(names: list[str]) -> dict[str, str]:
    """Tên chưa rõ giới (Tanaka) thì lấy giới đang ít người hơn, cho dễ phân biệt."""
    out = {n: gender(n) for n in names}
    for name in names:
        if not out[name]:
            men, women = (list(out.values()).count(x) for x in ("male", "female"))
            out[name] = "male" if men <= women else "female"
    return out
