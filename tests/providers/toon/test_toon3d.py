"""Nhân vật 3D (ADR-0052): tay tới đúng chỗ, tóc không đứt, không ai trùng ai."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import pytest

np = pytest.importorskip("numpy")

from providers.local_toon import cast3d  # noqa: E402
from providers.local_toon.acting import Pose  # noqa: E402
from providers.local_toon.avatar import Avatar, Model  # noqa: E402

_BONES: dict[str, tuple[str, tuple[float, float, float]]] = {
    "hips": ("", (0, 0.9, 0)), "spine": ("hips", (0, 0.1, 0)), "chest": ("spine", (0, 0.12, 0)),
    "upperChest": ("chest", (0, 0.1, 0)), "neck": ("upperChest", (0, 0.13, 0)),
    "head": ("neck", (0, 0.09, 0)),
}  # fmt: skip
for _side, _s in (("left", -1), ("right", 1)):  # file VRM 0.x quay mặt về -Z nên tay trái ở -X
    _BONES[f"{_side}Shoulder"] = ("upperChest", (_s * 0.03, 0.09, 0))
    _BONES[f"{_side}UpperArm"] = (f"{_side}Shoulder", (_s * 0.09, 0, 0))
    _BONES[f"{_side}LowerArm"] = (f"{_side}UpperArm", (_s * 0.22, 0, 0))
    _BONES[f"{_side}Hand"] = (f"{_side}LowerArm", (_s * 0.21, 0, 0))


@pytest.fixture
def avatar(tmp_path: Path) -> Avatar:
    names = list(_BONES)
    nodes: list[dict[str, Any]] = [{"name": n, "translation": _BONES[n][1]} for n in names]
    for name, (parent, _at) in _BONES.items():
        if parent:
            nodes[names.index(parent)].setdefault("children", []).append(names.index(name))
    hair = len(nodes)
    nodes[names.index("head")].setdefault("children", []).append(hair)
    nodes += [
        {"translation": [0, 0.1, 0.1], "children": [hair + 1]},
        {"translation": [0, -0.1, 0.02], "children": [hair + 2]},
        {"translation": [0, -0.1, 0.0]},
    ]
    targets = [{"extra": {"name": f"Face.M_Fcl_{n}"}} for n in ("MTH_A", "MTH_I", "EYE_Close")]
    doc = {
        "nodes": nodes,
        "meshes": [{"primitives": [{"targets": targets}]}],
        "extensions": {
            "VRM": {
                "humanoid": {"humanBones": [{"bone": n, "node": i} for i, n in enumerate(names)]},
                "secondaryAnimation": {
                    "boneGroups": [
                        {"stiffiness": 0.5, "dragForce": 0.4, "gravityPower": 0.1,
                         "hitRadius": 0.02, "bones": [hair], "colliderGroups": [0]}
                    ],
                    "colliderGroups": [
                        {"node": names.index("head"),
                         "colliders": [{"offset": {"x": 0, "y": 0.1, "z": 0}, "radius": 0.08}]}
                    ],
                },
            }
        },
    }  # fmt: skip
    body = json.dumps(doc).encode()
    path = tmp_path / "x.vrm"
    path.write_bytes(b"glTF" + struct.pack("<IIII", 2, 0, len(body), 0x4E4F534A) + body + b"\0" * 8)
    return Avatar(Model(path))


def _hold(avatar: Avatar, pose: Pose, yaw: float = 0.0) -> None:
    for _ in range(30):
        avatar.pose(pose, 1 / 30, yaw)


def test_hands_reach_the_face_and_hang_down_at_rest(avatar: Avatar) -> None:
    _hold(avatar, Pose(face={}, near=(22, 838), hand="open"))
    near, far, head = avatar.at("leftHand"), avatar.at("rightHand"), avatar.at("head")
    assert np.linalg.norm(near - head) < 0.25
    assert near[2] > head[2]  # ở trước mặt, không xuyên ra sau gáy
    assert near[0] > 0 > far[0]
    assert far[1] < avatar.shoulder_y - 0.35


def test_arms_keep_their_length_in_every_gesture(avatar: Avatar) -> None:
    for goal in ((178, 985), (232, 742), (104, 566), (22, 690), (26, 912), (124, 466), (178, 1060)):
        _hold(avatar, Pose(face={}, near=goal, far=goal, hand="open"), 0.6)
        for side in ("left", "right"):
            a, b, c = (avatar.at(side + x) for x in ("UpperArm", "LowerArm", "Hand"))
            assert np.linalg.norm(b - a) == pytest.approx(0.22, abs=1e-6)
            assert np.linalg.norm(c - b) == pytest.approx(0.21, abs=1e-6)


def test_the_body_turns_towards_the_partner_smoothly(avatar: Avatar) -> None:
    _hold(avatar, Pose(face={}, turn=0.75), 0.7)
    assert avatar.at("leftHand")[2] < avatar.at("rightHand")[2]
    before = avatar.at("leftHand").copy()
    avatar.pose(Pose(face={}, turn=-0.75), 1 / 30, 0.7)  # quay sang người khác
    assert np.linalg.norm(avatar.at("leftHand") - before) < 0.12


def test_hair_swings_without_stretching_or_entering_the_head(avatar: Avatar) -> None:
    hair = len(_BONES)
    moved = []
    for i in range(60):
        avatar.pose(Pose(face={}, sway=80 * np.sin(i / 4), turn=np.sin(i / 5)), 1 / 30, 0.7)
        tip, mid = avatar.world[hair + 2, :3, 3].copy(), avatar.world[hair + 1, :3, 3]
        assert np.isfinite(tip).all()
        assert np.linalg.norm(tip - mid) == pytest.approx(0.1, abs=1e-6)
        moved.append(tip)
    assert np.std(np.array(moved), axis=0).max() > 0.01


def test_mouth_shapes_and_blinks_drive_the_face(avatar: Avatar) -> None:
    _hold(avatar, Pose(face={}, mouth=0.8, wide=0.0))
    assert avatar.weights[avatar.morphs["MTH_A"]] > 0.6
    _hold(avatar, Pose(face={}, mouth=0.8, wide=1.0))
    assert avatar.weights[avatar.morphs["MTH_I"]] > avatar.weights[avatar.morphs["MTH_A"]]
    _hold(avatar, Pose(face={}, lids=0.0))
    assert avatar.weights[avatar.morphs["MTH_A"]] == 0
    assert avatar.weights[avatar.morphs["EYE_Close"]] == pytest.approx(1.0, abs=0.01)


def _person(name: str, gender: str, hair: str, color: str, age: str = "adult") -> dict[str, Any]:
    look = {"hair": hair, "hair_color": color, "outfit": "shirt", "outfit_color": "blue"}
    return {"name": name, "gender": gender, "age": age, "look": look}


def _seen(chosen: dict[str, tuple[str, dict[str, Any]]]) -> set[tuple[Any, ...]]:
    return {(file, p.get("wig"), p.get("hair")) for file, p in chosen.values()}


def test_five_people_with_the_same_profile_still_look_different() -> None:
    for gender in ("female", "male"):
        people = [_person(n, gender, "long", "black") for n in "ABCDE"]
        assert len(_seen(cast3d.choose(people))) == 5


def test_the_same_profile_is_always_the_same_person() -> None:
    lan = _person("Lan", "female", "bob", "brown")
    assert cast3d.choose([lan]) == cast3d.choose([dict(lan)])


def test_bodies_fit_the_age() -> None:
    for gender in ("female", "male"):
        for age in ("child", "teen", "adult", "elder"):
            file, paint = cast3d.choose([_person("X", gender, "short", "black", age)])["X"]
            extra = next(x for x in cast3d.CAST if x.file == file)
            assert age in extra.ages
            assert ("face" in paint) == (age == "elder")  # nếp nhăn chỉ cho người già
    _file, paint = cast3d.choose([_person("Bà", "female", "bun", "black", "elder")])["Bà"]
    assert paint["hair"] == cast3d._rgb(cast3d.HAIR["gray"])


def test_wrinkles_and_beards_change_the_skin_but_not_its_size() -> None:
    cv2 = pytest.importorskip("cv2")
    from providers.local_toon import makeup  # noqa: PLC0415

    skin = np.full((512, 512, 4), 220, np.uint8)
    old, bearded = (
        makeup.paint(skin, True, "", (0, 0, 0)),
        makeup.paint(skin, False, "beard", (0.1, 0.1, 0.1)),
    )
    assert old.shape == bearded.shape == skin.shape
    assert old[355, 210, 0] < old[150, 100, 0]  # rãnh mũi má sậm hơn thái dương
    assert bearded[430:450, 240:272, 0].mean() < 150 < bearded[250, 256, 0]
    assert cv2 is not None
