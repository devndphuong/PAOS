// Quy trình kéo-nối (ADR-0044): đặt khối lên bảng, nối cổng ra -> cổng vào, bấm Chạy.
// Mọi khối chạy trên máy bạn. Đồ thị đang làm dở được giữ trong trình duyệt.
import { draftKey, api, h, toast, intro, postJson } from "./lib.js";

const KINDS = {
  image: { title: "🖼 Ảnh", inputs: [], out: "image" },
  text: { title: "🔤 Chữ", inputs: [], out: "text" },
  cutout: { title: "✂ Tách nền", inputs: [["image", "Ảnh", "image"]], out: "image" },
  boards: { title: "🎨 10 ảnh phong cách", inputs: [["outfit", "Trang phục", "image"], ["model", "Người mẫu", "image"], ["text", "Chữ", "text"]], out: "image" },
  video: { title: "🎬 Video lookbook", inputs: [["outfit", "Trang phục", "image"], ["model", "Người mẫu", "image"], ["text", "Chữ", "text"]], out: "video" },
  note: { title: "📝 Ghi chú", inputs: [], out: null },
};
const STYLES = [["burst", "Hoa văn bung ra"], ["orbit", "Xoay quanh, đèn sân khấu"], ["runway", "Sàn diễn lướt ngang"]];
const ASPECTS = [["9:16", "Dọc 9:16"], ["16:9", "Ngang 16:9"], ["1:1", "Vuông 1:1"]];
const STORE = draftKey("paos-flow");
const rawUrl = (name) => `/v1/media/${encodeURIComponent(name)}/raw`;

const node = (id, type, x, y, data = {}) => ({ id, type, x, y, data });
const edge = (from, to, port) => ({ from, to, port });
const source = () => [node("anh-do", "image", 20, 20, { role: "Trang phục", images: [] }), node("anh-mau", "image", 20, 330, { role: "Người mẫu", images: [] }), node("chu", "text", 20, 640, { title: "Bộ sưu tập mới", subtitle: "" })];
const wire = (to) => [edge("anh-do", to, "outfit"), edge("anh-mau", to, "model"), edge("chu", to, "text")];

const TEMPLATES = {
  full: ["Lookbook đầy đủ (video + 10 ảnh)", () => ({ nodes: [...source(), node("video", "video", 420, 40, { style: "burst", aspect: "9:16", seconds: 9 }), node("anh10", "boards", 420, 400)], edges: [...wire("video"), ...wire("anh10")] })],
  boards: ["10 ảnh phong cách", () => ({ nodes: [...source(), node("anh10", "boards", 420, 220)], edges: wire("anh10") })],
  three: ["3 video, 3 kiểu", () => ({ nodes: [...source(), ...STYLES.map(([s], i) => node(`video-${s}`, "video", 420 + i * 300, 80, { style: s, aspect: "9:16", seconds: 9 }))], edges: STYLES.flatMap(([s]) => wire(`video-${s}`)) })],
  cutout: ["Tách nền hàng loạt", () => ({ nodes: [node("anh", "image", 40, 80, { images: [] }), node("tach", "cutout", 420, 100)], edges: [edge("anh", "tach", "image")] })],
  empty: ["Bảng trống", () => ({ nodes: [], edges: [] })],
};

let page = null;
let graph = null;
let library = [];
let saved = [];
let pending = null; // cổng ra đang chờ nối (bấm - bấm)
const jobs = []; // việc đã giao trong phiên này hoặc quy trình chạy trước đó
let ui = null;

const persist = () => localStorage.setItem(STORE, JSON.stringify(graph));
const restore = () => {
  try { const g = JSON.parse(localStorage.getItem(STORE)); if (Array.isArray(g?.nodes)) return g; } catch { /* đồ thị hỏng: dùng mẫu */ }
  return TEMPLATES.full[1]();
};
const photos = () => library.filter((m) => m.kind === "photo");
const byId = (id) => graph.nodes.find((n) => n.id === id);

function connect(from, to, port) {
  const kind = KINDS[byId(to)?.type]?.inputs.find((i) => i[0] === port)?.[2];
  if (!kind || KINDS[byId(from)?.type]?.out !== kind) { toast("Hai cổng này khác kiểu, không nối được", "err"); return; }
  if (from === to || graph.edges.some((e) => e.from === from && e.to === to && e.port === port)) return;
  // cổng người mẫu và chữ chỉ nhận một nguồn
  if (port === "model" || port === "text") graph.edges = graph.edges.filter((e) => !(e.to === to && e.port === port));
  graph.edges.push(edge(from, to, port));
  draw();
}

// --- nội dung từng khối --------------------------------------------------------------------------
function imageBody(n) {
  const chosen = n.data.images ?? (n.data.images = []);
  const thumbs = h("div", { class: "fl-thumbs" }, ...chosen.map((name) => h("img", { src: rawUrl(name), alt: name, title: name, draggable: "false" })));
  const toggle = (name) => { const i = chosen.indexOf(name); if (i >= 0) chosen.splice(i, 1); else chosen.push(name); draw(); };
  const picker = h("details", { class: "fl-pick", open: n.data.open || undefined, ontoggle: (e) => { n.data.open = e.target.open; drawEdges(); } },
    h("summary", {}, `Chọn ảnh (${chosen.length} đã chọn)`),
    h("div", { class: "fl-grid" }, ...photos().map((m) => h("button", { class: chosen.includes(m.name) ? "fl-choice on" : "fl-choice", title: m.name, onclick: () => toggle(m.name) }, h("img", { src: rawUrl(m.name), alt: m.name, draggable: "false" })))));
  const file = h("input", { type: "file", multiple: true, accept: ".jpg,.jpeg,.png,.webp" });
  file.addEventListener("change", async () => {
    for (const f of file.files) {
      try { const m = await api(`/v1/media/${encodeURIComponent(f.name)}`, { method: "PUT", body: f }); chosen.push(m.name); }
      catch (e) { toast(e.message, "err"); }
    }
    library = await api("/v1/media").catch(() => library);
    draw();
  });
  const batch = h("input", { type: "checkbox", onchange: (e) => { n.data.batch = e.target.checked; persist(); } });
  batch.checked = Boolean(n.data.batch);
  return [thumbs, picker, file, h("label", { class: "chk" }, batch, "Chạy hàng loạt: mỗi ảnh một việc")];
}

function bound(n, key, attrs = {}) {
  const el = h("input", { type: "text", ...attrs, onchange: () => { n.data[key] = el.value; persist(); } });
  el.value = n.data[key] ?? "";
  return el;
}

function pick(n, key, options, fallback) {
  const el = h("select", { onchange: () => { n.data[key] = el.value; persist(); } }, ...options.map(([v, t]) => h("option", { value: v }, t)));
  el.value = String(n.data[key] ?? fallback);
  return el;
}

const field = (label, control) => h("label", { class: "fld" }, h("span", {}, label), control);

function body(n) {
  if (n.type === "image") return imageBody(n);
  if (n.type === "text") return [field("Tiêu đề", bound(n, "title")), field("Dòng phụ", bound(n, "subtitle"))];
  if (n.type === "video") return [field("Kiểu", pick(n, "style", STYLES, "burst")), field("Khung", pick(n, "aspect", ASPECTS, "9:16")), field("Dài (giây)", pick(n, "seconds", [["6", "6"], ["9", "9"], ["15", "15"], ["20", "20"]], 9))];
  if (n.type === "boards") return [h("p", { class: "hint" }, "Ra 10 ảnh 1080×1350: tối giản, tạp chí, polaroid, cắt dán, bảng màu…")];
  if (n.type === "cutout") return [h("p", { class: "hint" }, "Bỏ nền, trả ảnh PNG trong suốt.")];
  const note = h("textarea", { rows: "4", onchange: () => { n.data.text = note.value; persist(); } });
  note.value = n.data.text ?? "";
  return [note];
}

// --- bảng ----------------------------------------------------------------------------------------
function card(n) {
  const kind = KINDS[n.type];
  const el = h("div", { class: `fl-node t-${n.type}`, style: `left:${n.x}px;top:${n.y}px`, "data-id": n.id });
  const head = h("div", { class: "fl-head" }, h("strong", {}, n.data.role ? `${kind.title} · ${n.data.role}` : kind.title),
    h("button", { class: "fl-x", title: "Xóa khối", onclick: () => { graph.nodes = graph.nodes.filter((x) => x !== n); graph.edges = graph.edges.filter((e) => e.from !== n.id && e.to !== n.id); draw(); } }, "✕"));
  let drag = null;
  head.addEventListener("pointerdown", (e) => { if (e.target.closest("button")) return; drag = { x: e.clientX - n.x, y: e.clientY - n.y }; head.setPointerCapture(e.pointerId); });
  head.addEventListener("pointermove", (e) => {
    if (!drag) return;
    n.x = Math.max(0, Math.round(e.clientX - drag.x));
    n.y = Math.max(0, Math.round(e.clientY - drag.y));
    el.style.left = `${n.x}px`; el.style.top = `${n.y}px`;
    drawEdges();
  });
  head.addEventListener("pointerup", () => { if (drag) { drag = null; persist(); } });
  const inputs = kind.inputs.map(([port, label]) => h("div", { class: "fl-in" }, h("button", { class: "fl-port in", "data-node": n.id, "data-port": port, title: `Cổng vào: ${label}`, onclick: () => { if (pending) { const from = pending; pending = null; connect(from, n.id, port); draw(); } } }), h("span", {}, label)));
  const out = kind.out && h("button", { class: pending === n.id ? "fl-port out on" : "fl-port out", "data-out": n.id, title: "Cổng ra: kéo tới cổng vào (hoặc bấm rồi bấm cổng vào)" });
  if (out) {
    out.addEventListener("pointerdown", (e) => startWire(e, n.id, out));
  }
  el.append(head, h("div", { class: "fl-body" }, ...inputs, ...body(n)), out || "");
  return el;
}

function center(el) {
  const a = el.getBoundingClientRect(), b = ui.surface.getBoundingClientRect();
  return [a.x + a.width / 2 - b.x, a.y + a.height / 2 - b.y];
}

function curve(c, [x1, y1], [x2, y2]) {
  const bend = Math.max(40, Math.abs(x2 - x1) / 2);
  c.beginPath();
  c.moveTo(x1, y1);
  c.bezierCurveTo(x1 + bend, y1, x2 - bend, y2, x2, y2);
  c.stroke();
}

function drawEdges(loose) {
  if (!ui?.surface.isConnected) return;
  const c = ui.canvas.getContext("2d");
  c.clearRect(0, 0, ui.canvas.width, ui.canvas.height);
  const color = getComputedStyle(document.documentElement).getPropertyValue("--accent");
  c.strokeStyle = color.trim() || "#2f6fed";
  c.lineWidth = 2.5;
  ui.cuts.replaceChildren();
  for (const e of graph.edges) {
    const from = ui.surface.querySelector(`[data-out="${e.from}"]`);
    const to = ui.surface.querySelector(`[data-node="${e.to}"][data-port="${e.port}"]`);
    if (!from || !to) continue;
    const a = center(from), b = center(to);
    curve(c, a, b);
    ui.cuts.append(h("button", { class: "fl-cut", title: "Bỏ dây này", style: `left:${(a[0] + b[0]) / 2}px;top:${(a[1] + b[1]) / 2}px`, onclick: () => { graph.edges = graph.edges.filter((x) => x !== e); persist(); drawEdges(); } }, "✕"));
  }
  if (loose) curve(c, loose[0], loose[1]);
}

function startWire(e, id, port) {
  e.preventDefault();
  const start = center(port);
  const at = (ev) => { const r = ui.surface.getBoundingClientRect(); return [ev.clientX - r.x, ev.clientY - r.y]; };
  let moved = false;
  const move = (ev) => { moved = true; drawEdges([start, at(ev)]); };
  const up = (ev) => {
    removeEventListener("pointermove", move);
    removeEventListener("pointerup", up);
    const target = document.elementFromPoint(ev.clientX, ev.clientY)?.closest(".fl-port.in");
    if (target) { pending = null; connect(id, target.dataset.node, target.dataset.port); return; }
    if (!moved || target === null) pending = pending === id ? null : id;
    draw();
  };
  addEventListener("pointermove", move);
  addEventListener("pointerup", up);
}

function draw() {
  if (!ui) return;
  persist();
  const right = Math.max(1100, ...graph.nodes.map((n) => n.x + 320));
  const bottom = Math.max(860, ...graph.nodes.map((n) => n.y + 460));
  ui.surface.style.width = `${right}px`; ui.surface.style.height = `${bottom}px`;
  ui.canvas.width = right; ui.canvas.height = bottom;
  ui.nodes.replaceChildren(...graph.nodes.map(card));
  requestAnimationFrame(() => drawEdges());
  for (const img of ui.nodes.querySelectorAll("img")) img.addEventListener("load", () => drawEdges());
}

// --- chạy & hàng đợi -----------------------------------------------------------------------------
const spec = (nodes) => ({ graph: { nodes: nodes.map(({ id, type, data }) => ({ id, type, data })), edges: graph.edges } });

async function run(name) {
  if (!name.trim()) { toast("Hãy đặt tên cho lần chạy", "err"); return; }
  if (!graph.nodes.some((n) => ["cutout", "boards", "video"].includes(n.type))) { toast("Thêm khối Tách nền, 10 ảnh hoặc Video", "err"); return; }
  const empty = graph.nodes.find((n) => n.type === "image" && graph.edges.some((e) => e.from === n.id && e.port !== "model") && !n.data.images?.length);
  if (empty) { toast(`Khối Ảnh ${empty.data.role ?? ""} chưa chọn ảnh`, "err"); return; }
  // khối Ảnh để trống nối vào cổng Người mẫu nghĩa là không dùng người mẫu
  const batch = graph.nodes.find((n) => n.type === "image" && n.data.batch && n.data.images?.length > 1);
  const runs = batch ? batch.data.images.map((img, i) => [`${name.trim()} ${i + 1}`, graph.nodes.map((n) => (n === batch ? { ...n, data: { ...n.data, images: [img] } } : n))]) : [[name.trim(), graph.nodes]];
  for (const [title, nodes] of runs) {
    try {
      const out = await postJson("/v1/jobs", { intent: "flow.run", name: title, spec: spec(nodes) });
      jobs.unshift({ pid: out.pid, name: title, state: "QUEUED", progress: 0, started: Date.now(), open: true });
    } catch (e) { toast(`Không giao được: ${e.message}`, "err"); return; }
  }
  drawQueue();
  poll();
}

async function results(job) {
  const d = await api(`/v1/processes/${job.pid}/detail`);
  job.error = d.error?.message;
  job.files = d.files.filter((f) => ["video", "board", "cutout"].includes(f.type));
  const report = d.files.find((f) => f.type === "report");
  if (report) job.warnings = await api(`/v1/artifacts/${report.artifact_id}`).then((a) => JSON.parse(a.content).warnings).catch(() => []);
}

let polling = false;
async function poll() {
  if (polling) return;
  polling = true;
  try {
    for (;;) {
      const active = jobs.filter((j) => !["SUCCEEDED", "FAILED", "CANCELLED", "FAILED_FINAL"].includes(j.state));
      if (!active.length) break;
      for (const job of active) {
        const p = await api(`/v1/processes/${job.pid}`).catch(() => null);
        if (!p) continue;
        job.state = p.state; job.progress = p.progress; job.seconds = Math.round((Date.now() - job.started) / 1000);
        if (["SUCCEEDED", "FAILED"].includes(p.state)) await results(job).catch(() => {});
      }
      drawQueue();
      await new Promise((r) => setTimeout(r, 1200));
    }
  } finally { polling = false; }
}

function fileView(f) {
  const url = `/v1/artifacts/${f.artifact_id}/raw`;
  const name = String(f.path).split(/[\\/]/).pop();
  if (f.mime === "video/mp4") return h("figure", { class: "fl-out" }, h("video", { src: url, controls: true, preload: "metadata" }), h("a", { class: "btn", href: url, download: name }, "⬇ Tải"));
  if (String(f.mime).startsWith("image/")) return h("figure", { class: "fl-out" }, h("img", { src: url, alt: name, loading: "lazy" }), h("a", { class: "btn", href: url, download: name }, "⬇ Tải"));
  return h("p", { class: "note warn" }, `${name}: bản giả lập — máy thiếu công cụ (paosctl media status)`);
}

function drawQueue() {
  if (!ui) return;
  if (!jobs.length) { ui.queue.replaceChildren(h("p", { class: "empty" }, "Chưa có lần chạy nào.")); return; }
  // đang xem video thì không vẽ lại phần đó
  if ([...ui.queue.querySelectorAll("video")].some((v) => !v.paused && !v.ended)) return;
  ui.queue.replaceChildren(...jobs.slice(0, 12).map((j) => h("div", { class: "panel fl-job" },
    h("div", { class: "row between" }, h("strong", {}, `${j.pid} · ${j.name}`),
      h("span", { class: "hint" }, `${j.state}${j.state === "SUCCEEDED" ? "" : ` · ${Math.round(j.progress || 0)}%`}${j.seconds ? ` · ${j.seconds}s` : ""}`),
      h("div", { class: "row" },
        h("button", { class: "btn", onclick: async () => { j.open = !j.open; if (j.open && !j.files) await results(j).catch(() => {}); drawQueue(); } }, j.open ? "Thu gọn" : "Xem"),
        j.files?.length ? h("button", { class: "btn", onclick: () => postJson("/v1/open-folder", { target: "artifacts", artifact_id: j.files[0].artifact_id }).catch((e) => toast(e.message, "err")) }, "📂 Mở thư mục") : "")),
    j.error ? h("p", { class: "note warn" }, j.error) : "",
    j.warnings?.length ? h("p", { class: "hint" }, `Lưu ý: ${j.warnings.join("; ")}`) : "",
    j.open && j.files ? h("div", { class: "fl-outs" }, ...j.files.map(fileView)) : "")));
}

// --- khung trang ---------------------------------------------------------------------------------
function addNode(type) {
  const id = `${type}-${Date.now().toString(36)}`;
  const at = ui.board.scrollLeft + 340, top = ui.board.scrollTop + 40 + (graph.nodes.length % 5) * 30;
  graph.nodes.push(node(id, type, at, top, type === "video" ? { style: "burst", aspect: "9:16", seconds: 9 } : type === "image" ? { images: [] } : {}));
  draw();
}

async function refreshSaved() {
  saved = await api("/v1/flows").catch(() => []);
  ui.saved.replaceChildren(h("option", { value: "" }, "Quy trình đã lưu…"), ...saved.map((f) => h("option", { value: f.name }, f.name)));
}

function build() {
  const canvas = h("canvas", { class: "fl-wires" });
  const nodes = h("div", {});
  const cuts = h("div", {});
  const surface = h("div", { class: "fl-surface" }, canvas, nodes, cuts);
  const board = h("div", { class: "fl-board" }, surface);
  const queue = h("div", { class: "fl-queue" });
  const name = h("input", { type: "text", class: "job-name", placeholder: "Tên lần chạy (đặt tên thư mục lưu)" });
  const template = h("select", { onchange: () => { if (!template.value) return; graph = TEMPLATES[template.value][1](); template.value = ""; draw(); } },
    h("option", { value: "" }, "Dùng mẫu có sẵn…"), ...Object.entries(TEMPLATES).map(([k, [label]]) => h("option", { value: k }, label)));
  const savedSelect = h("select", { onchange: () => { const f = saved.find((x) => x.name === savedSelect.value); if (f) { graph = structuredClone(f.graph); name.value = f.name; draw(); } } });
  ui = { canvas, nodes, cuts, surface, board, queue, saved: savedSelect };
  const save = async () => {
    if (!name.value.trim()) { toast("Đặt tên trước khi lưu", "err"); return; }
    try { await api(`/v1/flows/${encodeURIComponent(name.value.trim())}`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ graph }) }); toast("Đã lưu quy trình"); await refreshSaved(); }
    catch (e) { toast(e.message, "err"); }
  };
  const remove = async () => {
    if (!savedSelect.value || !confirm(`Xóa quy trình "${savedSelect.value}"?`)) return;
    try { await api(`/v1/flows/${encodeURIComponent(savedSelect.value)}`, { method: "DELETE" }); await refreshSaved(); } catch (e) { toast(e.message, "err"); }
  };
  return h("div", {},
    ...intro("Quy trình", "Đặt khối, nối cổng ra (chấm bên phải) vào cổng vào (chấm bên trái), rồi Chạy. Tất cả chạy trên máy bạn; ảnh không rời khỏi máy."),
    h("div", { class: "panel" },
      h("div", { class: "row wrap" }, template, savedSelect, h("button", { class: "btn", onclick: save }, "💾 Lưu"), h("button", { class: "btn danger", onclick: remove }, "Xóa bản lưu")),
      h("div", { class: "row wrap" }, ...Object.entries(KINDS).map(([k, v]) => h("button", { class: "btn", onclick: () => addNode(k) }, `+ ${v.title}`))),
      h("div", { class: "row wrap" }, name, h("button", { class: "btn primary", onclick: () => run(name.value) }, "▶ Chạy"))),
    board,
    h("h3", {}, "Hàng đợi & kết quả"),
    queue);
}

export async function render(root) {
  library = await api("/v1/media");
  graph ??= restore();
  if (!page) {
    page = build();
    const before = await api("/v1/processes").catch(() => []);
    for (const p of before.filter((x) => String(x.workflow_ref).includes("flow.run")).sort((a, b) => b.pid - a.pid).slice(0, 8)) {
      jobs.push({ pid: p.pid, name: p.name, state: p.state, progress: p.progress, started: Date.now(), open: false });
    }
    await refreshSaved();
    drawQueue();
    poll();
  }
  root.replaceChildren(page);
  requestAnimationFrame(draw);
}
