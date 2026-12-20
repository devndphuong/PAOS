# ruff: noqa: PLR2004, E501 — đây là kho lời thoại: mỗi dòng là một câu đọc, để liền cho dễ sửa
"""Kịch bản "phim bán hàng" 2-3 phút (ADR-0045): 12 mẫu, không dùng LLM.

Chỉ nói những gì người bán đã điền (tên, giá, chất liệu, size…) hoặc nhận xét chung về hình ảnh —
không bịa đánh giá khách, không bịa số lượng tồn. Tiểu phẩm (chat, tòa án, hoa văn biết nói) được
ghi nhãn "Tiểu phẩm" trên hình."""

from __future__ import annotations

import random
from typing import Any

TEMPLATES: dict[str, tuple[str, str]] = {
    "alive": ("Hoa văn sống dậy", "Các hình trên áo tự giới thiệu và tranh nhau"),
    "court": ("Tòa án thời trang", "Món đồ bị kiện vì đẹp quá mức"),
    "detective": ("Hồ sơ trinh thám", "Lần theo manh mối để tìm món đồ bí ẩn"),
    "guess": ("Đoán giá", "Ba vòng đoán có đồng hồ đếm ngược"),
    "game": ("Trang bị trong game", "Món đồ là vật phẩm, nâng cấp qua các màn"),
    "chat": ("Chat hai người bạn", "Tiểu phẩm tin nhắn: tối nay mặc gì?"),
    "versus": ("Đấu loại phối đồ", "Các cách mặc đấu nhau, người xem bình chọn"),
    "micro": ("Soi kính hiển vi", "Phóng sát chất liệu và họa tiết"),
    "eras": ("Cỗ máy thời gian", "Một món đồ qua phong cách nhiều thời"),
    "news": ("Bản tin khẩn", "Trường quay đưa tin về bộ sưu tập"),
    "week": ("7 ngày một món đồ", "Lịch phối đồ cả tuần"),
    "qa": ("Trả lời khách", "Đọc câu hỏi thật của khách và trả lời"),
}

SHOTS: tuple[tuple[str, str], ...] = (
    ("turn", "Đứng toàn thân, xoay một vòng chậm"),
    ("walk", "Bước thẳng về phía máy"),
    ("side", "Đi ngang qua khung hình"),
    ("collar", "Cận cổ áo / phần trên"),
    ("print", "Cận họa tiết / chất liệu"),
    ("sleeve", "Cận tay áo / gấu"),
    ("wear", "Mặc vào và chỉnh lại"),
    ("smile", "Nhìn máy và cười"),
    ("sit", "Ngồi, chống tay"),
    ("street", "Đi ngoài đường hoặc quán cà phê"),
    ("back", "Quay lưng, ngoái nhìn"),
    ("pose", "Tạo dáng tự do"),
)


def _info(raw: dict[str, Any]) -> dict[str, str]:
    keys = ("name", "brand", "price", "sale", "sizes", "material", "cta", "shipping")
    info = {k: " ".join(str(raw.get(k) or "").split())[:120] for k in keys}
    info["name"] = info["name"] or "món đồ mới"
    info["cta"] = info["cta"] or "Nhắn tin để đặt"
    return info


class _Script:
    def __init__(self, info: dict[str, str], seed: int) -> None:
        self.info, self.segments, self.rng = info, [], random.Random(seed)  # noqa: S311

    def add(
        self,
        kind: str,
        line: str,
        head: str = "",
        media: str = "auto",
        voice: str = "host",
        short: tuple[int, ...] = (),
        **data: Any,
    ) -> None:
        self.segments.append(
            {
                "kind": kind,
                "line": " ".join(line.split()),
                "head": head,
                "media": media,
                "voice": voice,
                "short": list(short),
                "data": data,
            }
        )

    def pick(self, *options: str) -> str:
        return self.rng.choice(options)


# --- đoạn dùng chung -----------------------------------------------------------------------------
def _tour(s: _Script) -> None:
    """Người mẫu mặc và hoạt động: mỗi câu gắn với một góc quay.

    `alt` = (tiêu đề, lời) dùng khi CHƯA có đoạn quay cho ô đó: chỉ nói về món đồ, không giả vờ
    đang có người mặc."""
    name = s.info["name"]
    s.add(
        "chapter",
        "Giờ xem nó lên người thật trông thế nào. Đừng lướt, góc cuối mới là góc đáng xem nhất.",
        "LÊN NGƯỜI THẬT",
        media="clip:turn",
        alt=[
            "NGẮM TỪNG GÓC",
            "Giờ mình ngắm kỹ từng góc. Đừng lướt, phần cuối mới là phần đáng xem nhất.",
        ],
    )
    steps = [
        (
            "turn",
            "Xoay 360",
            f"Đầu tiên là toàn cảnh. Xoay một vòng để bạn thấy {name} từ mọi phía.",
            "Toàn cảnh",
            f"Đầu tiên là toàn cảnh. Đây là {name}, nhìn trọn từ cổ đến gấu.",
            (1,),
        ),
        (
            "walk",
            "Khi bước đi",
            "Bước đi mới là lúc biết form áo có đẹp không. Để ý phần vai và phần thân khi chuyển động.",
            "Dáng áo",
            "Form áo nằm ở phần vai và thân. Nhìn đường dáng này để biết nó hợp kiểu người nào.",
            (2,),
        ),
        (
            "side",
            "Góc nghiêng",
            "Nhìn từ bên hông, dáng áo rủ tự nhiên, không bị cứng.",
            "Phom tổng thể",
            "Tổng thể cân đối: phần thân gọn, tay dài vừa phải, dễ phối với đồ sẵn có.",
            (),
        ),
        (
            "wear",
            "Mặc trong vài giây",
            "Mặc vào cũng là một khoảnh khắc. Kéo nhẹ, chỉnh cổ, xong là ra đường được.",
            "Dễ mặc",
            "Kiểu áo chui đầu, mặc nhanh, không phải suy nghĩ nhiều vào buổi sáng.",
            (),
        ),
        (
            "smile",
            "Cười lên nào",
            "Đồ đẹp nhất khi người mặc thấy vui. Nhìn nụ cười này là hiểu.",
            "Điểm vui",
            "Điểm vui nhất của chiếc này là họa tiết: nhìn vào dễ bật cười.",
            (),
        ),
        (
            "sit",
            "Ngồi vẫn đẹp",
            "Ngồi xuống vẫn gọn gàng. Đi làm, đi học, đi cà phê đều ổn.",
            "Đi đâu cũng được",
            "Đi học, đi cà phê hay đi chơi cuối tuần, một chiếc thế này đều dùng được.",
            (),
        ),
        (
            "street",
            "Ngoài phố",
            "Ra ngoài trời, màu áo lên khác hẳn. Đây là lúc nó nổi bật nhất giữa đám đông.",
            "Nổi bật",
            "Nền áo tối làm các mảng màu bật lên, đứng giữa đám đông vẫn nhận ra ngay.",
            (3,),
        ),
        (
            "back",
            "Phía sau",
            "Đừng quên phía sau, vì người ta nhìn bạn từ phía sau nhiều hơn bạn nghĩ.",
            "Muốn xem thêm?",
            "Bạn muốn xem mặt sau hay ảnh mặc thử? Nhắn tin, mình gửi ngay.",
            (),
        ),
    ]
    for shot, head, line, alt_head, alt_line, short in steps:
        s.add("model", line, head, f"clip:{shot}", short=short, alt=[alt_head, alt_line])


def _details(s: _Script) -> None:
    s.add(
        "chapter",
        "Nhưng đẹp từ xa chưa đủ. Mình phóng sát vào xem có chịu được không.",
        "SOI CẬN CẢNH",
    )
    s.add(
        "detail",
        "Phần cổ và vai. Đây là chỗ quyết định áo mặc lên có gọn hay không.",
        "Cổ & vai",
        "clip:collar",
        region=[0.5, 0.2],
        zoom=2.6,
    )
    s.add(
        "detail",
        "Đây là phần làm nên cá tính: nhìn gần mới thấy hết từng chi tiết.",
        "Họa tiết",
        "clip:print",
        region=[0.5, 0.52],
        zoom=3.0,
        short=(2,),
    )
    s.add(
        "detail",
        "Tay áo và gấu áo. Những chỗ nhỏ thế này bạn hãy xem kỹ trước khi mua bất cứ chiếc áo nào.",
        "Tay & gấu",
        "clip:sleeve",
        region=[0.2, 0.75],
        zoom=2.8,
    )


def _facts(s: _Script) -> None:
    info = s.info
    if info["material"]:
        s.add(
            "stats",
            f"Chất liệu của {info['name']} là {info['material']}.",
            "Chất liệu",
            stats=[["Chất liệu", info["material"]]],
        )
    s.add(
        "palette",
        "Bảng màu này lấy từ chính chiếc áo. Chọn một màu trong đó cho quần hoặc giày là phối không bao giờ lệch.",
        "Phối màu",
    )
    if info["sizes"]:
        s.add(
            "stats",
            f"Đang có các size: {info['sizes']}. Không chắc mặc size nào, cứ gửi chiều cao và cân nặng để được tư vấn.",
            "Chọn size",
            stats=[["Size", info["sizes"]]],
        )


def _recap(s: _Script) -> None:
    sizes = s.info["sizes"]
    s.add(
        "palette",
        "Mẹo giữ đồ có họa tiết: lộn trái khi giặt, giặt nhẹ tay và phơi chỗ râm mát.",
        "Giữ áo lâu mới",
    )
    extra = f" Size {sizes}." if sizes else ""
    s.add(
        "hook",
        f"Tóm lại ba điểm: họa tiết khác biệt, dễ phối quần trơn, mặc được nhiều dịp.{extra}",
        "TÓM LẠI",
        "photo:0",
        short=(1, 2),
    )


def _outro(s: _Script) -> None:
    info = s.info
    price = info["sale"] or info["price"]
    if info["sale"] and info["price"]:
        line = f"Giá gốc {info['price']}, giờ còn {info['sale']}."
    elif price:
        line = f"Giá của nó là {price}."
    else:
        line = "Muốn biết giá, bình luận chữ giá bên dưới nhé."
    s.add("offer", f"{line} {info['shipping']}".strip(), "CHỐT NHANH", "photo:0", short=(1, 2, 3))
    s.add(
        "offer",
        f"{info['cta']}. Bình luận size bạn mặc, mình tư vấn ngay.",
        info["cta"],
        "clip:smile",
        short=(1, 2, 3),
    )
    s.add(
        "model",
        "Và đừng quên cho mình biết: bạn sẽ mặc nó đi đâu đầu tiên?",
        "Bạn mặc đi đâu?",
        "clip:pose",
    )


# --- phần riêng của từng mẫu ---------------------------------------------------------------------
def _alive(s: _Script) -> None:
    name = s.info["name"]
    s.add(
        "hook",
        "Khoan đã. Cái áo này vừa động đậy. Bạn có thấy không?",
        "CÁI ÁO BIẾT NÓI?",
        "photo:0",
        short=(1, 2, 3),
    )
    s.add(
        "alive",
        "Chào! Tụi này sống trên chiếc áo này lâu rồi mà chẳng ai hỏi thăm cả.",
        voice="kid",
        speaker=0,
        short=(1,),
    )
    s.add(
        "alive",
        "Nó nói nhiều lắm, đừng nghe. Tớ mới là nhân vật chính của chiếc áo.",
        voice="deep",
        speaker=1,
        short=(1,),
    )
    s.add(
        "alive",
        "Nhân vật chính gì chứ? Người ta nhìn thấy tớ đầu tiên đấy nhé.",
        voice="kid",
        speaker=2,
    )
    s.add(
        "alive",
        "Thôi đừng cãi nhau. Cứ để người xem chọn: bình luận xem thích đứa nào nhất.",
        voice="old",
        speaker=3,
    )
    s.add(
        "hook", f"Được rồi, bốn đứa tạm hòa. Cả bọn cùng khoe {name} nhé.", "ĐÌNH CHIẾN", "photo:0"
    )
    s.add(
        "alive",
        "Phần của tớ là làm cho chiếc áo không bị nhàm. Một mảng màu thôi là đủ khác người.",
        voice="kid",
        speaker=0,
    )
    s.add(
        "alive",
        "Còn tớ lo phần cá tính. Mặc vào là có chuyện để người ta hỏi.",
        voice="deep",
        speaker=1,
    )


def _court(s: _Script) -> None:
    name = s.info["name"]
    s.add(
        "hook",
        "Phiên tòa hôm nay rất đặc biệt: một chiếc áo bị kiện.",
        "BỊ KIỆN!",
        "photo:0",
        short=(1, 2, 3),
    )
    s.add(
        "court",
        f"Bị cáo {name}, bị cáo buộc khiến người mặc bị nhìn quá nhiều.",
        "BỊ CÁO",
        voice="deep",
        role="Chủ tọa",
        short=(1,),
    )
    s.add(
        "court",
        "Thưa tòa, tôi đi ngoài đường và đã phải ngoái lại hai lần.",
        "NGUYÊN ĐƠN",
        voice="old",
        role="Người đi đường",
    )
    s.add(
        "court",
        "Vật chứng số một: mảng họa tiết này. Nhìn là không rời mắt được.",
        "VẬT CHỨNG 1",
        role="Công tố",
        patch=0,
        short=(2,),
    )
    s.add(
        "court",
        "Vật chứng số hai: thêm một chi tiết nữa, giấu cũng không giấu nổi.",
        "VẬT CHỨNG 2",
        role="Công tố",
        patch=1,
    )
    s.add(
        "court",
        "Thưa tòa, thân chủ tôi chỉ mặc đúng việc của một chiếc áo: làm người ta tự tin.",
        "BÀO CHỮA",
        voice="kid",
        role="Luật sư",
    )
    s.add(
        "court",
        "Tòa tuyên: có tội. Tội làm tủ đồ của người khác trở nên nhạt nhẽo.",
        "PHÁN QUYẾT",
        voice="deep",
        role="Chủ tọa",
        stamp="CÓ TỘI",
        short=(1, 2, 3),
    )
    s.add(
        "court",
        "Hình phạt: phải được mặc ra ngoài ít nhất một lần mỗi tuần.",
        "HÌNH PHẠT",
        voice="deep",
        role="Chủ tọa",
        stamp="THI HÀNH",
    )


def _detective(s: _Script) -> None:
    s.add(
        "hook",
        "Có một món đồ biến mất khỏi mọi tủ đồ. Bạn đoán ra nó trước khi video kết thúc không?",
        "HỒ SƠ MẬT",
        "photo:0",
        short=(1, 2, 3),
    )
    s.add(
        "board",
        "Manh mối đầu tiên được tìm thấy: một mảng màu lạ.",
        "MANH MỐI 1",
        clues=1,
        short=(1,),
    )
    s.add(
        "board",
        "Manh mối thứ hai nối với manh mối đầu. Có vẻ chúng cùng một nguồn.",
        "MANH MỐI 2",
        clues=2,
    )
    s.add(
        "board",
        "Manh mối thứ ba: nhân chứng nói thấy nó treo trên một chiếc móc trắng.",
        "MANH MỐI 3",
        clues=3,
        short=(2,),
    )
    s.add(
        "quiz",
        "Theo bạn, đó là món gì? Bạn có năm giây để đoán.",
        "NGHI PHẠM LÀ AI?",
        options=["Áo mặc trên", "Quần", "Túi xách"],
        answer=0,
    )
    s.add(
        "board",
        "Manh mối cuối cùng đã khớp. Sợi chỉ đỏ dẫn thẳng tới thủ phạm.",
        "KHỚP NỐI",
        clues=4,
    )
    s.add(
        "hook",
        f"Phá án. Thủ phạm chính là {s.info['name']}.",
        "ĐÃ TÌM THẤY",
        "photo:0",
        short=(1, 2, 3),
    )


def price_options(price: str) -> list[str]:
    """Giá thật kèm hai phương án gây nhiễu (rẻ hơn, đắt hơn) cho trò đoán giá."""
    digits = "".join(ch for ch in price if ch.isdigit())
    if len(digits) < 4:
        return [price, "Rẻ hơn thế", "Đắt hơn thế"]
    value = int(digits)
    return [price] + [
        f"{round(value * factor / 1000) * 1000:,}đ".replace(",", ".") for factor in (0.6, 1.6)
    ]


def _guess(s: _Script) -> None:
    info = s.info
    price = info["sale"] or info["price"]
    s.add(
        "hook",
        "Trò chơi ba vòng. Đoán đúng hết, bạn là chuyên gia săn đồ.",
        "ĐOÁN ĐI!",
        "photo:0",
        short=(1, 2, 3),
    )
    s.add(
        "quiz",
        "Vòng một: chi tiết vừa rồi nằm trên loại đồ nào?",
        "VÒNG 1",
        "photo:0",
        options=["Áo", "Quần", "Khăn"],
        answer=0,
        short=(1,),
    )
    s.add(
        "quiz",
        "Vòng hai: chiếc này hợp đi đâu nhất?",
        "VÒNG 2",
        options=["Đi chơi", "Đi làm", "Cả hai"],
        answer=2,
        short=(2,),
    )
    s.add("hook", "Giờ mới là câu khó. Xem thật kỹ rồi đoán giá nhé.", "VÒNG CUỐI", "photo:0")
    _details(s)
    if price:
        options = price_options(price)
        s.rng.shuffle(options)
        s.add(
            "quiz",
            "Theo bạn giá bao nhiêu? Năm giây bắt đầu.",
            "GIÁ LÀ?",
            options=options,
            answer=options.index(price),
            short=(1, 2, 3),
        )
    else:
        s.add(
            "quiz",
            "Theo bạn giá bao nhiêu? Ghi con số bạn đoán vào bình luận.",
            "GIÁ LÀ?",
            options=["Dưới 300k", "300k đến 600k", "Trên 600k"],
            answer=-1,
            short=(1,),
        )


def _game(s: _Script) -> None:
    name = s.info["name"]
    s.add(
        "hook",
        "Bạn vừa nhặt được một vật phẩm hiếm. Bấm mở.",
        "VẬT PHẨM MỚI",
        "photo:0",
        short=(1, 2, 3),
    )
    s.add(
        "stats",
        f"Tên vật phẩm: {name}. Loại: trang bị mặc ngoài. Độ hiếm: cao.",
        "THÔNG TIN",
        stats=[["Ngầu", 92], ["Dễ phối", 85], ["Nổi bật", 95]],
        level=1,
        short=(1,),
    )
    s.add(
        "stats",
        "Cấp một: mặc đi học đã đủ khiến cả lớp quay lại nhìn.",
        "CẤP 1",
        stats=[["Tự tin", 40]],
        level=1,
    )
    s.add(
        "stats",
        "Cấp hai: thêm quần đơn giản, chỉ số ngầu tăng vọt.",
        "CẤP 2",
        stats=[["Tự tin", 68]],
        level=2,
        short=(2,),
    )
    s.add(
        "stats",
        "Cấp ba: thêm giày sạch và một chiếc túi nhỏ, mở khóa phong cách đường phố.",
        "CẤP 3",
        stats=[["Tự tin", 88]],
        level=3,
    )
    s.add(
        "stats",
        "Cấp tối đa: mặc nó cùng nụ cười. Không món đồ nào tăng chỉ số mạnh hơn.",
        "MAX LEVEL",
        stats=[["Tự tin", 100]],
        level=99,
        short=(3,),
    )
    s.add(
        "alive", "Phần thưởng ẩn: linh vật trên áo xin chào người chơi mới.", voice="kid", speaker=0
    )


def _chat(s: _Script) -> None:
    name = s.info["name"]
    turns = [
        (0, "Cứu mình, tối nay đi chơi mà không biết mặc gì."),
        (1, f"Thử {name} mình mới thấy chưa?"),
        (0, "Cái có mấy hình ngộ ngộ đó hả? Có trẻ con quá không?"),
        (1, "Mặc với quần tối màu thì nhìn cá tính, không trẻ con đâu."),
        (0, "Nhưng mình ngại nổi quá."),
        (1, "Nổi vừa đủ. Người ta nhớ bạn chứ không chê bạn."),
        (0, "Được rồi, gửi mình xem cận cảnh đi."),
        (1, "Đây, soi đi rồi quyết."),
    ]
    s.add(
        "hook",
        "Đọc trộm một đoạn tin nhắn lúc chín giờ tối.",
        "9 GIỜ TỐI",
        "photo:0",
        short=(1, 2, 3),
    )
    shown: list[list[Any]] = []
    for i, (who, text) in enumerate(turns):
        shown.append([who, text])
        s.add(
            "chat",
            text,
            voice="kid" if who == 0 else "host",
            messages=[list(m) for m in shown],
            short=(1,) if i < 4 else (),
        )


def _versus(s: _Script) -> None:
    s.add(
        "hook",
        "Một món đồ, nhiều cách mặc. Chỉ một cách được làm quán quân, và bạn là người chọn.",
        "ĐẤU LOẠI",
        "photo:0",
        short=(1, 2, 3),
    )
    rounds = [
        (
            "Quần jean xanh",
            "Quần đen",
            "Bán kết một. Quần jean xanh trẻ trung, quần đen gọn gàng. Bạn chọn bên nào?",
        ),
        (
            "Giày thể thao",
            "Giày da",
            "Bán kết hai. Giày thể thao năng động hay giày da chững chạc?",
        ),
        (
            "Mặc một mình",
            "Khoác thêm áo",
            "Vòng tiếp theo. Mặc một mình cho rõ họa tiết, hay khoác thêm một lớp?",
        ),
        ("Đi ban ngày", "Đi buổi tối", "Trận cuối. Nó hợp nắng ban ngày hay đèn phố buổi tối?"),
    ]
    for i, (a, b, line) in enumerate(rounds):
        s.add(
            "versus",
            line,
            f"TRẬN {i + 1}",
            a=a,
            b=b,
            short=(1,) if i == 0 else (2,) if i == 1 else (),
        )
    s.add(
        "hook",
        "Bình luận bốn lựa chọn của bạn, ví dụ A B A B. Đội hình nào nhiều người chọn nhất sẽ lên video sau.",
        "BÌNH CHỌN",
        "photo:0",
        short=(1, 2),
    )


def _micro(s: _Script) -> None:
    s.add(
        "hook",
        "Ảnh bán hàng nào cũng đẹp khi nhìn xa. Còn phóng to gấp ba lần thì sao?",
        "PHÓNG TO 3 LẦN",
        "photo:0",
        short=(1, 2, 3),
    )
    spots = [
        ([0.5, 0.12], "Bắt đầu từ cổ áo, nơi dễ lộ đường may nhất."),
        ([0.3, 0.38], "Kéo sang ngực trái. Xem độ rõ của từng mảng màu."),
        ([0.68, 0.42], "Sang ngực phải. Đường nét vẫn gọn."),
        ([0.5, 0.62], "Giữa thân áo, chỗ hay ma sát nhất khi mặc."),
        ([0.14, 0.6], "Khuỷu tay, nơi hay bị giãn. Hãy để ý phần này."),
        ([0.84, 0.66], "Sang tay còn lại, so hai bên xem có đều nhau không."),
        ([0.5, 0.36], "Chính giữa ngực, điểm người đối diện nhìn vào đầu tiên."),
        ([0.5, 0.92], "Cuối cùng là gấu áo. Bo gấu gọn thì dáng mới đẹp."),
    ]
    for i, (region, line) in enumerate(spots):
        s.add(
            "detail",
            line,
            f"ĐIỂM SOI {i + 1}",
            "photo:0",
            region=region,
            zoom=3.2,
            short=(1,) if i == 1 else (2,) if i == 3 else (),
        )


def _eras(s: _Script) -> None:
    s.add(
        "hook",
        "Nếu chiếc áo này ra đời bốn mươi năm trước thì sao? Lên máy thời gian.",
        "DU HÀNH",
        "photo:0",
        short=(1, 2, 3),
    )
    eras = [
        ("80s", "Năm một chín tám mươi. Băng từ, đèn neon, và một chiếc áo đi trước thời đại."),
        ("film", "Thời máy ảnh phim. Màu ấm, hạt nhiễu, nhìn đâu cũng thấy hoài niệm."),
        ("y2k", "Đầu những năm hai nghìn. Càng nhiều màu càng chất."),
        ("mono", "Đen trắng tối giản. Bỏ hết màu đi, dáng áo vẫn đứng được."),
        (
            "future",
            "Năm hai nghìn không trăm năm mươi. Áo vẫn là áo, chỉ có thế giới xung quanh khác.",
        ),
    ]
    for i, (era, line) in enumerate(eras):
        s.add(
            "eras",
            line,
            era.upper(),
            "clip:pose" if i % 2 else "photo:0",
            era=era,
            short=(1,) if i == 0 else (2,) if i == 2 else (),
        )
    s.add(
        "hook",
        "Bạn thích phiên bản thời nào nhất? Ghi xuống dưới.",
        "CHỌN THỜI ĐẠI",
        "photo:0",
        short=(3,),
    )


def _news(s: _Script) -> None:
    info = s.info
    brand = info["brand"] or "cửa hàng"
    s.add(
        "hook",
        "Chúng tôi xin cắt ngang chương trình với một tin khẩn về tủ đồ của bạn.",
        "TIN KHẨN",
        "photo:0",
        short=(1, 2, 3),
    )
    s.add(
        "news",
        f"{brand} vừa ra mắt {info['name']}. Phóng viên đang có mặt tại hiện trường.",
        "VỪA RA MẮT",
        "clip:walk",
        short=(1,),
    )
    s.add(
        "news",
        "Theo quan sát, họa tiết đang thu hút mọi ánh nhìn trong bán kính vài mét.",
        "HIỆN TRƯỜNG",
        "clip:street",
    )
    s.add(
        "news",
        "Chuyên gia tủ đồ khuyên: phối cùng quần trơn để họa tiết làm ngôi sao.",
        "CHUYÊN GIA",
        "clip:smile",
        short=(2,),
    )
    s.add(
        "news",
        "Dự báo thời trang: tối nay se lạnh, khả năng cao bạn cần một chiếc áo như thế.",
        "DỰ BÁO",
        "clip:sit",
    )
    s.add(
        "news",
        "Tin nhanh bên lề: chiếc móc treo cho biết nó rất buồn mỗi khi áo được mang đi.",
        "BÊN LỀ",
        "photo:0",
        voice="kid",
        short=(3,),
    )


def _week(s: _Script) -> None:
    s.add(
        "hook",
        "Một chiếc áo, bảy ngày, bảy bộ khác nhau. Lưu lại để sáng mai khỏi đứng trước tủ.",
        "7 NGÀY",
        "photo:0",
        short=(1, 2, 3),
    )
    days = [
        ("THỨ HAI", "clip:walk", "Thứ hai đầu tuần: quần kaki và giày trắng, gọn gàng đi làm."),
        ("THỨ BA", "clip:sit", "Thứ ba: quần jean xanh, thoải mái ngồi học cả ngày."),
        ("THỨ TƯ", "clip:side", "Thứ tư giữa tuần: quần đen để họa tiết nổi lên."),
        ("THỨ NĂM", "clip:turn", "Thứ năm: khoác thêm áo ngoài, để lộ phần ngực áo."),
        ("THỨ SÁU", "clip:street", "Thứ sáu đi chơi: thêm một chiếc túi chéo là đủ."),
        ("THỨ BẢY", "clip:pose", "Thứ bảy dạo phố: quần rộng, phong cách đường phố."),
        (
            "CHỦ NHẬT",
            "clip:smile",
            "Chủ nhật ở nhà vẫn mặc được, vì thoải mái cũng là một phong cách.",
        ),
    ]
    for i, (day, media, line) in enumerate(days):
        s.add("calendar", line, day, media, day=i, short=(1,) if i == 0 else (2,) if i == 4 else ())


def _qa(s: _Script, comments: list[tuple[str, str]]) -> None:
    info = s.info
    if not comments:  # không bịa khách: đây là câu hỏi thường gặp, ghi rõ là câu hỏi mẫu
        answers = [
            (
                "Áo này có kén người mặc không?",
                "Cứ gửi chiều cao và cân nặng, mình tư vấn size sát nhất cho bạn.",
            ),
            ("Phối với quần gì?", "Quần trơn màu tối là an toàn nhất, vì họa tiết đã đủ nổi."),
            (
                "Có những size nào?",
                f"Hiện có: {info['sizes']}."
                if info["sizes"]
                else "Bạn nhắn tin để được báo size còn hàng.",
            ),
            ("Mua thế nào?", f"{info['cta']}. {info['shipping']}"),
        ]
        label = "Câu hỏi thường gặp"
    else:
        answers, label = comments[:8], "Bình luận của khách"
    s.add(
        "hook",
        "Bạn hỏi, mình trả lời thẳng. Không vòng vo.",
        "HỎI THẬT ĐÁP THẬT",
        "photo:0",
        short=(1, 2, 3),
    )
    for i, (question, answer) in enumerate(answers):
        s.add(
            "comment",
            answer,
            label,
            question=question,
            short=(1,) if i == 0 else (2,) if i == 1 else (),
        )


def fit_to_footage(
    segments: list[dict[str, Any]], shots: set[str], has_person_photo: bool
) -> list[dict[str, Any]]:
    """Ô quay còn trống thì đổi sang lời và tiêu đề không nhắc tới người đang mặc."""
    out = []
    for segment in segments:
        data = segment.get("data") or {}
        kind, _, shot = str(segment.get("media") or "").partition(":")
        if data.get("alt") and kind == "clip" and shot not in shots and not has_person_photo:
            head, line = data["alt"]
            out.append({**segment, "head": head, "line": line})
        else:
            out.append(segment)
    return out


def build(
    template: str,
    raw_info: dict[str, Any],
    comments: list[tuple[str, str]] | None = None,
    seed: int = 1,
) -> list[dict[str, Any]]:
    """Danh sách đoạn phim theo mẫu. Cùng đầu vào + seed cho cùng kết quả."""
    name = template if template in TEMPLATES else "alive"
    s = _Script(_info(raw_info), seed)
    if name == "qa":
        _qa(s, comments or [])
    else:
        {
            "alive": _alive,
            "court": _court,
            "detective": _detective,
            "guess": _guess,
            "game": _game,
            "chat": _chat,
            "versus": _versus,
            "micro": _micro,
            "eras": _eras,
            "news": _news,
            "week": _week,
        }[name](s)
    _tour(s)
    if name not in ("guess", "micro"):  # hai mẫu này đã soi cận cảnh ở phần riêng
        _details(s)
    _facts(s)
    _recap(s)
    _outro(s)
    return s.segments
