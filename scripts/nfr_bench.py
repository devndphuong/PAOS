"""Đo NFR doc 11 (P-HARD-1) — công cụ dùng lại được, chạy lại sau mỗi đợt tối ưu.

    python scripts/nfr_bench.py <nhóm> --out <file.json> [--work <thư-mục-tạm>]

Nhóm: perf (PERF-01..05,07,08) · mem (PERF-06) · scale (SCL-01..05) · rel (REL-01/02) ·
static (MNT-01/08, UX-01, POR-04 quét mã). Mỗi phép đo ghi `{id, measured, threshold, ok, note}`;
`ok=None` nghĩa là KHÔNG đo được bằng script này (note nói vì sao) — không bao giờ bịa số.
Dữ liệu giả lập dùng SQL thô vào đúng schema thật (PRAGMA table_info) nên chỉ đo phần DB/truy vấn.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import aiosqlite
import httpx

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO))

from apps.paosd.wiring import build_daemon  # noqa: E402
from kernel.events.bus import EventBus  # noqa: E402
from kernel.events.types import EventType  # noqa: E402
from kernel.state.db import StateStore  # noqa: E402

Result = dict[str, Any]
_PC_PAYLOAD = {"pid": 1, "workflow_ref": "agent:x@1", "spec": {}, "priority": 5}


def p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]


def row(id_: str, measured: str, threshold: str, ok: bool | None, note: str = "") -> Result:
    return {"id": id_, "measured": measured, "threshold": threshold, "ok": ok, "note": note}


def log(msg: str) -> None:
    sys.stderr.write(msg + "\n")


# --------------------------------------------------------------------------- dữ liệu giả lập
async def bulk_insert(
    conn: aiosqlite.Connection,
    table: str,
    count: int,
    fill: dict[str, Any] | None = None,
    batch: int = 50_000,
) -> None:
    """Chèn `count` hàng vào bảng THẬT: cột bắt buộc điền mặc định theo kiểu, `fill` ghi đè
    (giá trị có thể là hàm của chỉ số hàng)."""
    fill = fill or {}
    cursor = await conn.execute(f"PRAGMA table_info({table})")
    cols = await cursor.fetchall()
    names = [c[1] for c in cols]
    placeholders = ",".join("?" * len(names))

    def value(col: Any, i: int) -> Any:
        name, ctype, notnull, default = col[1], col[2].upper(), col[3], col[4]
        if name in fill:
            f = fill[name]
            return f(i) if callable(f) else f
        if name.endswith("_id") or col[5]:  # khóa chính / id
            return f"{table}_{name}_{i}"
        if default is not None or not notnull:
            return None if default is None else eval(default)  # noqa: S307 — literal SQL đơn giản
        return 0 if "INT" in ctype or "REAL" in ctype else "x"

    for start in range(0, count, batch):
        rows = [tuple(value(c, i) for c in cols) for i in range(start, min(count, start + batch))]
        await conn.executemany(
            f"INSERT INTO {table}({','.join(names)}) VALUES({placeholders})", rows
        )
        await conn.commit()


async def open_scratch(work: Path, name: str) -> tuple[StateStore, Path]:
    db = work / name / ".paos" / "state.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    store = StateStore(db)
    await store.start()
    return store, db


async def raw(db: Path) -> aiosqlite.Connection:
    conn = await aiosqlite.connect(db)
    await conn.execute("PRAGMA journal_mode=WAL")
    await conn.execute("PRAGMA synchronous=OFF")  # chỉ cho nạp dữ liệu giả lập
    return conn


# --------------------------------------------------------------------------- PERF
async def _cold_child(ws: Path) -> None:
    """Tiến trình con của PERF-03: dựng daemon từ DB trống rồi tắt, in thời gian dựng."""
    t = time.perf_counter()
    daemon = await build_daemon(ws / ".paos" / "state.db", workspace_root=ws)
    sys.stdout.write(f"{time.perf_counter() - t}\n")
    await daemon.stop()


def perf03(work: Path) -> Result:
    times: list[float] = []
    for i in range(10):
        ws = work / f"cold{i}"
        ws.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()
        out = subprocess.run(  # noqa: S603
            [sys.executable, str(Path(__file__)), "cold", "--out", "-", "--work", str(ws)],
            capture_output=True,
            text=True,
            cwd=_REPO,
            env={**os.environ, "PYTHONPATH": str(_REPO)},
            check=False,
            timeout=60,
        )
        wall = time.perf_counter() - t0
        if out.returncode != 0:
            return row("PERF-03", "lỗi", "< 2s", None, out.stderr[-300:])
        times.append(wall)
    return row(
        "PERF-03",
        f"toàn tiến trình (gồm khởi động Python) trung vị {statistics.median(times):.2f}s, "
        f"max {max(times):.2f}s",
        "< 2s",
        max(times) < 2.0,
        "10 lần, workspace trống mỗi lần (DB lạnh + migration); chưa gồm uvicorn bind.",
    )


async def perf_group(work: Path) -> list[Result]:
    out: list[Result] = []
    ws = work / "perf"
    ws.mkdir(parents=True, exist_ok=True)
    daemon = await build_daemon(ws / ".paos" / "state.db", workspace_root=ws)
    transport = httpx.ASGITransport(app=daemon.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        log("perf: PERF-02")

        # PERF-02: publish -> handler bắt đầu chạy. 2 phép đo: event KHÔNG có subscriber thật nào
        # khác (chi phí thuần của bus, đúng định nghĩa doc 11) và event process.created (kèm chuỗi
        # subscriber thật chạy tuần tự trước handler đo: MemoryWriter, Runner...).
        async def measure(event_type: str, payload: dict[str, Any], sub_name: str) -> list[float]:
            lat: list[float] = []
            current = [0.0]

            async def handler(env: Any) -> None:
                lat.append((time.perf_counter() - current[0]) * 1000)

            daemon.events.subscribe(sub_name, event_type, handler)
            for i in range(300):
                current[0] = time.perf_counter()
                await daemon.events.publish(
                    event_type, "bench", payload, process_id=f"proc_b{i % 5}"
                )
                await asyncio.sleep(0)
            return lat

        bare = await measure(
            EventType.TASK_STARTED.value,
            {"task_id": "t", "step_id": "s", "attempt": 1},
            "bench_bare",
        )
        chain = await measure(EventType.PROCESS_CREATED.value, _PC_PAYLOAD, "bench_chain")
        out.append(
            row(
                "PERF-02",
                f"bus thuần (event không có subscriber khác): p95 {p95(bare):.1f}ms, trung vị "
                f"{statistics.median(bare):.1f}ms; kèm chuỗi subscriber thật của process.created: "
                f"p95 {p95(chain):.1f}ms",
                "< 20ms p95",
                p95(bare) < 20,
                "Số đo GỒM ghi SQLite durable-first (REL-01) + validate schema. Chuỗi "
                "subscriber thật (MemoryWriter ghi DB...) không phải chi phí bus nhưng cộng "
                "vào độ trễ người dùng thấy.",
            )
        )
        log("perf: PERF-01/08")

        # PERF-01/08: 8 Process song song qua đường chạy thật (stub provider)
        async def one(i: int) -> tuple[float, str]:
            t0 = time.perf_counter()
            body = {
                "intent": "summarize",
                "spec": {"text": "PAOS là hệ điều hành AI cá nhân chạy cục bộ. " * 5},
                "name": f"b{i}",
                "workflow_ref": "agent:summarize.agent@1",
            }
            pid = (await client.post("/v1/jobs", json=body)).json()["pid"]
            while time.perf_counter() - t0 < 60:
                state = (await client.get(f"/v1/processes/{pid}")).json()["state"]
                if state in {"SUCCEEDED", "FAILED", "CANCELLED"}:
                    return time.perf_counter() - t0, state
                await asyncio.sleep(0.02)
            return 60.0, "TIMEOUT"

        solo = await one(0)
        batch = await asyncio.gather(*[one(i) for i in range(1, 9)])
        states = [s for _, s in batch]
        out.append(
            row(
                "PERF-01",
                f"Process 1 agent (stub, provider ~0ms) hoàn tất "
                f"{solo[0] * 1000:.0f}ms [{solo[1]}]",
                "< 50ms/Task p95 (kernel, trừ provider)",
                None if solo[1] != "SUCCEEDED" else solo[0] < 0.05 * 6,
                "Không có span task:* để trừ span con (doc 11 cách đo) — chỉ có cận trên toàn "
                "Process, ~6 task/Process. Cần span trace thật để đo đúng định nghĩa.",
            )
        )
        out.append(
            row(
                "PERF-08",
                f"8 Process song song: {states.count('SUCCEEDED')}/8 SUCCEEDED, "
                f"{max(t for t, _ in batch):.2f}s",
                "≥ 8 Process",
                states.count("SUCCEEDED") == 8,
                "Provider stub; Process thật với GPU sẽ bị Energy Engine chặn trước khi tới 8.",
            )
        )

        log("perf: PERF-04")
        # PERF-04: đọc API cục bộ
        for path in ("/v1/health", "/v1/processes", "/v1/events?limit=50", "/v1/memory"):
            samples = []
            for _ in range(200):
                t = time.perf_counter()
                r = await client.get(path)
                samples.append((time.perf_counter() - t) * 1000)
                assert r.status_code < 500, (path, r.status_code)
            out.append(
                row(
                    f"PERF-04 {path}",
                    f"p95 {p95(samples):.1f}ms",
                    "< 100ms p95",
                    p95(samples) < 100,
                    "In-process ASGI (không gồm TCP loopback ~0.2ms).",
                )
            )

        log("perf: PERF-07")
        # PERF-07: explain Process 200 task
        proc = await daemon.manager.create(
            intent="bench", spec={}, name="big", workflow_ref="agent:summarize.agent@1"
        )
        for t in range(200):
            for et in (EventType.TASK_SCHEDULED, EventType.TASK_STARTED, EventType.TASK_COMPLETED):
                await daemon.events.publish(
                    et.value,
                    "bench",
                    {"task_id": f"task_{t}", "step_id": "s", "attempt": 1},
                    process_id=proc.process_id,
                )
        samples = []
        for _ in range(20):
            t = time.perf_counter()
            r = await client.get(f"/v1/processes/{proc.pid}/explain")
            samples.append(time.perf_counter() - t)
        out.append(
            row(
                "PERF-07",
                f"explain 200 task (600+ event): p95 {p95(samples) * 1000:.0f}ms",
                "< 1s",
                p95(samples) < 1.0,
                f"trace {len(r.json()['trace'])} event.",
            )
        )
    await daemon.stop()
    return out


async def perf06(work: Path) -> list[Result]:
    from sqlite_vec import serialize_float32

    store, db = await open_scratch(work, "mem")
    await store.stop()
    dim, total = 1024, 100_000
    rng = random.Random(7)
    blobs = [serialize_float32([rng.uniform(-1, 1) for _ in range(dim)]) for _ in range(500)]
    conn = await raw(db)
    import sqlite_vec

    await conn.enable_load_extension(True)
    await conn.load_extension(sqlite_vec.loadable_path())
    t0 = time.perf_counter()
    await bulk_insert(conn, "memory_items", total, {"tier": "L3", "memory_id": lambda i: f"m{i}"})
    cur = await conn.execute("PRAGMA table_info(memory_vectors)")
    vcols = [c[1] for c in await cur.fetchall()]
    emb = next(c for c in vcols if "emb" in c)
    await bulk_insert(
        conn,
        "memory_vectors",
        total,
        {"memory_id": lambda i: f"m{i}", emb: lambda i: blobs[i % 500]},
    )
    log(f"nạp {total} mục + vector {dim}d: {time.perf_counter() - t0:.0f}s")
    q = blobs[3]
    samples = []
    for _ in range(10):
        t = time.perf_counter()
        cur = await conn.execute(
            "SELECT mi.memory_id, vec_distance_cosine(mv.embedding, ?) AS d "
            "FROM memory_vectors mv JOIN memory_items mi ON mi.memory_id = mv.memory_id "
            "WHERE mi.tier = 'L3' ORDER BY d LIMIT 8",
            (q,),
        )
        await cur.fetchall()
        samples.append((time.perf_counter() - t) * 1000)
    await conn.close()
    return [
        row(
            "PERF-06",
            f"tìm vector brute-force {total} mục × {dim}d: p95 {p95(samples):.0f}ms "
            f"(trung vị {statistics.median(samples):.0f}ms)",
            "< 300ms p95 với 100k mục",
            p95(samples) < 300,
            "Chỉ phần DB (quét vector). Retrieval đầy đủ còn cộng embed câu hỏi (bge-m3) + rerank "
            "— chưa đo được vì máy dev không có Ollama.",
        )
    ]


# --------------------------------------------------------------------------- SCALE
async def scale(work: Path) -> list[Result]:
    out: list[Result] = []
    store, db = await open_scratch(work, "scale")
    await store.stop()
    conn = await raw(db)

    n_events = 5_000_000
    t0 = time.perf_counter()
    await bulk_insert(
        conn,
        "events",
        n_events,
        {
            "event_id": lambda i: f"evt_{i}",
            "seq": lambda i: i,
            "type": lambda i: ("kernel.task.started", "kernel.task.completed", "plan.created")[
                i % 3
            ],
            "ts": lambda i: f"2026-01-{1 + (i // 200_000) % 28:02d}T00:{(i // 3000) % 60:02d}:00",
            "process_id": lambda i: f"proc_{i % 50_000}",
            "version": 1,
            "payload_json": '{"k":"v"}',
        },
        batch=100_000,
    )
    log(f"nạp {n_events} event: {time.perf_counter() - t0:.0f}s")
    size = db.stat().st_size + Path(str(db) + "-wal").stat().st_size
    await conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    size = db.stat().st_size
    queries = {
        "theo process_id": (
            "SELECT * FROM events WHERE process_id = ? ORDER BY ts",
            ("proc_1234",),
        ),
        "theo type + khoảng ts": (
            "SELECT * FROM events WHERE type = ? AND ts >= ? AND ts < ? LIMIT 200",
            ("plan.created", "2026-01-05", "2026-01-06"),
        ),
        "theo event_id": ("SELECT * FROM events WHERE event_id = ?", ("evt_4000000",)),
    }
    worst = 0.0
    parts = []
    for name, (sql, params) in queries.items():
        samples = []
        for k in range(15):
            p = (f"proc_{(k * 7919) % 50_000}",) if name == "theo process_id" else params
            t = time.perf_counter()
            cur = await conn.execute(sql, p)
            await cur.fetchall()
            samples.append((time.perf_counter() - t) * 1000)
        worst = max(worst, p95(samples))
        parts.append(f"{name} p95 {p95(samples):.1f}ms")
    out.append(
        row("SCL-01", "; ".join(parts) + f" @ {n_events:,} event", "< 300ms", worst < 300, "")
    )
    per_event = size / n_events
    out.append(
        row(
            "SCL-05",
            f"{size / 1e9:.2f}GB cho {n_events:,} event = {per_event:.0f} B/event (payload nhỏ)",
            "state.db < 5GB sau 3 năm",
            None,
            f"Ngân sách: 5GB / {per_event:.0f}B ≈ {5e9 / per_event / 1e6:.0f} triệu event "
            f"≈ {5e9 / per_event / 1095:,.0f} event/ngày trong 3 năm (chưa có nén event "
            "progress như doc 11 giả định — xem báo cáo).",
        )
    )
    await conn.execute("DROP TABLE events")  # giải phóng chỗ cho phần sau
    await conn.commit()

    # SCL-04: 100k node KG
    await bulk_insert(
        conn,
        "kg_nodes",
        100_000,
        {
            "type": lambda i: ("concept", "topic", "tool")[i % 3],
            "label": lambda i: f"nút {i}",
            "node_id": lambda i: f"kgn_{i}",
            "aliases_json": "[]",
            "props_json": "{}",
        },
    )
    await bulk_insert(
        conn,
        "kg_edges",
        300_000,
        {
            "edge_id": lambda i: f"kge_{i}",
            "src": lambda i: f"kgn_{i % 100_000}",
            "dst": lambda i: f"kgn_{(i * 7 + 1) % 100_000}",
            "rel": "related_to",
            "provenance_json": "{}",
        },
    )
    samples = []
    for k in range(30):
        t = time.perf_counter()
        cur = await conn.execute(
            "SELECT * FROM kg_nodes WHERE type = ? AND label = ?", ("concept", f"nút {k * 3}")
        )
        await cur.fetchall()
        cur = await conn.execute(
            "SELECT * FROM kg_edges WHERE (src = ? OR dst = ?) AND invalidated_at IS NULL",
            (f"kgn_{k}", f"kgn_{k}"),
        )
        await cur.fetchall()
        samples.append((time.perf_counter() - t) * 1000)
    out.append(
        row(
            "SCL-04",
            f"100.000 node + 300.000 cạnh: tra node + cạnh p95 {p95(samples):.1f}ms",
            "≥ 100.000 node vẫn dùng được",
            p95(samples) < 300,
            "Phép đo chỉ tra theo (type,label) và theo src/dst; walk 2-hop dựa trên 2 truy vấn đó.",
        )
    )

    # SCL-03: 200k artifact
    await bulk_insert(
        conn,
        "artifacts",
        200_000,
        {"artifact_id": lambda i: f"art_{i}", "process_id": lambda i: f"proc_{i % 5000}"},
    )
    samples = []
    for k in range(30):
        t = time.perf_counter()
        cur = await conn.execute(
            "SELECT artifact_id FROM artifacts WHERE process_id = ? "
            "ORDER BY created_at DESC LIMIT 100",
            (f"proc_{k}",),
        )
        await cur.fetchall()
        samples.append((time.perf_counter() - t) * 1000)
    out.append(
        row(
            "SCL-03",
            f"200.000 artifact: liệt kê theo process p95 {p95(samples):.1f}ms",
            "≥ 200.000",
            p95(samples) < 300,
            "Liệt kê KHÔNG lọc process (UI Projects) quét toàn bảng ORDER BY created_at — "
            "không có chỉ mục created_at (xem báo cáo).",
        )
    )
    cur = await conn.execute("SELECT artifact_id FROM artifacts ORDER BY created_at DESC LIMIT 100")
    t = time.perf_counter()
    await cur.fetchall()
    t = time.perf_counter()
    cur = await conn.execute("SELECT artifact_id FROM artifacts ORDER BY created_at DESC LIMIT 100")
    await cur.fetchall()
    out[-1]["note"] += f" Đo thực: liệt kê toàn cục {(time.perf_counter() - t) * 1000:.0f}ms."
    out.append(
        row(
            "SCL-02",
            "Không có thực thể Project riêng trong schema (Project = nhóm artifact theo process)",
            "≥ 1.000 Project",
            None,
            "Không đo được như doc 11 mô tả — xem báo cáo (lỗi doc hay lỗi code).",
        )
    )
    await conn.close()
    return out


# --------------------------------------------------------------------------- REL
_WRITER = (
    "import asyncio,sys;from pathlib import Path\n"
    "from kernel.state.db import StateStore;from kernel.events.bus import EventBus\n"
    "async def m():\n"
    " s=StateStore(Path(sys.argv[1]));await s.start();b=EventBus(s)\n"
    " ack=open(sys.argv[2],'a',buffering=1)\n"
    " i=0\n"
    " while True:\n"
    "  e=await b.publish('kernel.process.created','w',{'pid':i+1,'workflow_ref':'agent:x@1',"
    "'spec':{},'priority':5});ack.write(e.event_id+'\\n');ack.flush();i+=1\n"
    "asyncio.run(m())\n"
)


async def rel(work: Path, rounds: int = 100) -> list[Result]:
    db = work / "rel" / ".paos" / "state.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    ack = work / "rel" / "acked.txt"
    ack.write_text("")
    lost = corrupt = total_acked = 0
    for r in range(rounds):
        ack.write_text("")
        proc = subprocess.Popen(  # noqa: S603
            [sys.executable, "-c", _WRITER, str(db), str(ack)],
            cwd=_REPO,
            env={**os.environ, "PYTHONPATH": str(_REPO)},
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 30
        while ack.stat().st_size == 0 and time.monotonic() < deadline:
            time.sleep(0.02)  # chờ writer khởi động xong và ghi event đầu tiên
        time.sleep(random.uniform(0.05, 0.6))  # rồi kill ở thời điểm ngẫu nhiên giữa chừng
        proc.kill()  # TerminateProcess/SIGKILL: không cho dọn dẹp
        proc.wait()
        acked = [x for x in ack.read_text().splitlines() if x]
        conn = await aiosqlite.connect(db)
        cur = await conn.execute("PRAGMA integrity_check")
        if (await cur.fetchone())[0] != "ok":
            corrupt += 1
        cur = await conn.execute("SELECT event_id FROM events")
        present = {x[0] for x in await cur.fetchall()}
        await conn.close()
        lost += sum(1 for a in acked if a not in present)
        total_acked += len(acked)
        if r % 10 == 0:
            log(f"rel vòng {r}: acked={total_acked} lost={lost} corrupt={corrupt}")
    return [
        row(
            "REL-01",
            f"{rounds} lần kill cứng giữa lúc publish; event đã xác nhận: "
            f"{total_acked}, mất: {lost}",
            "0 mất",
            lost == 0,
            "'Xác nhận' = publish() đã trả về cho caller.",
        ),
        row(
            "REL-02",
            f"{rounds} lần kill cứng: integrity_check hỏng {corrupt}",
            "0 lỗi / 100 lần",
            corrupt == 0,
            "Kill tiến trình KHÔNG mô phỏng mất điện thật (không kiểm fsync mức OS) — cận dưới "
            "của bằng chứng; xem báo cáo về PRAGMA synchronous.",
        ),
    ]


# --------------------------------------------------------------------------- STATIC
def static() -> list[Result]:
    out: list[Result] = []
    forbidden = re.compile(
        r"^\s*(?:import|from)\s+(anthropic|openai|ollama|httpx|requests|fastapi|langchain)\b", re.M
    )
    hits = [
        f"{p.relative_to(_REPO)}: {m.group(1)}"
        for p in (_REPO / "kernel").rglob("*.py")
        for m in forbidden.finditer(p.read_text(encoding="utf-8"))
    ]
    out.append(
        row(
            "MNT-01",
            f"{len(hits)} import AI SDK/HTTP trong kernel/",
            "0",
            not hits,
            "; ".join(hits),
        )
    )
    big = sorted(
        (
            (len(p.read_text(encoding="utf-8").splitlines()), p)
            for p in (_REPO / "kernel").rglob("*.py")
        ),
        reverse=True,
    )
    over = [f"{p.relative_to(_REPO)} ({n})" for n, p in big if n >= 500]
    out.append(
        row(
            "MNT-08",
            f"module kernel lớn nhất {big[0][0]} dòng; ≥500: {over or 'không có'}",
            "< 500 dòng",
            not over,
            "doc 11 nói 'cảnh báo khi vượt' — hiện KHÔNG có lint nào cảnh báo.",
        )
    )
    # UX-01: raise lỗi người dùng thấy mà thiếu hint
    missing = []
    for p in [
        *(_REPO / "apps").rglob("*.py"),
        *(_REPO / "sdk").rglob("*.py"),
        *(_REPO / "providers").rglob("*.py"),
        *(_REPO / "agents").rglob("*.py"),
        *(_REPO / "plugins").rglob("*.py"),
        *(_REPO / "kernel").rglob("*.py"),
    ]:
        text = p.read_text(encoding="utf-8")
        for m in re.finditer(r"raise\s+(ProviderError|AgentError|PaosError)\(", text):
            depth, i = 1, m.end()
            while depth and i < len(text):
                depth += {"(": 1, ")": -1}.get(text[i], 0)
                i += 1
            if "hint" not in text[m.end() : i]:
                missing.append(f"{p.relative_to(_REPO)}:{text[: m.start()].count(chr(10)) + 1}")
    out.append(
        row(
            "UX-01",
            f"{len(missing)} chỗ raise lỗi người dùng thấy không có hint",
            "0",
            not missing,
            ", ".join(missing[:12]) + (" …" if len(missing) > 12 else ""),
        )
    )
    # POR-04: ghi ra ngoài thư mục workspace
    outside = []
    pat = re.compile(r"Path\.home\(\)|expanduser|APPDATA|XDG_|tempfile\.|mkdtemp")
    for p in [
        *(_REPO / "apps").rglob("*.py"),
        *(_REPO / "kernel").rglob("*.py"),
        *(_REPO / "sdk").rglob("*.py"),
    ]:
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if pat.search(line) and not line.lstrip().startswith("#"):
                outside.append(f"{p.relative_to(_REPO)}:{n}")
    out.append(
        row(
            "POR-04",
            f"{len(outside)} chỗ chạm ngoài workspace (home/APPDATA/temp)",
            "0",
            not outside,
            ", ".join(outside[:10]),
        )
    )
    return out


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("group", choices=["perf", "mem", "scale", "rel", "static", "cold"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default=str(_REPO / "workspace" / ".bench"))
    ap.add_argument("--rounds", type=int, default=100)
    a = ap.parse_args()
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    if a.group == "cold":
        await _cold_child(work)
        return
    if a.group == "perf":
        results = [perf03(work), *await perf_group(work)]
    elif a.group == "mem":
        results = await perf06(work)
    elif a.group == "scale":
        results = await scale(work)
    elif a.group == "rel":
        results = await rel(work, a.rounds)
    else:
        results = static()
    Path(a.out).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    for r in results:
        sys.stdout.write(f"{r['id']}: ok={r['ok']} | {r['measured']}\n")


if __name__ == "__main__":
    asyncio.run(main())
    _ = (EventBus, StateStore)
