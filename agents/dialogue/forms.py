# ruff: noqa: E501 — bảng dữ liệu, mỗi vai và mỗi luật một dòng cho dễ đọc
"""Mười hình thức nội dung, mỗi hình thức có mạch kịch bản, dàn vai và cách kể riêng (ADR-0053).

Thêm hình thức mới chỉ là thêm một mục ở đây: đề bài, khuôn trả lời, phần kiểm mạch, giọng đọc và
cách quay đều đọc từ bảng này."""

from __future__ import annotations

from typing import NamedTuple


class Role(NamedTuple):
    key: str
    name: str  # tên mặc định tiếng Việt khi máy viết không đặt tên
    duty: str
    offscreen: bool = False  # chỉ nghe tiếng, không lên hình


class Form(NamedTuple):
    name: str
    about: str  # câu giải thích cho người dùng
    beats: tuple[tuple[str, str], ...]  # (mã, việc phải làm ở phần đó) theo đúng thứ tự
    roles: tuple[Role, ...]
    craft: str  # luật viết riêng
    theme: str = "daily"
    rate: float = 1.0  # tốc độ đọc
    warmth: float = 1.0  # độ biểu cảm của giọng
    gap: float = 1.0  # quãng nghỉ giữa các lời
    energy: float = 1.0  # độ mạnh của cử chỉ
    cards: tuple[str, ...] = ()  # loại bảng minh họa được dùng
    facts_only: bool = False  # chỉ được dùng dữ kiện người dùng đưa
    extra_cast: int = 0  # được thêm bao nhiêu nhân vật ngoài dàn vai


_NARRATOR = Role("narrator", "Người kể", "kể ngoài hình, dẫn mạch truyện", offscreen=True)

FORMS: dict[str, Form] = {
    "conversation": Form(
        "Hội thoại", "Dán lời thoại có sẵn, nhân vật nói đúng từng chữ.", (), (), ""
    ),
    "story": Form(
        "Kể chuyện", "Người dẫn kể, nhân vật diễn và nói lời của mình.",
        (
            ("hook", "một khoảnh khắc lạ hoặc căng để kéo người xem vào ngay"),
            ("setup", "nhân vật là ai, muốn gì, đang ở đâu"),
            ("conflict", "trở ngại xuất hiện và lớn dần"),
            ("climax", "giây phút quyết định, để nhân vật tự nói lời quan trọng nhất"),
            ("resolution", "chuyện ngã ngũ"),
            ("meaning", "dư âm: một hình ảnh hay câu nói đọng lại, không lên lớp"),
        ),
        (_NARRATOR,),
        "Người kể tả việc và không khí; cảm xúc để nhân vật nói bằng lời thoại. Ít nhất một phần ba "
        "số lời là lời nhân vật.",
        "fairy", 0.95, 1.12, 1.2, 1.1, extra_cast=4,
    ),
    "education": Form(
        "Bài học", "Thầy cô dạy, học trò hỏi, có ví dụ và ôn lại.",
        (
            ("question", "một câu hỏi hay tình huống học trò gặp thật"),
            ("concept", "nói ý chính bằng lời đơn giản, từng ý một"),
            ("example", "một ví dụ làm từng bước"),
            ("practice", "đố học trò, học trò trả lời, sai thì sửa nhẹ nhàng"),
            ("recap", "tóm lại các ý phải nhớ"),
        ),
        (Role("teacher", "Cô Mai", "dạy, dẫn dắt"), Role("student", "Nam", "hỏi thật, có lúc hiểu sai")),
        "Mỗi lời chỉ một ý mới. Học trò hỏi đúng chỗ người xem dễ vướng.",
        "education", 0.96, 0.95, 1.15, 0.95, ("points", "steps", "bars", "number"),
    ),
    "concept": Form(
        "Giải thích khái niệm", "Một người giải thích điều khó bằng hình ảnh dễ hiểu.",
        (
            ("question", "đặt câu hỏi khiến người xem tò mò"),
            ("simple", "trả lời trong một câu mà người không chuyên cũng hiểu"),
            ("analogy", "so với một vật quen trong đời thường"),
            ("mechanism", "nó hoạt động thế nào, theo từng bước"),
            ("misconception", "điều nhiều người hiểu sai và sự thật"),
            ("recap", "nhắc lại bằng một câu dễ nhớ"),
        ),
        (Role("host", "Linh", "giải thích, nói thẳng với người xem"),),
        "Nói với người xem bằng 'bạn'. Thuật ngữ nào dùng cũng phải giải thích ngay.",
        "science", 0.98, 0.95, 1.05, 1.0, ("steps", "points", "bars", "number"),
    ),
    "analysis": Form(
        "Phân tích vấn đề", "Nêu vấn đề, tìm nguyên nhân, đưa hướng giải quyết.",
        (
            ("problem", "vấn đề là gì, ai chịu ảnh hưởng"),
            ("evidence", "biểu hiện và số liệu có trong nội dung gốc"),
            ("causes", "các nguyên nhân, tách gốc rễ khỏi triệu chứng"),
            ("effects", "hậu quả nếu để nguyên"),
            ("solutions", "hướng giải quyết gắn với từng nguyên nhân"),
            ("takeaway", "một việc người xem làm được ngay"),
        ),
        (Role("host", "Hải", "phân tích điềm đạm, nói thẳng với người xem"),),
        "Phân biệt rõ dữ kiện với nhận định. Nguyên nhân và giải pháp phải khớp nhau.",
        "office", 0.98, 0.85, 1.05, 0.85, ("bars", "points", "steps", "number"),
    ),
    "comparison": Form(
        "So sánh", "Hai lựa chọn đặt cạnh nhau theo cùng tiêu chí.",
        (
            ("question", "ai đang phân vân giữa hai thứ gì"),
            ("criteria", "sẽ so theo những tiêu chí nào"),
            ("first", "lựa chọn thứ nhất theo các tiêu chí đó"),
            ("second", "lựa chọn thứ hai theo ĐÚNG các tiêu chí đó"),
            ("versus", "đặt cạnh nhau, chỗ nào hơn chỗ nào kém"),
            ("verdict", "ai nên chọn cái nào, không tuyên bố một bên thắng tuyệt đối"),
        ),
        (Role("a", "Vy", "nói cho lựa chọn thứ nhất"), Role("b", "Khoa", "nói cho lựa chọn thứ hai")),
        "Công bằng: hai bên được nói lượng lời gần bằng nhau, cùng tiêu chí.",
        "marketing", 1.02, 0.95, 0.95, 1.05, ("versus", "bars", "points"),
    ),
    "debate": Form(
        "Tranh luận", "Hai phe đối đáp, có người dẫn giữ nhịp.",
        (
            ("motion", "người dẫn nêu đề tài và giới thiệu hai phe"),
            ("pro", "phe ủng hộ đưa lý lẽ mạnh nhất"),
            ("con", "phe phản đối đưa lý lẽ mạnh nhất"),
            ("rebuttal", "hai phe bẻ ĐÚNG lý lẽ đối phương vừa nói"),
            ("closing", "mỗi phe chốt một câu"),
            ("summary", "người dẫn tóm hai phía, để người xem tự nghĩ"),
        ),
        (
            Role("moderator", "Thu", "dẫn dắt, trung lập"),
            Role("pro", "Quân", "ủng hộ"),
            Role("con", "Hà", "phản đối"),
        ),
        "Đối đáp nhanh, câu ngắn. Bẻ lý lẽ chứ không công kích người. Người dẫn không nghiêng phe nào.",
        "office", 1.06, 1.08, 0.7, 1.2, ("versus", "points"),
    ),
    "documentary": Form(
        "Phim tài liệu", "Giọng kể ngoài hình trên những khung cảnh lớn.",
        (
            ("open", "một cảnh cụ thể, có âm thanh, ánh sáng"),
            ("context", "nơi chốn, thời gian, bối cảnh rộng hơn"),
            ("development", "sự việc diễn ra theo thời gian"),
            ("turning", "điều làm mọi thứ đổi khác"),
            ("present", "hôm nay thế nào"),
            ("reflection", "một câu lặng để người xem nghĩ tiếp"),
        ),
        (_NARRATOR,),
        "Câu văn có hình ảnh, thong thả. Mỗi phần của mạch có một bối cảnh riêng, khác hẳn nhau.",
        "daily", 0.9, 0.9, 1.6, 0.8, ("number", "steps"), facts_only=True,
    ),
    "news": Form(
        "Bản tin", "Biên tập viên đưa tin gọn, đúng dữ kiện bạn cung cấp.",
        (
            ("headline", "tin chính trong một câu"),
            ("lead", "ai, việc gì, ở đâu, khi nào"),
            ("details", "các chi tiết theo thứ tự quan trọng giảm dần"),
            ("background", "bối cảnh giúp hiểu tin"),
            ("next", "điều sẽ diễn ra tiếp, nếu nội dung gốc có nói"),
        ),
        (Role("anchor", "Minh Anh", "biên tập viên, nói thẳng với người xem"),),
        "Giọng trung tính, không cảm thán, không suy đoán. Không bịa tên, số, ngày hay lời trích.",
        "office", 1.04, 0.7, 0.85, 0.6, ("points", "number", "bars"), facts_only=True,
    ),
    "product": Form(
        "Giới thiệu sản phẩm", "Từ nỗi phiền hằng ngày tới sản phẩm giải quyết nó.",
        (
            ("pain", "tình huống khó chịu người xem thấy mình trong đó"),
            ("reveal", "sản phẩm xuất hiện, là gì"),
            ("benefits", "lợi ích cụ thể, mỗi lời một lợi ích"),
            ("use", "dùng thế nào, dễ ra sao"),
            ("action", "mời làm một việc rõ ràng"),
        ),
        (Role("host", "Trang", "người dùng thật thà, hào hứng"), Role("friend", "Đức", "bạn hay nghi ngờ")),
        "Chỉ nêu công dụng, giá, khuyến mãi có trong nội dung gốc. Không hứa chữa bệnh, không 'tốt nhất'.",
        "marketing", 1.05, 1.1, 0.85, 1.15, ("points", "steps", "number", "image"), facts_only=True,
    ),
}  # fmt: skip
DEFAULT_FORM = "conversation"

# thời lượng mong muốn (giây) -> số lời; mỗi lời trung bình khoảng 4 giây
LENGTHS = (30, 60, 120, 180)


def form_of(key: object) -> Form:
    return FORMS.get(str(key), FORMS[DEFAULT_FORM])


def line_target(seconds: float, form: Form) -> tuple[int, int]:
    """(ít nhất, nhiều nhất) số lời để vừa thời lượng mà vẫn đủ mọi phần của mạch."""
    wanted = max(20.0, float(seconds or 60)) / 4.2
    low = max(len(form.beats), round(wanted * 0.8))
    return low, max(low + 2, round(wanted * 1.15))
