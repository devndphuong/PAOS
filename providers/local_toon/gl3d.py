# ruff: noqa: PLR2004
"""Vẽ nhân vật 3D kiểu anime bằng GPU: hai tông sáng tối, viền nét, ánh viền (ADR-0052)."""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np

from providers.local_toon import makeup, props3d
from providers.local_toon.avatar import Avatar, Model

_BONES = 256
_VERTEX = """
#version 330
layout(std140) uniform Bones { mat4 bones[256]; };
uniform mat4 view; uniform mat4 proj; uniform float outline;
in vec3 at; in vec3 normal; in vec2 uv; in uvec4 joints; in vec4 weights;
out vec2 v_uv; out vec3 v_n; out vec3 v_p;
void main() {
  mat4 m = bones[joints.x]*weights.x + bones[joints.y]*weights.y
         + bones[joints.z]*weights.z + bones[joints.w]*weights.w;
  vec3 n = normalize(mat3(m)*normal);
  vec4 p = view * m * vec4(at, 1.0);
  p.xyz += mat3(view)*n * outline * clamp(-p.z, 0.4, 2.6);
  v_uv = uv; v_n = n; v_p = p.xyz;
  gl_Position = proj * p;
}
"""
_FRAGMENT = """
#version 330
uniform sampler2D main_tex; uniform sampler2D shade_tex; uniform sampler2D ball_tex;
uniform mat4 view; uniform vec4 color; uniform vec3 shade; uniform vec3 light; uniform vec3 sun;
uniform vec3 fill; uniform vec3 rim; uniform vec3 ink; uniform float cutoff; uniform float soft;
uniform int kind; uniform float outline; uniform vec4 dye;
in vec2 v_uv; in vec3 v_n; in vec3 v_p; out vec4 result;
// nhuộm: giữ vân sáng tối của tóc gốc, thay hẳn sắc màu (nhân màu không làm tóc đen thành bạc)
vec3 dyed(vec3 c) {
  float l = pow(dot(c, vec3(0.3, 0.6, 0.1)), 0.5);
  // dye.a = 2: chỉ nhuộm mảng tối (áo gi lê), giữ áo sơ mi trắng bên trong
  float k = dye.a > 1.5 ? 1.0 - smoothstep(0.52, 0.66, l) : dye.a;
  float deep = dye.a > 1.5 ? 0.55 + 1.1*l : 0.45 + 1.35*l;
  return mix(c, dye.rgb * min(1.06, deep), k);
}
void main() {
  vec4 t = texture(main_tex, v_uv) * color;
  t.rgb = dyed(t.rgb);
  if (kind == 1) { if (t.a < cutoff) discard; t.a = 1.0; }
  if (kind == 0) t.a = 1.0;
  if (outline > 0.0) {
    vec3 c = mix(t.rgb*0.34, ink, 0.35) * mix(vec3(1.0), sun, 0.5);
    result = vec4(c*t.a, t.a); return;
  }
  vec3 n = normalize(v_n); if (!gl_FrontFacing) n = -n;
  vec3 vn = mat3(view)*n; vec3 e = normalize(-v_p);
  float d = dot(n, light);
  float lit = mix(smoothstep(-0.06, 0.08, d), smoothstep(-0.75, 0.15, d), soft);
  vec3 dark = dyed(texture(shade_tex, v_uv).rgb * shade) * fill * mix(1.0, 0.82, min(1.0, dye.a));
  vec3 c = mix(dark, t.rgb * sun, lit);
  c += texture(ball_tex, vn.xy*0.49 + 0.5).rgb * 0.35 * (1.0 - soft);
  float edge = pow(1.0 - clamp(dot(vn, e), 0.0, 1.0), 3.5) * smoothstep(-0.1, 0.7, n.y*0.6 + vn.x);
  c += rim * edge * 0.18 * (1.0 - soft);
  result = vec4(clamp(c, 0.0, 1.0)*t.a, t.a);
}
"""


_THING_VERTEX = """
#version 330
uniform mat4 view; uniform mat4 proj; uniform mat4 place; uniform float outline;
in vec3 at; in vec3 normal; in vec3 rgb; out vec3 v_n; out vec3 v_rgb;
void main() {
  vec3 n = normalize(mat3(place)*normal);
  vec4 p = view * place * vec4(at, 1.0);
  p.xyz += mat3(view)*n * outline * clamp(-p.z, 0.4, 2.6);
  v_n = n; v_rgb = rgb; gl_Position = proj * p;
}
"""
_THING_FRAGMENT = """
#version 330
uniform vec3 light; uniform vec3 sun; uniform vec3 fill; uniform float outline;
in vec3 v_n; in vec3 v_rgb; out vec4 result;
void main() {
  if (outline > 0.0) { result = vec4(v_rgb*0.3, 1.0); return; }
  float lit = smoothstep(-0.05, 0.1, dot(normalize(v_n), light));
  result = vec4(clamp(mix(v_rgb*fill*vec3(0.7, 0.7, 0.8), v_rgb*sun, lit), 0.0, 1.0), 1.0);
}
"""


class Mesh:
    """Dữ liệu trên GPU của một mẫu nhân vật; nhiều người dùng chung một mẫu được."""

    def __init__(
        self, gl: Any, program: Any, model: Model, sleeves: bool = False, hem: float = 1.0
    ) -> None:
        """`hem`: kéo dài chân váy bao nhiêu lần (váy người lớn tuổi dài tới bắp chân)."""
        self.model, self.hem = model, hem
        self._gl = gl
        self._textures: dict[int, Any] = {}
        self._made: dict[tuple[Any, ...], Any] = {}
        self.parts: list[dict[str, Any]] = []
        self.face: dict[str, Any] = {}
        self.skins = [
            (np.array(s["joints"]), model.array(s["inverseBindMatrices"]).reshape(-1, 4, 4))
            for s in model.doc["skins"]
        ]
        skin_of = {n["mesh"]: n.get("skin", 0) for n in model.doc["nodes"] if "mesh" in n}
        for number, mesh in enumerate(model.doc["meshes"]):
            shared: dict[int, tuple[Any, ...]] = {}
            tops = [p for p in mesh["primitives"] if "TOPS" in self._name(p["material"])]
            index: dict[tuple[int, int], list[Any]] = {}
            for part in mesh["primitives"]:
                key = part["attributes"]["POSITION"]
                if key not in shared:
                    shared[key] = self._buffers(part, tops if self.hem != 1.0 else [])
                corners = model.array(part["indices"])
                if "HAIR" in mesh["name"].upper() and self._animal_ear(part, corners):
                    continue
                if sleeves and "SKIN" in self._name(part["material"]):
                    corners = self._under_sleeves(part, corners, skin_of[number])
                index.setdefault((key, part["material"]), []).append(corners)
            for (key, material), pieces in index.items():
                moving, fixed = shared[key]
                order = gl.buffer(np.concatenate(pieces).astype(np.uint32).tobytes())
                vao = gl.vertex_array(
                    program,
                    [(moving, "3f 3f", "at", "normal"),
                     (fixed, "2f 4u2 4f", "uv", "joints", "weights")],
                    order,
                )  # fmt: skip
                self.parts.append(
                    {
                        "vao": vao,
                        "skin": skin_of[number],
                        "wig": "HAIR" in mesh["name"].upper(),
                        **self._look(material),
                    }
                )
        self.parts.sort(key=lambda p: (p["kind"] == 2, p["queue"]))

    def _animal_ear(self, part: dict[str, Any], corners: Any) -> bool:
        """Tai mèo cài sẵn trên một mẫu tóc: không hợp với phần lớn câu chuyện."""
        spots = self.model.array(part["attributes"]["POSITION"])[corners]
        above = spots[:, 1] - self.model.rest[self.model.bone["head"], 1]
        return bool(above.min() > 0.09 and np.abs(spots[:, 0]).max() > 0.125)

    def _longer(self, part: dict[str, Any], place: Any) -> None:
        """Kéo phần váy dưới hông xuống, giữ nguyên phần thân áo."""
        hips = self.model.rest[self.model.bone["hips"], 1]
        rows = np.unique(self.model.array(part["indices"]))
        low = rows[place[rows, 1] < hips]
        place[low, 1] = hips - (hips - place[low, 1]) * self.hem

    def _name(self, material: int) -> str:
        return str(self.model.vrm["materialProperties"][material]["name"]).upper()

    def _under_sleeves(self, part: dict[str, Any], corners: Any, skin: int) -> Any:
        """Bỏ phần da nằm trong áo dài tay: khuỷu gập mạnh sẽ đâm da lòi ra ngoài vải."""
        model, names = self.model, part["attributes"]
        joints, weights = model.array(names["JOINTS_0"]), model.array(names["WEIGHTS_0"])
        main = joints[np.arange(len(joints)), weights.argmax(1)]
        nodes = np.array(model.doc["skins"][skin]["joints"])[main]
        place = model.array(names["POSITION"])
        across = np.abs(place[:, 0])
        trunk = [model.bone[x] for x in ("spine", "chest", "upperChest") if x in model.bone]
        trunk += [model.bone["leftShoulder"], model.bone["rightShoulder"]]
        neckline = model.rest[model.bone["leftUpperArm"], 1] - 0.04
        hidden = np.isin(nodes, trunk) & (place[:, 1] < neckline)
        for side in ("left", "right"):
            elbow, wrist = (abs(model.rest[model.bone[side + x], 0]) for x in ("LowerArm", "Hand"))
            hidden |= nodes == model.bone[f"{side}UpperArm"]
            fore = nodes == model.bone[f"{side}LowerArm"]
            hidden |= fore & (across < elbow + 0.72 * (wrist - elbow))
        faces = corners.reshape(-1, 3)
        return faces[~hidden[faces].all(1)].reshape(-1)

    def _buffers(self, part: dict[str, Any], tops: list[dict[str, Any]]) -> tuple[Any, Any]:
        model, names = self.model, part["attributes"]
        place = np.hstack([model.array(names["POSITION"]), model.array(names["NORMAL"])])
        for top in tops:
            self._longer(top, place)
        fixed = np.empty(len(place), [("uv", "f4", 2), ("joints", "u2", 4), ("weights", "f4", 4)])
        fixed["uv"] = model.array(names["TEXCOORD_0"])
        fixed["joints"] = model.array(names["JOINTS_0"])
        fixed["weights"] = model.array(names["WEIGHTS_0"])
        moving = self._gl.buffer(place.astype("f4").tobytes(), dynamic=bool(part.get("targets")))
        if part.get("targets") and not self.face:
            shift = [
                np.hstack([model.array(t["POSITION"]), model.array(t["NORMAL"])])
                for t in part["targets"]
            ]
            self.face = {
                "buffer": moving,
                "base": place.astype("f4"),
                "shift": np.stack(shift).astype("f4"),
            }
        return moving, self._gl.buffer(fixed.tobytes())

    def made_up(self, how: tuple[Any, ...]) -> Any:
        """Da mặt đã hóa trang (nếp nhăn, râu), vẽ một lần cho mỗi kiểu."""
        if how not in self._made:
            index = next(
                m["textureProperties"]["_MainTex"]
                for m in self.model.vrm["materialProperties"]
                if "FACE_00_SKIN" in m["name"].upper()
            )
            raw = cv2.imdecode(np.frombuffer(self.model.image(index), np.uint8), cv2.IMREAD_COLOR)
            skin = cv2.cvtColor(raw, cv2.COLOR_BGR2RGBA)
            self._made[how] = self._upload(makeup.paint(skin, *how))
        return self._made[how]

    def _upload(self, pixels: Any) -> Any:
        size = (pixels.shape[1], pixels.shape[0])
        texture = self._gl.texture(size, 4, np.ascontiguousarray(pixels).tobytes())
        texture.build_mipmaps()
        texture.anisotropy = 8.0
        return texture

    def _texture(self, index: int | None) -> Any:
        if index is None:
            index = -1
        if index not in self._textures:
            if index < 0:
                texture = self._gl.texture((1, 1), 4, b"\0\0\0\xff")
            else:
                raw = np.frombuffer(self.model.image(index), np.uint8)
                pixels = cv2.imdecode(raw, cv2.IMREAD_UNCHANGED)
                if pixels.ndim == 2:
                    pixels = cv2.cvtColor(pixels, cv2.COLOR_GRAY2BGRA)
                code = cv2.COLOR_BGR2RGBA if pixels.shape[2] == 3 else cv2.COLOR_BGRA2RGBA
                texture = self._upload(cv2.cvtColor(pixels, code))
            self._textures[index] = texture
        return self._textures[index]

    def _look(self, material: int) -> dict[str, Any]:
        spec = self.model.vrm["materialProperties"][material]
        flat, vec, tex = (
            spec["floatProperties"], spec["vectorProperties"], spec["textureProperties"],
        )  # fmt: skip
        name = spec["name"].upper()
        return {
            "name": name,
            "queue": spec["renderQueue"],
            "kind": min(2, int(flat.get("_BlendMode", 0))),
            "cutoff": flat.get("_Cutoff", 0.5),
            "double": int(flat.get("_CullMode", 2)) == 0,
            "outline": int(flat.get("_OutlineWidthMode", 0)) == 1 or "_HAIR_" in name,
            "color": tuple(vec.get("_Color", [1, 1, 1, 1])),
            "shade": tuple(vec.get("_ShadeColor", [0.8, 0.8, 0.9, 1])[:3]),
            "ink": tuple(vec.get("_OutlineColor", [0.2, 0.1, 0.1, 1])[:3]),
            "main": self._texture(tex.get("_MainTex")),
            "dark": self._texture(tex.get("_ShadeTexture", tex.get("_MainTex"))),
            "ball": self._texture(tex.get("_SphereAdd")),
            "hair": "HAIR" in name or "FACEBROW" in name,
            "tops": "TOPS" in name,
            "face_skin": "FACE_00_SKIN" in name,
            "cloth": "CLOTH" in name,
            "flat": "EYE" in name or "MOUTH" in name or "BROW" in name,
            "skin": "SKIN" in name,
        }


class Painter:
    """Vẽ các nhân vật vào một ảnh trong suốt nằm sẵn trên GPU."""

    def __init__(self, gl: Any, width: int, height: int) -> None:
        self.gl, self.size = gl, (width, height)
        self.program = gl.program(vertex_shader=_VERTEX, fragment_shader=_FRAGMENT)
        self.program["Bones"].binding = 1
        for unit, name in enumerate(("main_tex", "shade_tex", "ball_tex")):
            self.program[name].value = unit
        self.bones = gl.buffer(reserve=_BONES * 64, dynamic=True)
        samples = min(8, gl.max_samples)
        self.many = gl.framebuffer(
            [gl.renderbuffer(self.size, 4, samples=samples)],
            gl.depth_renderbuffer(self.size, samples=samples),
        )
        self.layers: list[Any] = []
        self.things = gl.program(vertex_shader=_THING_VERTEX, fragment_shader=_THING_FRAGMENT)
        self._stock: dict[str, Any] = {}

    def layer(self, i: int) -> Any:
        while len(self.layers) <= i:
            self.layers.append(self.gl.framebuffer([self.gl.texture(self.size, 4)]))
        return self.layers[i]

    def draw(
        self,
        i: int,
        people: list[tuple[Avatar, Mesh, dict[str, Any]]],
        cam: Any,
        light: Any,
        things: list[tuple[str, Any]] | None = None,
    ) -> Any:
        gl, prog = self.gl, self.program
        self.many.use()
        gl.viewport = (0, 0, *self.size)
        gl.scissor = None
        self.many.color_mask = (True, True, True, True)
        self.many.depth_mask = True
        self.many.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
        gl.enable_only(gl.DEPTH_TEST | gl.BLEND)
        gl.blend_equation = gl.FUNC_ADD
        gl.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
        gl.depth_func = "<="
        view, proj = cam
        prog["view"].write(view.T.astype("f4").tobytes())
        prog["proj"].write(proj.T.astype("f4").tobytes())
        for name in ("light", "sun", "fill", "rim"):
            prog[name].value = tuple(float(v) for v in light[name])
        self._things(things or [], cam, light)
        self.bones.bind_to_uniform_block(1)
        for avatar, mesh, paint in people:
            wig = paint.get("wig_on")
            self._person(avatar, mesh, paint, lambda p, w=wig: not (w and p["wig"]))
            if wig:  # tóc của mẫu khác, gắn đúng vào đầu này
                self._person(wig[0], wig[1], paint, lambda p: bool(p["wig"]))
        gl.copy_framebuffer(self.layer(i), self.many)
        return self.layers[i].color_attachments[0]

    def _things(self, things: list[tuple[str, Any]], cam: Any, light: Any) -> None:
        """Đồ vật và đồ đạc: [(tên trong props3d, ma trận đặt)]."""
        gl, prog = self.gl, self.things
        prog["view"].write(cam[0].T.astype("f4").tobytes())
        prog["proj"].write(cam[1].T.astype("f4").tobytes())
        for name in ("light", "sun", "fill"):
            prog[name].value = tuple(float(v) for v in light[name])
        for name, place in things:
            if name not in self._stock:
                data = gl.buffer(props3d.vertices(name).tobytes())
                self._stock[name] = gl.vertex_array(
                    prog, [(data, "3f 3f 3f", "at", "normal", "rgb")]
                )
            prog["place"].write(place.T.astype("f4").tobytes())
            gl.enable(gl.CULL_FACE)
            edge = 0.0004 if name == "glasses" else 0.0013
            for face, width in (("front", edge), ("back", 0.0)):
                gl.cull_face = face
                prog["outline"].value = width
                if width == 0.0:
                    gl.disable(gl.CULL_FACE)
                self._stock[name].render()

    def _person(  # noqa: PLR0915 — tuần tự nạp dữ liệu rồi vẽ từng vật liệu
        self, avatar: Avatar, mesh: Mesh, paint: dict[str, Any], keep: Any
    ) -> None:
        gl, prog = self.gl, self.program
        if mesh.face:
            active = np.flatnonzero(np.abs(avatar.weights) > 0.003)
            active = active[active < len(mesh.face["shift"])]
            shape = mesh.face["base"]
            if len(active):
                mix = avatar.weights[active].astype("f4")
                shape = shape + np.tensordot(mix, mesh.face["shift"][active], 1)
            mesh.face["buffer"].write(shape.astype("f4").tobytes())
        last = -1
        for part in filter(keep, mesh.parts):
            if part["skin"] != last:
                joints, inverse = mesh.skins[part["skin"]]
                # file lưu theo cột nên `inverse` đã là chuyển vị, nhân ngược để ghi thẳng ra GPU
                rows = inverse @ avatar.placed(joints).transpose(0, 2, 1)
                self.bones.write(rows.astype("f4").tobytes())
                last = part["skin"]
            tint = paint.get("cloth") if part["cloth"] else None
            hair = paint.get("hair") if part["hair"] else None
            vest = paint.get("vest") if part["tops"] else None
            dye = (*hair, 1.0) if hair else (*vest, 2.0) if vest else (0.0, 0.0, 0.0, 0.0)
            prog["dye"].value = dye
            base = part["color"]
            if tint is not None:
                base = (*(b * k for b, k in zip(base[:3], tint, strict=True)), base[3])
                prog["shade"].value = tuple(s * k for s, k in zip(part["shade"], tint, strict=True))
            else:
                prog["shade"].value = part["shade"]
            prog["color"].value = base
            prog["ink"].value = part["ink"]
            prog["cutoff"].value = part["cutoff"]
            prog["kind"].value = part["kind"]
            face = part["skin"] == 0
            prog["soft"].value = 1.0 if part["flat"] or face else 0.0
            made = mesh.made_up(paint["face"]) if part["face_skin"] and "face" in paint else None
            for unit, name in enumerate(("main", "dark", "ball")):
                (made if made and name != "ball" else part[name]).use(unit)
            self.many.depth_mask = part["kind"] != 2
            if part["outline"] and not part["flat"]:
                gl.enable(gl.CULL_FACE)
                gl.cull_face = "front"
                prog["outline"].value = 0.0011
                part["vao"].render()
                gl.cull_face = "back"
            prog["outline"].value = 0.0
            if part["double"]:
                gl.disable(gl.CULL_FACE)
            else:
                gl.enable(gl.CULL_FACE)
            part["vao"].render()
        self.many.depth_mask = True
        gl.disable(gl.CULL_FACE)


def camera(target: Any, yaw: float, pitch: float, tall: float, ratio: float) -> tuple[Any, Any]:
    """Máy quay ống kính chân dung nhìn vào `target`; `tall` là bề cao khung hình tại đó (mét)."""
    fov = math.radians(23)
    away = tall / 2 / math.tan(fov / 2)
    way = np.array(
        [math.sin(yaw) * math.cos(pitch), math.sin(pitch), math.cos(yaw) * math.cos(pitch)]
    )
    eye = target + way * away
    side = np.cross([0, 1, 0], way)
    side /= np.linalg.norm(side)
    up = np.cross(way, side)
    view = np.eye(4)
    view[0, :3], view[1, :3], view[2, :3] = side, up, way
    view[:3, 3] = -view[:3, :3] @ eye
    near, far = 0.08, 30.0
    f = 1 / math.tan(fov / 2)
    proj = np.array(
        [
            [f / ratio, 0, 0, 0],
            [0, f, 0, 0],
            [0, 0, (far + near) / (near - far), 2 * far * near / (near - far)],
            [0, 0, -1, 0],
        ]
    )
    return view, proj
