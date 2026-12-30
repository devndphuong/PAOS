"""Một đường duy nhất để tạo việc, dùng chung cho API và bộ lập lịch (ADR-0062)."""

from __future__ import annotations

from typing import Any

from apps.paosd.decision_engine import DecisionEngine, WorkflowSelection
from apps.paosd.media_store import MediaStore
from kernel.process.manager import Process, ProcessManager


class JobLauncher:
    def __init__(
        self, manager: ProcessManager, decision_engine: DecisionEngine, media: MediaStore
    ) -> None:
        self._manager = manager
        self._decisions = decision_engine
        self._media = media

    async def check(
        self, *, intent: str, spec: dict[str, Any], workflow_ref: str | None
    ) -> tuple[dict[str, Any], str, WorkflowSelection | None]:
        """Kiểm file và chọn workflow. `MediaError`/`PaosError` nếu không chạy được."""
        resolved = self._media.resolve_spec(spec)
        if workflow_ref is not None:
            return resolved, workflow_ref, None
        # Thiếu workflow_ref -> Decision Engine chọn theo intent (doc 06 §1.1). Runner chỉ đi đường
        # DAG khi có tiền tố "workflow:"; Decision Record vẫn lưu dạng trần `<id>@<version>`.
        selection = await self._decisions.choose_workflow(intent=intent, spec=resolved)
        return resolved, f"workflow:{selection.chosen.ref}", selection

    async def launch(
        self,
        *,
        intent: str,
        spec: dict[str, Any],
        name: str,
        workflow_ref: str | None,
        priority: int,
        marker: dict[str, Any] | None = None,
    ) -> Process:
        resolved, ref, selection = await self.check(
            intent=intent, spec=spec, workflow_ref=workflow_ref
        )
        process = await self._manager.create(
            intent=intent,
            spec={**resolved, **(marker or {})},
            name=name,
            workflow_ref=ref,
            priority=priority,
        )
        if selection is not None:
            await self._decisions.record_selection(process.process_id, selection)
        return process
