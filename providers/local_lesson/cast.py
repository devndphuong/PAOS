# ruff: noqa: E501
"""Số đo 10 nhân vật trên bảng tranh gốc của người dùng (ADR-0069).

Tọa độ ở không gian đã phóng `ZOOM` lần của ô cắt `crop`. Ở đây chỉ có số đo; TRANH nằm ngoài kho mã
(kho công khai), tại `<ai>/avatars/puppet/sheet.png`."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

from providers import media_common as mc

ZOOM = 3
SHEET_SIZE = (1536, 1024)
# eyes: (tâm, bán kính, mí nhắm ba điểm). mouth: ô chứa miệng. line: nét miệng ngậm.
# w: cổ chuyển động dần từ đầu xuống vai. cut: phía thân bị bảng tranh cắt cụt.
SPEC: dict[str, dict[str, Any]] = {
    "office_man": {
        "crop": (0, 0, 312, 500), "skin": (470, 575), "neck": (405, 850), "w": (770, 900), "head": (480, 450, 370, 430), "hole_y": 740, "face_y": 520, "cut": "left",
        "eyes": [((389, 455), (74, 62), ((334, 440), (388, 470), (446, 450))), ((629, 486), (62, 62), ((584, 470), (630, 500), (676, 488)))],
        "mouth": (394, 618, 562, 722), "brow": [(400, 350), (635, 382)], "line": ((412, 650), (480, 690), (548, 668)),
    },
    "kind_woman": {
        "crop": (306, 20, 614, 503), "skin": (505, 625), "neck": (480, 890), "w": (800, 980), "head": (480, 440, 420, 420), "hole_y": 930, "face_y": 520, "cut": "", "hand": True,
        "eyes": [((366, 514), (86, 66), ((300, 505), (358, 540), (414, 512))), ((622, 502), (80, 66), ((566, 500), (620, 530), (676, 492)))],
        "mouth": (422, 638, 578, 742), "brow": [(365, 372), (605, 362)], "line": ((440, 672), (500, 706), (560, 672)),
    },
    "blond_man": {
        "crop": (612, 0, 918, 503), "skin": (340, 590), "neck": (490, 830), "w": (740, 870), "head": (470, 420, 350, 430), "hole_y": 700, "face_y": 500, "cut": "right",
        "eyes": [((350, 450), (72, 56), ((294, 452), (350, 480), (402, 446))), ((578, 438), (68, 52), ((520, 438), (580, 466), (634, 436)))],
        "mouth": (390, 590, 576, 704), "brow": [(333, 358), (570, 335)], "line": ((412, 645), (480, 685), (552, 640)),
    },
    "bright_woman": {
        "crop": (918, 20, 1230, 503), "skin": (480, 560), "neck": (470, 850), "w": (770, 930), "head": (480, 430, 400, 420), "hole_y": 1440, "face_y": 520, "cut": "", "drop_green": 190,
        "eyes": [((455, 460), (72, 58), ((396, 462), (455, 492), (510, 458))), ((684, 482), (66, 60), ((636, 494), (686, 520), (730, 508)))], "mirror_eye": True,
        "mouth": (480, 592, 625, 712), "brow": [(540, 350), (710, 385)], "line": ((502, 640), (552, 682), (608, 648)),
    },
    "grandfather": {
        "crop": (1234, 10, 1536, 503), "skin": (560, 700), "neck": (470, 820), "w": (740, 880), "head": (480, 420, 340, 420), "hole_y": 700, "face_y": 500, "cut": "right",
        "eyes": [], "mouth": (366, 600, 584, 652), "brow": [(365, 325), (602, 330)], "line": ((380, 622), (475, 652), (572, 622)), "mouth_from": ("grandmother", 1.0, 0),
    },
    "grandmother": {
        "crop": (2, 508, 318, 1016), "skin": (360, 620), "neck": (480, 810), "w": (750, 880), "head": (490, 430, 420, 430), "hole_y": 700, "face_y": 520, "cut": "",
        "eyes": [], "mouth": (470, 595, 640, 715), "brow": [(430, 365), (663, 345)], "line": ((492, 640), (556, 684), (620, 636)),
    },
    "boy": {
        "crop": (308, 536, 598, 1016), "skin": (440, 580), "neck": (490, 810), "w": (730, 850), "head": (510, 420, 380, 420), "hole_y": 780, "face_y": 540, "cut": "", "still": (225, 575),
        "eyes": [((397, 490), (72, 70), ((338, 490), (398, 526), (458, 486))), ((655, 502), (68, 68), ((602, 500), (656, 534), (712, 508)))],
        "mouth": (432, 598, 614, 734), "brow": [(430, 350), (660, 355)], "line": ((460, 655), (522, 698), (585, 655)),
    },
    "girl": {
        "crop": (598, 560, 944, 1016), "skin": (400, 560), "neck": (500, 750), "w": (690, 800), "head": (525, 380, 470, 380), "hole_y": 740, "face_y": 480, "cut": "",
        "eyes": [], "mouth": (432, 522, 608, 658), "brow": [(425, 295), (675, 320)], "line": ((460, 575), (525, 618), (590, 575)),
    },
    "glasses_man": {
        "crop": (934, 504, 1262, 1016), "skin": (450, 560), "neck": (540, 780), "w": (690, 850), "head": (430, 380, 360, 400), "hole_y": 640, "face_y": 480, "cut": "right", "calm": 0.45, "white": 247,
        "eyes": [((316, 448), (58, 40), ((262, 452), (316, 476), (358, 444))), ((536, 394), (56, 40), ((484, 398), (538, 422), (584, 388)))],
        "mouth": (384, 578, 552, 640), "brow": [(285, 357), (512, 307)], "line": ((398, 627), (474, 628), (540, 589)), "mouth_from": ("office_man", 0.82, -14),
    },
    "office_woman": {
        "crop": (1262, 500, 1536, 1016), "skin": (396, 590), "neck": (410, 820), "w": (750, 880), "head": (416, 400, 380, 400), "hole_y": 780, "face_y": 520, "cut": "",
        "eyes": [((213, 472), (66, 58), ((160, 474), (212, 504), (262, 480))), ((446, 490), (64, 58), ((392, 486), (446, 518), (502, 498)))],
        "mouth": (251, 612, 388, 712), "brow": [(226, 350), (431, 362)], "line": ((272, 646), (318, 686), (372, 650)),
    },
}  # fmt: skip


def sheet() -> Path:
    return mc.ai_dir() / "avatars" / "puppet" / "sheet.png"


def ready() -> bool:
    return sheet().is_file()


def install(source: Path) -> Path:
    from PIL import Image  # noqa: PLC0415

    with Image.open(source) as image:
        if image.size != SHEET_SIZE:
            raise ValueError(f"Bảng nhân vật phải đúng cỡ {SHEET_SIZE}, tệp này {image.size}")
    target = sheet()
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return target


if __name__ == "__main__":
    print(install(Path(sys.argv[1])))  # noqa: T201
