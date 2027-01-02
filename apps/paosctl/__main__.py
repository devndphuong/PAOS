"""paosctl — CLI tối giản cho M0 (doc 19 P-M0-5, lát 5c). CHỈ gọi HTTP tới
`paosd`, không bao giờ import `kernel/` trực tiếp (doc 04 §1, ADR-0025)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import webbrowser
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import click
import httpx


def _default_api_url() -> str:
    from apps.paosd import config  # noqa: PLC0415 — chỉ đọc cổng từ file cấu hình người dùng

    return f"http://127.0.0.1:{config.resolve().port}"


_DEFAULT_API_URL = _default_api_url()
_TERMINAL_STATES = {"SUCCEEDED", "FAILED", "CANCELLED"}
_SUMMARIZE_WORKFLOW_REF = "agent:summarize.agent@1"


def _request(client: httpx.Client, method: str, path: str, **kwargs: Any) -> httpx.Response:
    try:
        resp = client.request(method, path, **kwargs)
    except httpx.TransportError as exc:
        click.echo(f"✗ Không kết nối được paosd tại {client.base_url}: {exc}")
        click.echo("  hint: chạy `paosd` ở một terminal khác trước khi dùng paosctl")
        raise SystemExit(1) from exc

    if resp.status_code >= httpx.codes.BAD_REQUEST:
        try:
            detail = resp.json().get("detail", resp.text)
        except ValueError:
            detail = resp.text
        click.echo(f"✗ {method} {path} -> {resp.status_code}: {detail}")
        raise SystemExit(1)
    return resp


def _get(client: httpx.Client, path: str, **kwargs: Any) -> httpx.Response:
    return _request(client, "GET", path, **kwargs)


def _post(client: httpx.Client, path: str, **kwargs: Any) -> httpx.Response:
    return _request(client, "POST", path, **kwargs)


def _delete(client: httpx.Client, path: str, **kwargs: Any) -> httpx.Response:
    return _request(client, "DELETE", path, **kwargs)


@click.group()
@click.option(
    "--api-url",
    envvar="PAOSCTL_API_URL",
    default=_DEFAULT_API_URL,
    show_default=True,
    help="Địa chỉ paosd (doc 04 §1 — CLI chỉ được nói chuyện qua HTTP này).",
)
@click.pass_context
def cli(ctx: click.Context, api_url: str) -> None:
    _use_utf8_output()
    ctx.obj = {"api_url": api_url}


def _use_utf8_output() -> None:
    """Windows chuyển hướng đầu ra theo bảng mã vùng (vd cp1258) làm chữ tiếng Việt ném
    UnicodeEncodeError — lệnh chết giữa chừng (nút tắt toàn bộ chạy lệnh này ở chế độ nền)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def _client(ctx: click.Context) -> httpx.Client:
    return httpx.Client(base_url=ctx.obj["api_url"], timeout=10.0)


@cli.command()
@click.argument("text")
@click.option("--timeout", default=30.0, show_default=True, help="Giây tối đa chờ job chạy xong.")
@click.pass_context
def run(ctx: click.Context, text: str, timeout: float) -> None:
    """Chạy agent tóm tắt trên TEXT, chờ tới khi xong (doc 13 M0 golden path)."""
    with _client(ctx) as client:
        resp = _post(
            client,
            "/v1/jobs",
            json={
                "intent": "summarize",
                "spec": {"text": text},
                "name": "cli-summarize",
                "workflow_ref": _SUMMARIZE_WORKFLOW_REF,
            },
        )
        body = resp.json()
        pid = body["pid"]
        click.echo(f"Đã tạo process pid={pid} ({body['process_id']})")

        deadline = time.monotonic() + timeout
        state = "CREATED"
        while time.monotonic() < deadline:
            state = _get(client, f"/v1/processes/{pid}").json()["state"]
            if state in _TERMINAL_STATES:
                break
            time.sleep(0.1)

    if state == "SUCCEEDED":
        click.echo(f"✓ Hoàn tất — xem chi tiết: paosctl explain {pid}")
    elif state in _TERMINAL_STATES:
        click.echo(f"✗ Kết thúc với trạng thái {state} — xem chi tiết: paosctl explain {pid}")
        raise SystemExit(1)
    else:
        click.echo(f"Chưa xong sau {timeout}s (state={state}) — thử lại: paosctl status {pid}")
        raise SystemExit(1)


@cli.command("video")
@click.argument("text")
@click.option("--timeout", default=900.0, show_default=True, help="Giây chờ tối đa.")
@click.option("--open", "open_folder", is_flag=True, help="Mở thư mục chứa video khi xong.")
@click.pass_context
def video(ctx: click.Context, text: str, timeout: float, open_folder: bool) -> None:
    """Tạo video từ một đoạn nội dung/ý tưởng: kịch bản -> ảnh -> giọng đọc -> phụ đề -> .mp4."""
    with _client(ctx) as client:
        job = {"intent": "video.create", "spec": {"text": text}, "name": f"video: {text[:40]}"}
        created = _post(client, "/v1/jobs", json=job).json()
        click.echo(f"→ Đã giao việc PID {created['pid']}, đang dựng (1-3 phút)…")
        deadline = time.monotonic() + timeout
        state = ""
        while time.monotonic() < deadline:
            state = _get(client, f"/v1/processes/{created['pid']}").json()["state"]
            if state in _TERMINAL_STATES:
                break
            time.sleep(1.0)
        if state != "SUCCEEDED":
            raise click.ClickException(f"Việc kết thúc ở trạng thái {state or 'chưa xong'}.")
        arts = _get(client, "/v1/artifacts", params={"process_id": created["process_id"]}).json()
        vids = [a for a in arts if a["type"] == "video"]
        if not vids:
            raise click.ClickException("Việc xong nhưng không có video.")
        info = _get(client, f"/v1/artifacts/{vids[0]['artifact_id']}").json()
        click.echo(f"✓ Video: {info['abs_path']}")
        if vids[0]["mime"] != "video/mp4":
            click.echo("  (đây mới là bản mô tả — chạy `paosctl media status` để xem còn thiếu gì)")
        if open_folder:
            _post(client, "/v1/open-folder", json={"artifact_id": vids[0]["artifact_id"]})


@cli.group("media")
def media_group() -> None:
    """Công cụ dựng video thật trên máy: ffmpeg, giọng đọc Piper, Ollama (viết kịch bản)."""


_CUTOUT_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx"
_CUTOUT_MD5 = "c09ddc2e0104f800e3e1bb4652583d1f"


def _cutout_model() -> Path | None:
    from apps.paosd import config  # noqa: PLC0415
    from providers.local_studio.cutout import model_path  # noqa: PLC0415

    config.apply_to_environment(config.resolve())
    return model_path()


def _download_cutout_model() -> None:
    """Tải mô hình tách người (176 MB) cạnh thư mục dữ liệu đã cấu hình, đối chiếu mã kiểm."""
    from apps.paosd import config  # noqa: PLC0415
    from providers.local_studio.cutout import MODEL_FILE  # noqa: PLC0415

    cfg = config.resolve()
    base = Path.home() / ".paos" if cfg.sources["data_dir"] == "default" else cfg.data_dir.parent
    target = base / "models" / "cutout" / MODEL_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    digest = hashlib.md5(usedforsecurity=False)
    with httpx.stream("GET", _CUTOUT_URL, follow_redirects=True, timeout=120) as response:
        response.raise_for_status()
        with partial.open("wb") as out:
            for chunk in response.iter_bytes(1024 * 1024):
                digest.update(chunk)
                out.write(chunk)
    if digest.hexdigest() != _CUTOUT_MD5:
        partial.unlink()
        raise click.ClickException("Mô hình tách người tải về sai mã kiểm — thử lại")
    partial.replace(target)


def _media_status() -> list[tuple[str, bool, str]]:
    from providers import media_common as mc  # noqa: PLC0415
    from providers.local_tts import adapter as tts  # noqa: PLC0415

    ollama_up = False
    try:
        ollama_up = httpx.get("http://localhost:11434/api/tags", timeout=2).status_code == 200  # noqa: PLR2004
    except httpx.HTTPError:
        pass
    return [
        ("ffmpeg (dựng video)", mc.find_tool("ffmpeg") is not None, "winget install Gyan.FFmpeg"),
        ("font hệ thống (chữ trên ảnh/phụ đề)", mc.find_font() is not None, "đặt PAOS_FONT"),
        ("thư viện dựng hình (skia, moderngl, opencv)", _studio_libs(), "paosctl media setup"),
        ("mô hình tách người (u2net, 176 MB)", _cutout_model() is not None, "paosctl media setup"),
        ("piper-tts (giọng đọc)", tts._piper_available(), "pip install piper-tts + tải giọng Việt"),
        (
            "Ollama (viết kịch bản)",
            ollama_up,
            "winget install Ollama.Ollama; ollama pull qwen2.5:3b",
        ),
    ]


_STUDIO_PACKAGES = ("skia-python", "moderngl", "pillow", "opencv-python-headless", "numpy")


def _studio_libs() -> bool:
    return all(importlib.util.find_spec(m) for m in ("skia", "moderngl", "PIL", "cv2", "numpy"))


@media_group.command("status")
def media_status() -> None:
    """Kiểm tra máy đã đủ công cụ dựng video thật chưa."""
    ok = True
    for name, good, hint in _media_status():
        click.echo(f"{'✓' if good else '✗'} {name}" + ("" if good else f"   → {hint}"))
        ok = ok and good
    click.echo(
        "\nĐủ bộ — video sẽ có hình, tiếng, phụ đề thật."
        if ok
        else "\nThiếu: chạy `paosctl media setup`."
    )


@media_group.command("setup")
@click.option(
    "--model", default="qwen2.5:3b", show_default=True, help="Model Ollama để viết kịch bản."
)
def media_setup(model: str) -> None:
    """Cài những gì còn thiếu (winget/pip/ollama). Tải vài trăm MB tới vài GB — cần mạng một lần."""
    if sys.platform == "darwin":  # bộ cài của Mac lo hết, chạy lại chỉ cài phần thiếu (ADR-0081)
        raise click.ClickException("Trên Mac hãy chạy: paos update")
    from providers import media_common as mc  # noqa: PLC0415

    steps: list[tuple[str, list[str]]] = []
    if mc.find_tool("ffmpeg") is None:
        steps.append(
            (
                "ffmpeg",
                [
                    "winget",
                    "install",
                    "-e",
                    "--id",
                    "Gyan.FFmpeg",
                    "--silent",
                    "--accept-package-agreements",
                    "--accept-source-agreements",
                ],
            )
        )
    steps.append(("piper-tts", [sys.executable, "-m", "pip", "install", "piper-tts"]))
    if not _studio_libs():
        steps.append(
            ("thư viện dựng hình", [sys.executable, "-m", "pip", "install", *_STUDIO_PACKAGES])
        )
    voice_dir = Path.home() / ".paos" / "models" / "piper"
    voice_dir.mkdir(parents=True, exist_ok=True)
    if not list(voice_dir.glob("*.onnx")):
        steps.append(
            (
                "giọng Việt",
                [
                    sys.executable,
                    "-m",
                    "piper.download_voices",
                    "vi_VN-vais1000-medium",
                    "--data-dir",
                    str(voice_dir),
                ],
            )
        )
    if shutil.which("ollama") is None:
        steps.append(
            (
                "Ollama",
                [
                    "winget",
                    "install",
                    "-e",
                    "--id",
                    "Ollama.Ollama",
                    "--silent",
                    "--accept-package-agreements",
                    "--accept-source-agreements",
                ],
            )
        )
    steps.append((f"model {model}", ["ollama", "pull", model]))
    if _cutout_model() is None:
        click.echo("→ Tải mô hình tách người (176 MB)…")
        try:
            _download_cutout_model()
            click.echo("  ✓ xong")
        except (httpx.HTTPError, OSError) as exc:
            click.echo(f"  ✗ lỗi: {exc}")
    for name, cmd in steps:
        click.echo(f"→ Cài {name}…")
        try:
            code = subprocess.run(cmd, check=False).returncode  # noqa: S603
        except FileNotFoundError:
            code = 127
        click.echo(
            f"  {'✓ xong' if code == 0 else f'✗ lỗi (mã {code}) — chạy lại lệnh trên bằng tay'}"
        )
    click.echo("\nKiểm tra lại: paosctl media status")


@cli.group("ai")
def ai_group() -> None:
    """Người mẫu AI mặc thử đồ, chạy trên máy: kiểm tra và cài (ADR-0047)."""


def _ai_dir() -> Path:
    from apps.paosd import config  # noqa: PLC0415
    from providers import media_common as mc  # noqa: PLC0415

    config.apply_to_environment(config.resolve())
    return mc.ai_dir()


@ai_group.command("status")
def ai_status() -> None:
    """Đã cài người mẫu AI chưa."""
    from providers.local_tryon import install  # noqa: PLC0415

    root = _ai_dir()
    ready = install.installed(root)
    click.echo(f"thư mục: {root}")
    click.echo("✓ Người mẫu AI sẵn sàng" if ready else "✗ Chưa cài — chạy `paosctl ai setup`")


@ai_group.command("setup")
def ai_setup() -> None:
    """Tải và cài (khoảng 8,5 GB, cần GPU NVIDIA hoặc nhiều RAM). Chạy lại được, tải tiếp."""
    from providers.local_tryon import install  # noqa: PLC0415

    if sys.platform != "win32":
        raise click.ClickException("Bộ mặc thử cần máy Windows có card NVIDIA")
    root = _ai_dir()
    if not (root / "weights" / ".ok").is_file():
        root = Path.home() / ".paos" / "ai" if not root.is_dir() else root
    try:
        install.install(root, click.echo)
    except (RuntimeError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc


@cli.group("art")
def art_group() -> None:
    """Tranh nhân vật của bạn: gói lại để mang sang máy khác, nhận gói ở máy mới (ADR-0081)."""


@art_group.command("pack")
@click.argument("out", type=click.Path(path_type=Path), required=False)
def art_pack(out: Path | None) -> None:
    """Gói tranh nhân vật thành một tệp zip, mặc định để ở màn hình nền."""
    from providers.local_toon import artpack  # noqa: PLC0415

    _ai_dir()
    home = Path.home()
    desks = [d for d in (home / "OneDrive" / "Desktop", home / "Desktop") if d.is_dir()]
    target = out or (desks or [home])[0] / f"{artpack.NAME}.zip"
    try:
        count = artpack.pack(target)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"✓ Đã gói {count} tệp vào {target}")


@art_group.command("add")
@click.argument("source", type=click.Path(exists=True, path_type=Path))
def art_add(source: Path) -> None:
    """Nhận tranh nhân vật từ tệp zip, thư mục, hoặc một bảng tranh PNG."""
    from providers.local_toon import artpack  # noqa: PLC0415

    _ai_dir()
    try:
        count = artpack.add(source)
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"✓ Đã nhận {count} tệp tranh nhân vật")


@cli.command("stop")
@click.option("--restart", is_flag=True, help="Dừng rồi tự chạy lại ngay.")
@click.pass_context
def stop(ctx: click.Context, restart: bool) -> None:
    """Tắt PAOS (paosd) êm ái: chờ việc đang ghi xong rồi mới thoát. Mở lại bằng `paosctl app`."""
    url = ctx.obj["api_url"]
    if not _daemon_alive(url):
        click.echo("paosd không chạy — không có gì để tắt.")
        return
    with _client(ctx) as client:
        _post(client, "/v1/restart", params={"stop_only": str(not restart).lower()})
    if restart:
        click.echo("✓ Đang khởi động lại paosd…")
        return
    for _ in range(40):
        time.sleep(0.25)
        if not _daemon_alive(url):
            click.echo("✓ Đã tắt PAOS. Bật lại: paosctl app")
            return
    raise click.ClickException("paosd chưa tắt sau 10s — thử lại, hoặc đóng tiến trình python.")


@cli.command("killall")
@click.option("--keep-ollama", is_flag=True, help="Giữ Ollama chạy (nếu việc khác còn dùng).")
@click.option("--dry-run", is_flag=True, help="Chỉ liệt kê những gì sẽ bị tắt.")
def killall(keep_ollama: bool, dry_run: bool) -> None:
    """Tắt TOÀN BỘ PAOS: mọi paosd ở mọi cổng, ffmpeg/Piper đang chạy và Ollama."""
    from apps.paosd import killswitch  # noqa: PLC0415

    targets = killswitch.select_targets(
        killswitch.list_processes(), os.getpid(), ollama=not keep_ollama
    )
    if not targets:
        click.echo("Không có gì đang chạy.")
        return
    for p in targets:
        click.echo(f"  {'sẽ tắt' if dry_run else 'tắt'} PID {p.pid} {p.name}")
    if dry_run:
        return
    left = killswitch.kill(targets)
    if left:
        raise click.ClickException(
            f"Còn {len(left)} tiến trình chưa tắt được: {[p.pid for p in left]}"
        )
    click.echo("✓ Đã tắt toàn bộ PAOS. Bật lại: paosctl app")


@cli.group("config")
def config_group() -> None:
    """Xem/đổi nơi lưu dữ liệu và các đường dẫn (ADR-0038). Đổi xong cần khởi động lại paosd."""


@config_group.command("show")
def config_show() -> None:
    from apps.paosd import config  # noqa: PLC0415

    info = config.describe()
    click.echo(f"File cấu hình: {info['config_file']}\n")
    for it in info["items"]:
        click.echo(f"{it['key']:12} = {it['value'] or '(trống)'}   [{it['source']}]")
        click.echo(f"{'':12}   {it['description']}")
    click.echo("\nCác nơi dữ liệu thực sự nằm:")
    for name, path in info["derived"].items():
        click.echo(f"  {name:10} {path}")


@config_group.command("set")
@click.argument("key")
@click.argument("value")
def config_set(key: str, value: str) -> None:
    """Ví dụ: paosctl config set data_dir D:\\Dl\\PAOS\\DB"""
    from apps.paosd import config  # noqa: PLC0415

    try:
        path = config.write_file({key: value})
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"✓ Đã lưu vào {path}. Khởi động lại paosd để áp dụng.")


@config_group.command("reset")
@click.argument("key")
def config_reset(key: str) -> None:
    """Đưa một khóa về mặc định."""
    from apps.paosd import config  # noqa: PLC0415

    path = config.config_path()
    data = config.read_file()
    data.pop(key, None)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    click.echo(f"✓ '{key}' đã về mặc định.")


_START_TRIES = 120  # nửa giây một lần; lần đầu trên máy mới, nạp thư viện rất lâu
_APP_URL_DEFAULT = "http://127.0.0.1:8787"
_BROWSER_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)


def _daemon_alive(url: str) -> bool:
    try:
        return httpx.get(f"{url}/v1/health", timeout=1.5).json().get("status") == "ok"
    except (httpx.HTTPError, ValueError):
        return False


def _stale_daemon(url: str) -> bool:
    """paosd đang chạy bằng mã cũ hơn mã trên đĩa (hoặc cũ tới mức chưa báo phiên bản)."""
    from apps.paosd import build_id  # noqa: PLC0415

    return httpx.get(f"{url}/v1/health", timeout=1.5).json().get("build") != build_id.current()


def _replace_stale_daemon(url: str) -> None:
    """Nhờ paosd cũ tự tắt. Bản quá cũ không có lệnh tắt thì dừng và chỉ cách tắt tay."""
    click.echo("paosd đang chạy là BẢN CŨ — đang tắt để bật bản mới…")
    resp = httpx.post(f"{url}/v1/restart", params={"stop_only": "true"}, timeout=10)
    if resp.is_success:
        for _ in range(40):
            time.sleep(0.5)
            if not _daemon_alive(url):
                return
    port = url.rsplit(":", 1)[-1]
    raise click.ClickException(
        "Không tắt được paosd cũ. Tắt tay bằng lệnh PowerShell sau rồi chạy lại `paosctl app`:\n"
        f"  Stop-Process -Id (Get-NetTCPConnection -LocalPort {port} -State Listen).OwningProcess"
    )


def _ensure_ollama() -> None:
    """`killall` tắt cả Ollama — bật lại khi mở app, nếu không kịch bản sẽ rơi về bản giả lập."""
    from apps.paosd import killswitch  # noqa: PLC0415

    if os.environ.get("PAOS_STUB_ONLY", "") not in ("", "0"):
        return  # chế độ giả lập (test): không đụng tới Ollama của máy
    try:
        httpx.get("http://localhost:11434/api/tags", timeout=1.5)
    except httpx.HTTPError:
        if killswitch.start_ollama():
            click.echo("Đang bật Ollama…")


def _spawn_daemon(url: str) -> bool:
    """Chạy paosd tách rời; True khi nó đã trả lời."""
    subprocess.Popen(
        [sys.executable, "-m", "apps.paosd"],
        creationflags=0x00000008 | 0x00000200 if sys.platform == "win32" else 0,  # DETACHED | GROUP
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        start_new_session=sys.platform != "win32",  # đóng Terminal không kéo PAOS tắt theo
    )
    for _ in range(_START_TRIES):
        time.sleep(0.5)
        if _daemon_alive(url):
            return True
    return False


def start_in_background() -> None:
    """Lúc đăng nhập Windows: không cửa sổ, không in gì (scripts/paos_start.pyw)."""
    url = _default_api_url()
    if not _daemon_alive(url):
        _ensure_ollama()
        _spawn_daemon(url)


@cli.command("autostart")
@click.argument("mode", type=click.Choice(["on", "off", "status"]))
def autostart_command(mode: str) -> None:
    """Tự bật PAOS khi đăng nhập máy."""
    from apps.paosd import autostart  # noqa: PLC0415

    now = autostart.status() if mode == "status" else autostart.turn(mode == "on")
    text = "đang bật" if now["on"] else "đang tắt"
    click.echo(f"Tự bật cùng máy: {text}" + (" (trỏ sai chỗ, bật lại)" if now["stale"] else ""))


@cli.group()
def approval() -> None:
    """Việc đang chờ bạn duyệt."""


@approval.command("list")
@click.pass_context
def approval_list(ctx: click.Context) -> None:
    """Liệt kê yêu cầu đang chờ."""
    with _client(ctx) as client:
        for item in _get(client, "/v1/approvals").json():
            click.echo(f"{item['approval_id']}  PID {item['pid']} {item['job']}: {item['title']}")


@approval.command("decide")
@click.argument("approval_id")
@click.option("--approve/--deny", required=True, default=None, help="Đồng ý hoặc từ chối.")
@click.option("--note", default="", help="Lý do.")
@click.pass_context
def approval_decide(ctx: click.Context, approval_id: str, approve: bool, note: str) -> None:
    """Duyệt hoặc từ chối một yêu cầu."""
    with _client(ctx) as client:
        body = {"approved": approve, "note": note}
        made = _post(client, f"/v1/approvals/{approval_id}", json=body).json()
    click.echo(f"✓ {'Đã duyệt' if approve else 'Đã từ chối'}: {made['title']}")


@cli.command("app")
@click.option(
    "--browser/--window", default=False, help="Mở trong trình duyệt thường thay vì cửa sổ app."
)
@click.pass_context
def open_app(ctx: click.Context, browser: bool) -> None:
    """Mở giao diện PAOS (khởi động paosd nếu chưa chạy). Mặc định: cửa sổ app riêng, không thanh
    địa chỉ — dùng Edge/Chrome có sẵn ở chế độ `--app`, không cài thêm gì. Mọi thứ chỉ ở máy bạn."""
    url = ctx.obj["api_url"]
    if _daemon_alive(url) and _stale_daemon(url):
        _replace_stale_daemon(url)
    _ensure_ollama()
    if not _daemon_alive(url):
        click.echo("paosd chưa chạy — đang khởi động…")
        if not _spawn_daemon(url):
            click.echo("✗ paosd không lên được sau 60s — chạy `python -m apps.paosd` để xem lỗi.")
            raise SystemExit(1)
    exe = next((c for c in _BROWSER_CANDIDATES if Path(c).is_file()), None)
    if exe and not browser:
        subprocess.Popen(  # noqa: S603
            [exe, f"--app={url}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=sys.platform != "win32",
        )
        click.echo(f"✓ Đã mở cửa sổ PAOS ({url})")
    else:
        webbrowser.open(url)
        click.echo(f"✓ Đã mở {url} trong trình duyệt")


_DEMO_TEXTS = (
    "PAOS là hệ điều hành AI cá nhân chạy cục bộ. Nó dùng Python, FastAPI và SQLite để lưu mọi thứ "
    "trên máy của bạn, không gửi dữ liệu ra ngoài.",
    "Để tăng tốc truy vấn trong MongoDB, hãy tạo compound index và đặt trường so sánh bằng trước "
    "trường khoảng. Redis có thể làm bộ đệm phía trước.",
    "Docker giúp đóng gói ứng dụng cùng môi trường. Với dữ liệu quan trọng, hãy sao lưu "
    "volume định kỳ và kiểm tra việc khôi phục.",
)


@cli.command()
@click.option("--timeout", default=60.0, show_default=True)
@click.pass_context
def demo(ctx: click.Context, timeout: float) -> None:
    """Nạp DỮ LIỆU MẪU để giao diện có gì để xem: vài việc tóm tắt, vài mục bộ nhớ (kể cả một mục L4
    đã hết hạn để thấy TTL). Mọi mục mẫu có chữ [demo]. Chỉ thêm, không xóa/sửa dữ liệu hiện có."""
    now = datetime.now(UTC)
    items = [
        {
            "tier": "L3",
            "kind": "preference",
            "key": "demo.pref.duration_sec",
            "content": "[demo] Video ngắn ~60 giây",
            "confidence": 0.8,
        },
        {
            "tier": "L3",
            "kind": "preference",
            "key": "demo.pref.language",
            "content": "[demo] Ưu tiên tiếng Việt",
            "confidence": 0.9,
        },
        {
            "tier": "L4",
            "kind": "web_snippet",
            "key": "https://docs.example/demo-con-han",
            "content": "[demo] Đoạn trích còn hạn 3 ngày",
            "expires_at": (now + timedelta(days=3)).isoformat(),
        },
        {
            "tier": "L4",
            "kind": "web_snippet",
            "key": "https://docs.example/demo-het-han",
            "content": "[demo] Đoạn trích ĐÃ hết hạn (sẽ bị dọn khi khởi động lại)",
            "expires_at": (now - timedelta(days=1)).isoformat(),
        },
    ]
    with _client(ctx) as client:
        _post(client, "/v1/memory/import", json={"items": items})
        pids = []
        for i, text in enumerate(_DEMO_TEXTS, start=1):
            body = {
                "intent": "summarize",
                "spec": {"text": text},
                "name": f"[demo] tóm tắt {i}",
                "workflow_ref": _SUMMARIZE_WORKFLOW_REF,
            }
            pids.append(_post(client, "/v1/jobs", json=body).json()["pid"])
        video = {
            "intent": "video.create",
            "spec": {"text": "Giới thiệu PAOS: trợ lý AI chạy hoàn toàn trên máy của bạn."},
            "name": "[demo] video giới thiệu PAOS",
        }
        pids.append(_post(client, "/v1/jobs", json=video).json()["pid"])
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            states = [_get(client, f"/v1/processes/{pid}").json()["state"] for pid in pids]
            if all(st in _TERMINAL_STATES for st in states):
                break
            time.sleep(0.3)
    click.echo(
        f"✓ Đã nạp dữ liệu mẫu ({len(items)} mục nhớ, {len(pids)} việc). Mở giao diện: paosctl app"
    )


@cli.command()
@click.argument("topic")
@click.option("--timeout", default=60.0, show_default=True, help="Giây tối đa chờ nghiên cứu xong.")
@click.pass_context
def research(ctx: click.Context, topic: str, timeout: float) -> None:
    """Nghiên cứu TOPIC (UC3): dùng lại tri thức đã có, chỉ tìm mới khi chưa biết.
    Cần cài plugin: `paosctl plugin install plugins/paos_research`."""
    with _client(ctx) as client:
        body = _post(
            client,
            "/v1/jobs",
            json={"intent": "research.topic", "spec": {"topic": topic}, "name": "research"},
        ).json()
        pid = body["pid"]
        click.echo(f"Đã tạo process pid={pid}")
        deadline = time.monotonic() + timeout
        state = "CREATED"
        while time.monotonic() < deadline:
            state = _get(client, f"/v1/processes/{pid}").json()["state"]
            if state in _TERMINAL_STATES:
                break
            time.sleep(0.2)
    if state == "SUCCEEDED":
        click.echo(f'✓ Xong — xem tri thức: paosctl knowledge search "{topic}"')
        return
    click.echo(f"✗ Trạng thái {state} — xem: paosctl explain {pid}")
    raise SystemExit(1)


@cli.command()
@click.argument("pid", type=int)
@click.pass_context
def cost(ctx: click.Context, pid: int) -> None:
    """Chi phí của một Process — từng dòng cost_entries, tổng chỉ cộng dòng THỰC (UX-03/04)."""
    with _client(ctx) as client:
        body = _get(client, f"/v1/processes/{pid}/cost").json()
    if not body["entries"]:
        click.echo("(chưa có dòng chi phí nào)")
    for e in body["entries"]:
        kind = "ước tính" if e["estimated"] else "thực"
        click.echo(
            f"  {e['provider_id'] or '-'}  {e['capability'] or '-'}  {e['amount']} "
            f"{e['currency']}  [{kind}]"
        )
    click.echo(f"Tổng thực: {body['total']} {body['currency']}")


@cli.command()
@click.option("--process-id", default=None, help="Chỉ liệt kê artifact của process này.")
@click.option("--limit", default=50, show_default=True, type=int)
@click.pass_context
def artifacts(ctx: click.Context, process_id: str | None, limit: int) -> None:
    """Liệt kê artifact (mới nhất trước), kèm bản gốc mà nó thay thế (UX-04)."""
    params: dict[str, Any] = {"limit": limit}
    if process_id:
        params["process_id"] = process_id
    with _client(ctx) as client:
        items = _get(client, "/v1/artifacts", params=params).json()
    if not items:
        click.echo("(chưa có artifact nào)")
    for a in items:
        sup = f"  thay thế {a['supersedes']}" if a["supersedes"] else ""
        click.echo(f"{a['artifact_id']}  {a['type']:<10} {a['path']}{sup}")


@cli.command()
@click.option("--state", default=None, help="Lọc theo trạng thái, vd RUNNING.")
@click.pass_context
def ps(ctx: click.Context, state: str | None) -> None:
    """Liệt kê process."""
    with _client(ctx) as client:
        params = {"state": state} if state else {}
        processes = _get(client, "/v1/processes", params=params).json()

    if not processes:
        click.echo("(không có process nào)")
        return
    click.echo(f"{'PID':<8}{'STATE':<12}{'NAME':<20}{'WORKFLOW_REF':<30}STARTED_AT")
    for p in processes:
        click.echo(
            f"{p['pid']:<8}{p['state']:<12}{p['name']:<20}{p['workflow_ref']:<30}"
            f"{p['started_at'] or '-'}"
        )


@cli.command()
@click.argument("pid", type=int)
@click.pass_context
def status(ctx: click.Context, pid: int) -> None:
    """Chi tiết một process."""
    with _client(ctx) as client:
        p = _get(client, f"/v1/processes/{pid}").json()
    for key in (
        "process_id",
        "pid",
        "job_id",
        "name",
        "workflow_ref",
        "state",
        "progress",
        "started_at",
        "ended_at",
        "error_code",
    ):
        click.echo(f"{key}: {p[key]}")


@cli.command()
@click.argument("pid", type=int)
@click.option(
    "--decisions", is_flag=True, help="In thêm Decision Record (doc 06 §1.1/§2.1, P-M6-3)."
)
@click.pass_context
def explain(ctx: click.Context, pid: int, decisions: bool) -> None:
    """Dựng trace của một process HOÀN TOÀN từ event log (doc 19 P-M0-5, R17)."""
    with _client(ctx) as client:
        body = _get(client, f"/v1/processes/{pid}/explain").json()

    click.echo(f"process {body['process_id']} (pid={body['pid']}) — state={body['state']}")
    for e in body["trace"]:
        payload = json.dumps(e["payload"], ensure_ascii=False)
        click.echo(f"  [{e['ts']}] seq={e['seq']} {e['type']} {payload}")

    if decisions:
        click.echo("\nquyết định:")
        if not body["decisions"]:
            click.echo("  (chưa có Decision Record nào)")
        for d in body["decisions"]:
            click.echo(f"  [{d['created_at']}] {d['scope']} — {d['question']}")
            click.echo(f"    chosen: {d['chosen']}")
            click.echo(f"    rationale: {d['rationale']}")
            if d["candidates"]:
                click.echo(f"    candidates: {json.dumps(d['candidates'], ensure_ascii=False)}")


@cli.command()
@click.option("--month", default=None, help="YYYY-MM, mặc định tháng hiện tại.")
@click.pass_context
def report(ctx: click.Context, month: str | None) -> None:
    """Báo cáo tháng: đã tiêu bao nhiêu, tiết kiệm bao nhiêu nhờ local + cache
    (doc 06 §3.4, doc 13 M7 exit criteria, P-M7-3)."""
    with _client(ctx) as client:
        params = {"month": month} if month else {}
        body = _get(client, "/v1/reports/monthly", params=params).json()
    click.echo(f"Báo cáo tháng {body['year_month']} ({body['currency']})")
    click.echo(f"  Đã tiêu:          {body['total_spent']:.2f}")
    click.echo(f"  Tiết kiệm (cache): {body['saved_cache']:.2f}")
    click.echo(f"  Tiết kiệm (local): {body['saved_local']:.2f}")
    click.echo(f"  Tổng tiết kiệm:    {body['total_saved']:.2f}")


@cli.command()
@click.argument("pid", type=int)
@click.pass_context
def cancel(ctx: click.Context, pid: int) -> None:
    """Hủy một process đang chạy hoặc đang chờ trong hàng đợi (doc 19 P-M1-3b)."""
    with _client(ctx) as client:
        body = _post(client, f"/v1/processes/{pid}/cancel").json()
    click.echo(f"✓ Đã hủy pid={pid} — state={body['state']}")


@cli.group()
def events() -> None:
    """Xem event log."""


@events.command("tail")
@click.option("--pid", type=int, default=None, help="Chỉ xem event của một process.")
@click.option("--since-seq", type=int, default=0, show_default=True)
@click.option("--follow", "-f", is_flag=True, help="Tiếp tục theo dõi event mới.")
@click.pass_context
def events_tail(ctx: click.Context, pid: int | None, since_seq: int, follow: bool) -> None:
    """In event mới từ seq > --since-seq, tùy chọn --follow để chạy liên tục."""
    seq = since_seq
    with _client(ctx) as client:
        while True:
            params: dict[str, Any] = {"since_seq": seq}
            if pid is not None:
                params["pid"] = pid
            batch = _get(client, "/v1/events", params=params).json()
            for e in batch:
                payload = json.dumps(e["payload"], ensure_ascii=False)
                click.echo(f"[{e['ts']}] seq={e['seq']} {e['type']} {payload}")
                seq = e["seq"]
            if not follow:
                return
            time.sleep(0.5)


@events.command("dlq")
@click.pass_context
def events_dlq(ctx: click.Context) -> None:
    """Liệt kê event đã hết số lần thử, cần `events replay` thủ công (doc 19 P-M1-5)."""
    with _client(ctx) as client:
        rows = _get(client, "/v1/events/dead-letters").json()
    if not rows:
        click.echo("(không có event nào trong dead letter queue)")
        return
    for r in rows:
        click.echo(
            f"[{r['ts']}] {r['type']} -> subscriber={r['subscriber']} "
            f"attempts={r['attempts']} error={r['last_error']}"
        )


@events.command("replay")
@click.option("--from", "from_ts", required=True, help="Mốc thời gian bắt đầu (ISO 8601).")
@click.option("--to", "to_ts", required=True, help="Mốc thời gian kết thúc (ISO 8601).")
@click.option("--to-subscriber", required=True, help="Tên subscriber đã đăng ký trong daemon.")
@click.pass_context
def events_replay(ctx: click.Context, from_ts: str, to_ts: str, to_subscriber: str) -> None:
    """Giao lại event trong khoảng thời gian cho một subscriber (doc 19 P-M1-5b)."""
    with _client(ctx) as client:
        body = _post(
            client,
            "/v1/events/replay",
            json={"from_ts": from_ts, "to_ts": to_ts, "to_subscriber": to_subscriber},
        ).json()
    click.echo(f"✓ Đã giao lại {body['replayed']} event cho subscriber '{to_subscriber}'")


@cli.group()
def artifact() -> None:
    """Xem/sửa artifact (doc 08 §5, P-M4-3)."""


@artifact.command("show")
@click.argument("artifact_id")
@click.pass_context
def artifact_show(ctx: click.Context, artifact_id: str) -> None:
    """In nội dung 1 artifact text — dùng trước khi `artifact edit` để biết
    sửa gì (workspace/ nằm trên cùng máy, nhưng đi qua paosd cho nhất quán
    ADR-0025 thay vì đọc thẳng file)."""
    with _client(ctx) as client:
        body = _get(client, f"/v1/artifacts/{artifact_id}").json()
    click.echo(f"# {body['artifact_id']} ({body['type']}, {body['mime']}) — {body['path']}")
    click.echo(body["content"])


@artifact.command("edit")
@click.argument("artifact_id")
@click.argument("edited_file", type=click.Path(exists=True, dir_okay=False))
@click.pass_context
def artifact_edit(ctx: click.Context, artifact_id: str, edited_file: str) -> None:
    """Nộp bản đã tự tay sửa cho ARTIFACT_ID — ghi `edit_rate` (doc 08 §5,
    doc 13 M4 exit criteria). EDITED_FILE là file cục bộ bạn vừa sửa xong
    (vd sau khi `paosctl artifact show` rồi chỉnh trong editor riêng)."""
    with open(edited_file, encoding="utf-8") as f:
        edited_text = f.read()
    with _client(ctx) as client:
        resp = _post(client, f"/v1/artifacts/{artifact_id}/edited", json={"text": edited_text})
    body = resp.json()
    click.echo(f"✓ Đã ghi bản sửa {body['edited_artifact_id']} — edit_rate={body['edit_rate']:.1%}")


@cli.group()
def memory() -> None:
    """Xem ký ức đã lưu (doc 07, P-M5-1)."""


@memory.command("list")
@click.argument("tier")
@click.option("--limit", default=20, show_default=True)
@click.pass_context
def memory_list(ctx: click.Context, tier: str, limit: int) -> None:
    """Liệt kê ký ức theo tầng (L0-L4) — duyệt thô, không cần embed."""
    with _client(ctx) as client:
        items = _get(client, "/v1/memory", params={"tier": tier, "limit": limit}).json()
    if not items:
        click.echo(f"(không có ký ức nào ở tầng {tier})")
        return
    for it in items:
        click.echo(f"{it['memory_id']}  [{it['key'] or '-'}]  {it['content']}")


@memory.command("search")
@click.argument("query")
@click.option("--tier", default=None, help="Giới hạn tìm trong 1 tầng, vd L3.")
@click.pass_context
def memory_search(ctx: click.Context, query: str, tier: str | None) -> None:
    """Truy hồi lai (doc 07 §3): exact key + vector search + recency boost."""
    params: dict[str, Any] = {"q": query}
    if tier:
        params["tier"] = tier
    with _client(ctx) as client:
        items = _get(client, "/v1/memory", params=params).json()
    if not items:
        click.echo("(không tìm thấy ký ức nào phù hợp)")
        return
    for it in items:
        click.echo(f"{it['score']:.3f} [{it['matched_via']}] {it['content']}")


@memory.command("review")
@click.option("--tier", default="L3", show_default=True)
@click.pass_context
def memory_review(ctx: click.Context, tier: str) -> None:
    """Duyệt sở thích đã học (doc 07 §2.2) — gộp theo trạng thái áp dụng:
    auto_apply (>=0.75, PAOS tự dùng) · suggest (0.4-0.75, chỉ gợi ý) ·
    ignore (<0.4, bỏ qua). Mặc định hàng tuần theo doc 07 §2.2, ở đây chạy
    tay (doc 18 §8: consolidation chưa tự động hoá tới trước M7)."""
    with _client(ctx) as client:
        items = _get(client, "/v1/memory", params={"tier": tier, "limit": 200}).json()
    if not items:
        click.echo(f"(chưa có sở thích nào ở tầng {tier})")
        return
    groups: dict[str, list[dict[str, Any]]] = {"auto_apply": [], "suggest": [], "ignore": []}
    for it in items:
        groups.setdefault(it["promotion"], []).append(it)
    labels = {
        "auto_apply": "✓ Đang tự áp dụng",
        "suggest": "? Chỉ gợi ý (chưa đủ tin cậy)",
        "ignore": "· Bỏ qua (còn quá yếu)",
    }
    for status in ("auto_apply", "suggest", "ignore"):
        rows = groups[status]
        if not rows:
            continue
        click.echo(f"\n{labels[status]}")
        for it in rows:
            key = it["key"] or "-"
            click.echo(f"  {key:<20} {it['content']:<24} confidence={it['confidence']:.2f}")


@memory.command("show")
@click.argument("memory_id")
@click.pass_context
def memory_show(ctx: click.Context, memory_id: str) -> None:
    """Xem chi tiết 1 ký ức theo ID (doc 07 §6)."""
    with _client(ctx) as client:
        it = _get(client, f"/v1/memory/{memory_id}").json()
    click.echo(f"{it['memory_id']}  [{it['tier']}]  key={it['key'] or '-'}")
    click.echo(f"  content: {it['content']}")
    click.echo(f"  confidence={it['confidence']:.2f}  salience={it['salience']:.2f}")
    click.echo(f"  created_at={it['created_at']}  last_used_at={it['last_used_at'] or '-'}")


@memory.command("forget")
@click.argument("memory_id")
@click.option("--yes", "-y", is_flag=True, help="Bỏ qua xác nhận (dùng trong script).")
@click.pass_context
def memory_forget(ctx: click.Context, memory_id: str, yes: bool) -> None:
    """XÓA CỨNG THẬT 1 ký ức (doc 07 §6, ADR-0029) — KHÔNG qua Trash, KHÔNG
    khôi phục được. Đây là NGOẠI LỆ duy nhất với chính sách xóa mềm chung của
    PAOS (ADR-0012) — "quên" chỉ có nghĩa nếu dữ liệu THẬT SỰ biến mất ngay."""
    if not yes:
        with _client(ctx) as client:
            it = _get(client, f"/v1/memory/{memory_id}").json()
        click.echo(f"Sắp XÓA VĨNH VIỄN: {it['memory_id']} [{it['tier']}] {it['content']}")
        click.confirm("Không thể hoàn tác, không có Trash. Tiếp tục?", abort=True)
    with _client(ctx) as client:
        _delete(client, f"/v1/memory/{memory_id}")
    click.echo(f"✓ Đã quên {memory_id} — không thể khôi phục")


@cli.command("export")
@click.pass_context
def export_workspace(ctx: click.Context) -> None:
    """Xuất TOÀN BỘ workspace ra thư mục định dạng mở (JSON/JSONL/Markdown) — đọc được
    bằng tay, không cần PAOS (POR-01). Ghi vào workspace/exports/."""
    with _client(ctx) as client:
        body = _post(client, "/v1/workspace/export").json()
    click.echo(f"✓ Đã xuất -> {body['path']}")
    click.echo(
        f"  {body['memory_items']} ký ức · {body['artifact_files']} file artifact · "
        f"{sum(body['table_rows'].values())} dòng dữ liệu · {len(body['plugins'])} plugin"
    )
    click.echo("  Mở README.md trong thư mục đó để biết cách đọc bằng tay.")


@cli.command("import")
@click.argument("export_dir", type=click.Path(exists=True, file_okay=False))
@click.pass_context
def import_workspace(ctx: click.Context, export_dir: str) -> None:
    """Nạp lại memory, đồ thị tri thức, artifact từ 1 thư mục đã `paosctl export`.
    Không ghi đè dữ liệu có sẵn; lịch sử process/event KHÔNG nạp lại; plugin không tự cài."""
    with _client(ctx) as client:
        body = _post(
            client, "/v1/workspace/import", json={"source": str(Path(export_dir).resolve())}
        ).json()
    click.echo(f"✓ Đã nạp {body['memory_items']} ký ức, {body['artifact_files']} file artifact")
    for table, count in body["rows_added"].items():
        click.echo(f"  {table}: +{count} dòng mới")
    for note in body["skipped"]:
        click.echo(f"  ⚠ bỏ qua {note}")
    for plugin in body["plugins_not_installed"]:
        click.echo(
            f"  plugin '{plugin}' có trong bản xuất, cài bằng: paosctl plugin install <thư mục>"
        )


@memory.command("export")
@click.pass_context
def memory_export(ctx: click.Context) -> None:
    """Xuất toàn bộ memory ra JSON để tự soi/tự sửa (doc 07 §6) — THỦ CÔNG."""
    with _client(ctx) as client:
        body = _post(client, "/v1/memory/export").json()
    click.echo(f"✓ Đã xuất {body['count']} ký ức -> {body['path']}")


@memory.command("import")
@click.argument("json_file", type=click.Path(exists=True, dir_okay=False))
@click.pass_context
def memory_import(ctx: click.Context, json_file: str) -> None:
    """Nhập lại memory đã xuất (và có thể đã tự tay sửa) — doc 07 §6."""
    with open(json_file, encoding="utf-8") as f:
        items = json.load(f)
    with _client(ctx) as client:
        body = _post(client, "/v1/memory/import", json={"items": items}).json()
    click.echo(f"✓ Đã nhập {body['count']} ký ức từ {json_file}")


@cli.group()
def knowledge() -> None:
    """Xem Knowledge Graph cá nhân (doc 07 §4, P-M5-3)."""


@knowledge.command("list")
@click.option("--type", "node_type", default=None, help="Lọc theo loại node, vd Technology.")
@click.option("--limit", default=100, show_default=True)
@click.pass_context
def knowledge_list(ctx: click.Context, node_type: str | None, limit: int) -> None:
    """Liệt kê node — mới thấy gần đây trước."""
    with _client(ctx) as client:
        params: dict[str, Any] = {"limit": limit}
        if node_type:
            params["type"] = node_type
        nodes = _get(client, "/v1/knowledge/nodes", params=params).json()
    if not nodes:
        click.echo("(chưa có node nào trong Knowledge Graph)")
        return
    for n in nodes:
        click.echo(f"{n['node_id']}  [{n['type']}]  {n['label']}  confidence={n['confidence']:.2f}")


@knowledge.command("search")
@click.argument("topic")
@click.option("--limit", default=10, show_default=True, type=int)
@click.pass_context
def knowledge_search(ctx: click.Context, topic: str, limit: int) -> None:
    """Xem PAOS đã biết gì về một chủ đề (KG + cache L4 chưa hết hạn), kèm nguồn."""
    with _client(ctx) as client:
        body = _get(client, "/v1/knowledge/search", params={"topic": topic, "limit": limit}).json()
    if not body["matched_topics"]:
        click.echo(f"Chưa có tri thức nào về '{topic}'. Chạy: paosctl run research.topic")
        return
    click.echo("Chủ đề liên quan: " + ", ".join(t["label"] for t in body["matched_topics"]))
    for f in body["findings"]:
        click.echo(
            f"- {f['text']}  (độ tin cậy {f['confidence']:.2f}, lấy lúc {f['retrieved_at']})"
        )
        for s in f["sources"]:
            click.echo(f"    nguồn: {s.get('title') or s['url']} — {s['url']}")
    if body["snippets"]:
        click.echo(f"Đoạn trích còn hạn (L4): {len(body['snippets'])}")


@knowledge.command("show")
@click.argument("node_id")
@click.pass_context
def knowledge_show(ctx: click.Context, node_id: str) -> None:
    """1 node kèm mọi cạnh — trả lời "vì sao PAOS biết cái này" (provenance)."""
    with _client(ctx) as client:
        body = _get(client, f"/v1/knowledge/nodes/{node_id}").json()
    n = body["node"]
    click.echo(f"{n['node_id']} [{n['type']}] {n['label']} — confidence={n['confidence']:.2f}")
    if n["aliases"]:
        click.echo(f"  aliases: {', '.join(n['aliases'])}")
    click.echo(f"  first_seen={n['first_seen']}  last_seen={n['last_seen']}")
    if not body["edges"]:
        click.echo("  (chưa có cạnh nào)")
        return
    click.echo("  cạnh:")
    for e in body["edges"]:
        arrow = "->" if e["src"] == node_id else "<-"
        other = e["dst"] if e["src"] == node_id else e["src"]
        status = "" if e["invalidated_at"] is None else " [invalidated]"
        click.echo(
            f"    {arrow} {e['rel']} {arrow} {other}  confidence={e['confidence']:.2f}{status}"
        )


@knowledge.command("export")
@click.pass_context
def knowledge_export(ctx: click.Context) -> None:
    """Xuất toàn bộ KG ra `knowledge/graph.jsonld` (doc 07 §4.4) — THỦ CÔNG,
    không có lịch chạy tự động (doc 18 §8, chưa có scheduler infra tới M7)."""
    with _client(ctx) as client:
        body = _post(client, "/v1/knowledge/export").json()
    click.echo(f"✓ Đã xuất {body['node_count']} node, {body['edge_count']} cạnh -> {body['path']}")


@cli.group()
def plugin() -> None:
    """Cài/gỡ/bật/tắt plugin (doc 12 §2, doc 09 §2, ADR-0018, P-M8-2)."""


def _resolve_plugin_source(source: str) -> Path:
    """`source` là git URL → `git clone` về 1 thư mục tạm (paosctl chạy TRÊN
    máy người dùng, ADR-0011 — paosd KHÔNG bao giờ tự chạy `git clone`, giữ
    đúng "cài từ đường dẫn local luôn hoạt động dù không có mạng", doc 12 §6).
    `source` là đường dẫn local → dùng nguyên, không copy trước — `paosd` tự
    copy lúc install() thật."""
    if source.startswith(("http://", "https://", "git@", "ssh://")):
        tmp_dir = Path(tempfile.mkdtemp(prefix="paos-plugin-"))
        try:
            # S603/S607 — source do NGƯỜI DÙNG tự gõ trên CLI của chính họ;
            # "git" tra PATH có chủ đích (máy dev đã cài git thật, environment-baseline.md).
            subprocess.run(  # noqa: S603
                ["git", "clone", "--depth", "1", source, str(tmp_dir)],  # noqa: S607
                check=True,
                capture_output=True,
                text=True,
            )
        except subprocess.CalledProcessError as exc:
            click.echo(f"✗ git clone thất bại: {exc.stderr}")
            raise SystemExit(1) from exc
        return tmp_dir
    return Path(source).resolve()


@plugin.command("install")
@click.argument("source")
@click.option("--yes", "-y", is_flag=True, help="Bỏ qua xác nhận (dùng trong script).")
@click.pass_context
def plugin_install(ctx: click.Context, source: str, yes: bool) -> None:
    """Cài plugin từ đường dẫn local hoặc git URL — hiện TOÀN BỘ quyền yêu cầu
    trước khi cài (doc 09 §2 CONFIRM "Cài/bật plugin")."""
    local_path = _resolve_plugin_source(source)
    try:
        _install_from_path(ctx, local_path, yes)
    finally:
        if local_path != Path(source).resolve():  # bản clone tạm từ git URL — không để rác (POR-04)
            shutil.rmtree(local_path, onexc=_force_remove)


def _force_remove(func: Any, path: str, _exc: BaseException) -> None:
    """`.git/objects` là file chỉ-đọc trên Windows — gỡ cờ rồi xóa lại."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _install_from_path(ctx: click.Context, local_path: Path, yes: bool) -> None:
    with _client(ctx) as client:
        preview = _get(client, "/v1/plugins/inspect", params={"path": str(local_path)}).json()

    click.echo(
        f"{preview['plugin_id']} v{preview['version']} (paos_api={preview['paos_api_range']})"
    )
    if not preview["compatible"]:
        click.echo("✗ Không tương thích với phiên bản PAOS API hiện tại")
        raise SystemExit(1)

    perms = preview["permissions"]
    click.echo("Quyền yêu cầu:")
    click.echo(f"  fs.read:       {perms['fs']['read']}")
    click.echo(f"  fs.write:      {perms['fs']['write']}")
    click.echo(f"  network.allow: {perms['network']['allow']}")
    click.echo(f"  exec:          {perms['exec']}")
    click.echo(f"  spend:         {perms['spend']}")
    if not yes:
        click.confirm("Cấp toàn bộ quyền trên cho plugin này?", abort=True)

    with _client(ctx) as client:
        body = _post(client, "/v1/plugins", json={"path": str(local_path)}).json()
    click.echo(f"✓ Đã cài {body['plugin_id']} v{body['version']}")


@plugin.command("uninstall")
@click.argument("plugin_id")
@click.pass_context
def plugin_uninstall(ctx: click.Context, plugin_id: str) -> None:
    """Gỡ CODE plugin — KHÔNG xóa Project/Artifact plugin đã tạo (doc 12 §2)."""
    with _client(ctx) as client:
        _delete(client, f"/v1/plugins/{plugin_id}")
    click.echo(f"✓ Đã gỡ {plugin_id}")


@plugin.command("list")
@click.pass_context
def plugin_list(ctx: click.Context) -> None:
    with _client(ctx) as client:
        items = _get(client, "/v1/plugins").json()
    if not items:
        click.echo("(chưa cài plugin nào)")
        return
    for it in items:
        detail = f" — {it['detail']}" if it["detail"] else ""
        click.echo(f"{it['plugin_id']:<28}v{it['version']:<10}{it['status']}{detail}")


@plugin.command("enable")
@click.argument("plugin_id")
@click.pass_context
def plugin_enable(ctx: click.Context, plugin_id: str) -> None:
    with _client(ctx) as client:
        _post(client, f"/v1/plugins/{plugin_id}/enable")
    click.echo(f"✓ Đã bật {plugin_id}")


@plugin.command("disable")
@click.argument("plugin_id")
@click.argument("reason")
@click.pass_context
def plugin_disable(ctx: click.Context, plugin_id: str, reason: str) -> None:
    with _client(ctx) as client:
        _post(client, f"/v1/plugins/{plugin_id}/disable", json={"reason": reason})
    click.echo(f"✓ Đã tắt {plugin_id}: {reason}")


@cli.command()
@click.pass_context
def doctor(ctx: click.Context) -> None:
    """Kiểm paosd còn sống và trả đúng cấu trúc (R35 — không chỉ kiểm status code)."""
    api_url = ctx.obj["api_url"]
    with _client(ctx) as client:
        body = _get(client, "/v1/health").json()

    if body.get("status") != "ok":
        click.echo(f"✗ /v1/health trả cấu trúc không đúng: {body}")
        raise SystemExit(1)
    click.echo(f"✓ paosd OK tại {api_url}")
    with _client(ctx) as client:
        report = _get(client, "/v1/checkup").json()
    marks = {"ok": "✓", "warn": "⚠", "bad": "✗"}
    for item in report["items"]:
        fix = f" → {item['fix']}" if item["fix"] else ""
        click.echo(f"{marks[item['level']]} {item['name']}: {item['text']}{fix}")


@cli.group()
def backup() -> None:
    """Sao lưu và khôi phục dữ liệu (ADR-0061)."""


def _backup_store() -> tuple[Any, Any]:
    from apps.paosd import config  # noqa: PLC0415
    from apps.paosd.backup import BackupStore  # noqa: PLC0415

    cfg = config.resolve()
    return cfg, BackupStore(cfg.db_path, cfg.data_dir, cfg.backup_dir)


@backup.command("list")
def backup_list() -> None:
    """Liệt kê các bản sao lưu, mới nhất trước."""
    _cfg, store = _backup_store()
    items = store.list()
    for item in items:
        click.echo(f"{item['name']}  {item['bytes'] / 1e6:.1f} MB  {item['path']}")
    if not items:
        click.echo("Chưa có bản sao lưu nào. Tạo ngay: paosctl backup create")


@backup.command("create")
def backup_create() -> None:
    """Sao lưu ngay (paosd đang chạy cũng được)."""
    cfg, store = _backup_store()
    if not cfg.db_path.is_file():
        raise click.ClickException(f"Chưa có dữ liệu ở {cfg.db_path}")
    click.echo(f"✓ Đã sao lưu -> {store.create()['path']}")


@backup.command("restore")
@click.argument("name")
@click.option("--yes", is_flag=True, help="Không hỏi lại.")
@click.pass_context
def backup_restore(ctx: click.Context, name: str, yes: bool) -> None:
    """Khôi phục từ một bản sao lưu. Phải tắt paosd trước (paosctl stop)."""
    from apps.paosd.backup import BackupError  # noqa: PLC0415

    if _daemon_alive(ctx.obj["api_url"]):
        raise click.ClickException("paosd đang chạy. Tắt trước: paosctl stop")
    if not yes:
        click.confirm(
            f"Đưa dữ liệu về bản {name}? Dữ liệu hiện tại được cất riêng, không bị xóa.",
            abort=True,
        )
    _cfg, store = _backup_store()
    try:
        aside = store.restore(name)
    except BackupError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"✓ Đã khôi phục. Dữ liệu trước đó nằm ở {aside}")


@cli.group()
def trash() -> None:
    """Thùng rác: xem và lấy lại thứ đã xóa trong 30 ngày."""


@trash.command("list")
@click.pass_context
def trash_list(ctx: click.Context) -> None:
    """Liệt kê thứ đang nằm trong thùng rác."""
    with _client(ctx) as client:
        for item in _get(client, "/v1/trash").json():
            click.echo(f"{item['id']}  {item['at'][:16]}  {item['kind']:<10} {item['label']}")


@trash.command("restore")
@click.argument("item_id")
@click.pass_context
def trash_restore(ctx: click.Context, item_id: str) -> None:
    """Đưa một mục về chỗ cũ."""
    with _client(ctx) as client:
        body = _post(client, f"/v1/trash/{item_id}/restore").json()
    click.echo(f"✓ Đã khôi phục {body['label']}")


@cli.group()
def schedule() -> None:
    """Lịch chạy: hẹn giờ hoặc lặp lại (ADR-0062). Tạo lịch ở màn Công việc."""


@schedule.command("list")
@click.pass_context
def schedule_list(ctx: click.Context) -> None:
    """Liệt kê lịch và lần chạy gần nhất."""
    with _client(ctx) as client:
        for item in _get(client, "/v1/schedules").json():
            last = item["runs"][0]["state"] if item["runs"] else "chưa chạy"
            when = item["next_run_at"] or "—"
            click.echo(f"{item['schedule_id']}  {item['state']:<7} {when}  {item['name']} ({last})")


@schedule.command("cancel")
@click.argument("schedule_id")
@click.pass_context
def schedule_cancel(ctx: click.Context, schedule_id: str) -> None:
    """Hủy một lịch; lịch sử các lần chạy vẫn giữ."""
    with _client(ctx) as client:
        _post(client, f"/v1/schedules/{schedule_id}/cancel")
    click.echo(f"✓ Đã hủy {schedule_id}")


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
