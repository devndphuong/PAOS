"""Thử thật trên máy Mac vừa cài: PAOS lên, chữ không thành ô vuông, làm ra một video (ADR-0081).

Chạy bằng Python của PAOS sau khi cài. Tranh nhân vật của người dùng không có trong kho công khai
nên ở đây dùng kiểu nhân vật vẽ bằng mã; nếu máy có gói tranh thì thử thêm kiểu truyền thống."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from agents.dialogue.agent import fingerprint  # noqa: E402
from apps.paosd import config  # noqa: E402
from providers import media_common as mc  # noqa: E402
from providers.local_toon import captions, things2d  # noqa: E402

_LIMIT_S = 1500
_TALK = (
    "Lan: おはようございます。\nChào buổi sáng.\n"
    "Minh: 火山はとても大きいですね。\nNúi lửa to thật đấy nhỉ."
)
_LETTERS = {"vi": "ữợẵ", "ja": "漢字あ", "ko": "한글", "zh": "词典"}


def say(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def glyphs() -> None:
    """Font không có chữ thì máy vẽ ô vuông mà không báo lỗi."""
    kind = captions.Type()
    for language, text in _LETTERS.items():
        font = kind.get(40, language)
        if 0 in font.textToGlyphs(text):
            raise SystemExit(f"Font {font.getTypeface().getFamilyName()} thiếu chữ {text}")
        say(f"✓ chữ {language}: {font.getTypeface().getFamilyName()}")
    if 0 in things2d._font(40).textToGlyphs("🍎"):
        raise SystemExit("Thiếu font hình màu")


def graphics() -> bool:
    """Card đồ họa thật hay máy ảo vẽ bằng CPU (máy của GitHub)."""
    import moderngl  # noqa: PLC0415 — chỉ bài thử này cần hỏi tên card

    about = moderngl.create_standalone_context().info
    say(f"✓ đồ họa: {about['GL_RENDERER']}, OpenGL {about['GL_VERSION']}")
    return "software" not in about["GL_RENDERER"].lower()


def portrait(out: Path) -> None:
    """Một tấm nhân vật 3D: cùng bộ vẽ với video 3D mà chỉ mất một khung hình."""
    look = {"hair": "long", "hair_color": "brown", "outfit": "dress", "outfit_color": "blue",
            "accessory": "none", "model": ""}  # fmt: skip
    person = {"name": "x", "gender": "female", "age": "adult", "manner": "warm", "look": look}
    spec = out.with_suffix(".json")
    spec.write_text(
        json.dumps({"items": [{"person": person, "out": str(out)}], "width": 320, "height": 380}),
        encoding="utf-8",
    )
    start = time.monotonic()
    cmd = [sys.executable, "-m", "providers.local_toon.portrait", str(spec)]
    subprocess.run(cmd, check=True, cwd=ROOT, timeout=600)  # noqa: S603
    say(f"✓ nhân vật 3D: {out.stat().st_size >> 10} KB, {time.monotonic() - start:.0f} giây")


def job(client: httpx.Client, mode: str, project: dict[str, Any]) -> dict[str, Any]:
    spec = {"toon": {"mode": mode, "project": project}}
    made = client.post(
        "/v1/jobs", json={"intent": "toon.make", "name": f"thử {mode}", "spec": spec}
    )
    pid = made.raise_for_status().json()["pid"]
    until = time.monotonic() + _LIMIT_S
    while time.monotonic() < until:
        state = client.get(f"/v1/processes/{pid}").json()
        if state["state"] == "SUCCEEDED":
            return dict(state)
        if state["state"] in ("FAILED", "CANCELLED"):
            raise SystemExit(f"{mode} hỏng: {json.dumps(state, ensure_ascii=False)[:900]}")
        time.sleep(3)
    raise SystemExit(f"{mode} quá {_LIMIT_S} giây")


def film(client: httpx.Client, style: str, out: Path) -> None:
    read = client.post("/v1/toon/understand", json={"text": _TALK}).raise_for_status().json()
    outputs = [{"aspect": "9:16", "subtitles": "both", "captions": {"second": True}}]
    settings = {**read["settings"], "style": style, "english": True, "engine": "local",
                "translation": read["translation"], "outputs": outputs,
                "quality": "720"}  # fmt: skip
    project = {"id": f"tn-mac-{style}", "text": read["text"], "settings": settings}
    start = time.monotonic()
    done = job(client, "write", project)
    script = _artifact(client, done, ".json").json()
    say(f"✓ kịch bản: {[x['english'] for x in script['lines']]}")
    project |= {"script": script, "confirmed": fingerprint(script)}
    done = job(client, "make", project)
    out.write_bytes(_artifact(client, done, ".mp4").content)
    ffmpeg = str(mc.find_tool("ffmpeg"))
    sheet = ["-vf", "fps=1,scale=240:-1,tile=8x1", "-frames:v", "1", str(out.with_suffix(".png"))]
    subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(out), *sheet], check=True)  # noqa: S603
    say(f"✓ video kiểu {style}: {out.stat().st_size >> 10} KB, {time.monotonic() - start:.0f} giây")


def _artifact(client: httpx.Client, done: dict[str, Any], suffix: str) -> httpx.Response:
    files = client.get(f"/v1/processes/{done['pid']}/detail").raise_for_status().json()["files"]
    found = next(f for f in files if any(str(v).endswith(suffix) for v in f.values()))
    return client.get(f"/v1/artifacts/{found['artifact_id']}/raw").raise_for_status()


def main(out: Path) -> None:
    config.apply_to_environment(config.resolve())
    out.mkdir(parents=True, exist_ok=True)
    glyphs()
    with httpx.Client(base_url=f"http://127.0.0.1:{config.resolve().port}", timeout=120) as client:
        say(f"✓ PAOS trả lời: {client.get('/v1/health').json()}")
        options = client.get("/v1/toon/options").json()
        say(f"  sẵn sàng: {options['ready']}")
        styles = {x["id"] for x in options["styles"]}
        if options["ready"]["cast3d"]:
            portrait(out / "3d.png")
        real = graphics()  # máy ảo không có card: một video 3D mất cả tiếng, chỉ vẽ một tấm
        for style in ("puppet", "vector", *(["anime3d"] if real else [])):
            if style in styles:
                film(client, style, out / f"{style}.mp4")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
