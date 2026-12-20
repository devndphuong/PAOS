"""Flow Agent — chạy từng khối của quy trình theo thứ tự nối, gọi Capability tương ứng."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agents.flow.graph import ACTION_TYPES, GraphError, Node, parse
from sdk.agent import (
    AgentContext,
    AgentError,
    AgentManifest,
    Artifact,
    ExecResult,
    Plan,
    ReviewResult,
    ValidationResult,
    load_agent_manifest,
)
from sdk.provider import ErrorCode

_MANIFEST_PATH = Path(__file__).parent / "manifest.yaml"
_PHOTOS = {".png", ".jpg", ".jpeg", ".webp"}
_LABELS = {"cutout": "Tách nền", "boards": "Ảnh phong cách", "video": "Video"}
_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".mp4": "video/mp4"}


@dataclass(frozen=True)
class _Output:
    kind: str  # loại artifact: cutout | board | video
    name: str
    path: str = ""
    text: str = ""  # bản stub không có file


class FlowAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        try:
            parse(inputs.get("graph"))
        except GraphError as exc:
            return ValidationResult(ok=False, reason=str(exc))
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._nodes = parse(inputs.get("graph"))
        self._files: dict[str, str] = inputs.get("files") or {}
        return Plan(prompt="flow")

    def _image_paths(self, node: Node) -> list[str]:
        paths = []
        for name in node.data.get("images") or []:
            path = self._files.get(str(name), "")
            if Path(path).suffix.lower() not in _PHOTOS:
                raise AgentError(
                    ErrorCode.INVALID_INPUT,
                    f"'{name}' không phải ảnh trong kho",
                    hint="Chọn lại ảnh ở khối Ảnh",
                )
            paths.append(path)
        return paths

    async def execute(self, plan: Plan) -> ExecResult:
        values: dict[str, Any] = {}  # id khối -> danh sách ảnh, hoặc chữ
        outputs: list[_Output] = []
        warnings: list[str] = []
        steps = [n for n in self._nodes if n.type in ACTION_TYPES]
        done = 0
        for node in self._nodes:
            if node.type == "image":
                values[node.id] = self._image_paths(node)
            elif node.type == "text":
                values[node.id] = {
                    "title": str(node.data.get("title") or "")[:120],
                    "subtitle": str(node.data.get("subtitle") or "")[:200],
                }
            elif node.type in ACTION_TYPES:
                label = f"{_LABELS[node.type]} ({done + 1}/{len(steps)})"
                await self._ctx.progress(5.0 + 90.0 * done / len(steps), label)
                values[node.id] = await self._act(node, values, outputs, warnings)
                done += 1
        return ExecResult(data={"outputs": outputs, "warnings": warnings})

    async def _act(
        self,
        node: Node,
        values: dict[str, Any],
        outputs: list[_Output],
        warnings: list[str],
    ) -> list[str]:
        def images(port: str) -> list[str]:
            return [p for source in node.inputs.get(port, []) for p in values.get(source) or []]

        label = _LABELS[node.type]
        if node.type == "cutout":
            made = []
            for i, path in enumerate(images("image")):
                out = (await self._ctx.call("image.cutout@1", {"image": path}))["image"]
                name = f"{node.id}-{i + 1:02d}.png"
                outputs.append(
                    _Output("cutout", name, out.get("path", ""), out.get("placeholder_text", ""))
                )
                made.append(out.get("path") or path)
            if not made:
                raise AgentError(
                    ErrorCode.INVALID_INPUT, f"{label}: chưa nối ảnh", hint="Nối khối Ảnh vào"
                )
            return made

        outfits = images("outfit")
        if not outfits:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"{label}: chưa nối ảnh trang phục",
                hint="Nối khối Ảnh vào cổng 'Trang phục'",
            )
        payload: dict[str, Any] = {"outfits": outfits[:12]}
        person = images("model")  # cổng "Người mẫu"
        if person:
            payload["model"] = person[0]
        for source in node.inputs.get("text", [])[:1]:
            payload.update(values.get(source) or {})
        if node.type == "boards":
            result = await self._ctx.call("image.lookboard@1", payload)
            warnings.extend(result.get("meta", {}).get("warnings", []))
            made = []
            for item in result["images"]:
                name = f"{node.id}-{item['name']}"
                outputs.append(
                    _Output("board", name, item.get("path", ""), item.get("placeholder_text", ""))
                )
                if item.get("path"):
                    made.append(item["path"])
            return made
        payload["style"] = str(node.data.get("style") or "burst")
        payload["aspect"] = str(node.data.get("aspect") or "9:16")
        payload["seconds"] = min(30.0, max(5.0, float(node.data.get("seconds") or 9)))
        result = await self._ctx.call("video.lookbook@1", payload)
        warnings.extend(result.get("meta", {}).get("warnings", []))
        video = result["video"]
        outputs.append(
            _Output(
                "video",
                f"video-{node.id}.mp4",
                video.get("path", ""),
                video.get("placeholder_text", ""),
            )
        )
        return []

    async def review(self, result: ExecResult) -> ReviewResult:
        if not result.data["outputs"]:
            return ReviewResult(passed=False, reason="EMPTY_FLOW")
        return ReviewResult(passed=True)

    async def publish(self, result: ExecResult) -> list[Artifact]:
        artifacts = []
        for out in result.data["outputs"]:
            if out.path:
                mime = _MIME.get(Path(out.name).suffix.lower(), "application/octet-stream")
                artifacts.append(
                    await self._ctx.write_artifact_file(
                        out.kind, out.name, Path(out.path), mime=mime
                    )
                )
            else:
                artifacts.append(
                    await self._ctx.write_artifact(out.kind, f"{out.name}.txt", out.text)
                )
        await self._ctx.write_artifact(
            "report",
            "ket-qua.json",
            json.dumps(
                {"files": [o.name for o in result.data["outputs"]], **self._report(result)},
                ensure_ascii=False,
                indent=2,
            ),
            mime="application/json",
        )
        return artifacts

    def _report(self, result: ExecResult) -> dict[str, Any]:
        return {"warnings": list(dict.fromkeys(result.data["warnings"]))}

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL, "FlowAgent không hỗ trợ resume()", hint="Chạy lại quy trình"
        )
