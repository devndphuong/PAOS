// Phim bán hàng (ADR-0045): chọn mẫu, điền thông tin, thả ảnh và đoạn quay người mẫu, dựng.
import { draftKey, api, h, toast, intro, postJson } from "./lib.js";

const TEMPLATES = [
  ["alive", "🧸 Hoa văn sống dậy", "Các hình trên áo tự nói và tranh nhau"],
  ["court", "⚖ Tòa án thời trang", "Món đồ bị kiện vì đẹp quá mức"],
  ["detective", "🔎 Hồ sơ trinh thám", "Lần manh mối tìm món đồ bí ẩn"],
  ["guess", "💰 Đoán giá", "Ba vòng đoán, đồng hồ đếm ngược"],
  ["game", "🎮 Trang bị trong game", "Vật phẩm hiếm, lên cấp"],
  ["chat", "💬 Chat hai người bạn", "Tin nhắn: tối nay mặc gì?"],
  ["versus", "⚔ Đấu loại phối đồ", "Người xem bình chọn"],
  ["micro", "🔬 Soi kính hiển vi", "Phóng sát từng điểm"],
  ["eras", "⏳ Cỗ máy thời gian", "80s, phim, Y2K, tương lai"],
  ["news", "📺 Bản tin khẩn", "Trường quay đưa tin"],
  ["week", "📅 7 ngày một món đồ", "Lịch phối cả tuần"],
  ["qa", "❓ Trả lời khách", "Đọc câu hỏi thật và trả lời"],
];
const SHOTS = [
  ["turn", "Đứng toàn thân, xoay một vòng"], ["walk", "Bước thẳng về phía máy"], ["side", "Đi ngang khung hình"], ["collar", "Cận cổ áo"],
  ["print", "Cận họa tiết / chất liệu"], ["sleeve", "Cận tay áo, gấu"], ["wear", "Mặc vào, chỉnh lại"], ["smile", "Nhìn máy và cười"],
  ["sit", "Ngồi, chống tay"], ["street", "Đi ngoài đường / quán"], ["back", "Quay lưng, ngoái nhìn"], ["pose", "Tạo dáng tự do"],
];
const INFO = [["name", "Tên món đồ", "Áo len thêu hình"], ["brand", "Thương hiệu / shop", ""], ["price", "Giá gốc", "499.000đ"], ["sale", "Giá bán (nếu giảm)", ""], ["sizes", "Size đang có", "M, L, XL"], ["material", "Chất liệu", ""], ["cta", "Lời kêu gọi", "Nhắn tin để đặt"], ["shipping", "Giao hàng", ""]];
const KIND_LABEL = { hook: "Câu móc", model: "Người mẫu", chapter: "Chuyển phần", detail: "Cận cảnh", alive: "Hoa văn nói", court: "Phiên tòa", board: "Bảng manh mối", quiz: "Câu đố", stats: "Thông số", palette: "Phối màu", chat: "Tin nhắn", versus: "Đấu", eras: "Thời đại", news: "Bản tin", calendar: "Lịch", comment: "Trả lời", offer: "Chốt đơn" };
const STORE = draftKey("paos-film");
const rawUrl = (name) => `/v1/media/${encodeURIComponent(name)}/raw`;

let page = null;
let library = [];
let state = null;
let segments = null; // kịch bản đang sửa
const ui = {};

const persist = () => localStorage.setItem(STORE, JSON.stringify(state));
function restore() {
  const base = { template: "alive", info: {}, photos: [], model_photo: "", clips: {}, comments: "", aspect: "9:16", name: "" };
  try { return { ...base, ...JSON.parse(localStorage.getItem(STORE) || "{}") }; } catch { return base; }
}

async function upload(files, done) {
  for (const f of files) {
    try { const m = await api(`/v1/media/${encodeURIComponent(f.name)}`, { method: "PUT", body: f }); done(m.name); }
    catch (e) { toast(`${f.name}: ${e.message}`, "err"); }
  }
  library = await api("/v1/media").catch(() => library);
  draw();
}

const fileInput = (accept, done, multiple = false) => {
  const el = h("input", { type: "file", accept, multiple });
  el.addEventListener("change", () => upload(el.files, done));
  return el;
};

const select = (options, value, onchange) => {
  const el = h("select", { onchange: () => onchange(el.value) }, ...options.map(([v, t]) => h("option", { value: v }, t)));
  el.value = value ?? "";
  return el;
};

function photoPicker() {
  const toggle = (name) => { const i = state.photos.indexOf(name); if (i >= 0) state.photos.splice(i, 1); else state.photos.push(name); persist(); draw(); };
  return h("div", {},
    h("div", { class: "fm-thumbs" }, ...library.filter((m) => m.kind === "photo").map((m) => {
      const order = state.photos.indexOf(m.name);
      return h("button", { class: order >= 0 ? "fm-thumb on" : "fm-thumb", title: m.name, onclick: () => toggle(m.name) }, h("img", { src: rawUrl(m.name), alt: m.name, loading: "lazy" }), order >= 0 ? h("span", {}, String(order + 1)) : "");
    })),
    fileInput(".jpg,.jpeg,.png,.webp", (name) => state.photos.push(name), true));
}

function slot([key, label], n) {
  const name = state.clips[key];
  const clips = library.filter((m) => m.kind === "clip");
  return h("div", { class: name ? "fm-slot on" : "fm-slot" },
    h("strong", {}, `${n + 1}. ${label}`),
    name ? h("video", { src: rawUrl(name), muted: true, controls: true, preload: "metadata" }) : "",
    select([["", "(chưa có — dùng ảnh thay)"], ...clips.map((m) => [m.name, m.name.slice(-30)])], name || "", (v) => { if (v) state.clips[key] = v; else delete state.clips[key]; persist(); draw(); }),
    fileInput(".mp4,.mov,.webm,.m4v", (file) => { state.clips[key] = file; persist(); }));
}

function scriptEditor() {
  if (!segments) return h("p", { class: "hint" }, "Bấm “Xem kịch bản” nếu muốn đọc và sửa từng câu trước khi dựng.");
  return h("div", {},
    h("p", { class: "hint" }, `${segments.length} đoạn. Sửa câu nào tùy bạn; xóa trắng một câu thì đoạn đó không đọc.`),
    ...segments.map((s, i) => {
      const line = h("textarea", { rows: "2", onchange: () => { s.line = line.value; } });
      line.value = s.line || "";
      return h("div", { class: "fm-line" }, h("small", {}, `${i + 1}. ${KIND_LABEL[s.kind] ?? s.kind}${s.head ? ` · ${s.head}` : ""}`), line,
        h("button", { class: "btn danger", title: "Bỏ đoạn", onclick: () => { segments.splice(i, 1); draw(); } }, "✕"));
    }));
}

async function submit(extra, onDone) {
  if (!state.name.trim()) { toast("Hãy đặt tên phim", "err"); return; }
  const planOnly = Boolean(extra.plan_only);
  if (!planOnly && !state.photos.length) { toast("Chọn ít nhất một ảnh sản phẩm", "err"); return; }
  const film = { template: state.template, info: state.info, photos: state.photos, model_photo: state.model_photo || undefined, clips: state.clips, comments: state.comments, aspect: state.aspect, ...extra };
  if (planOnly) { film.photos = []; film.clips = {}; delete film.model_photo; }
  ui.status.textContent = "Đang giao việc…";
  let job;
  try { job = await postJson("/v1/jobs", { intent: "video.film", name: state.name.trim(), spec: { film } }); }
  catch (e) { ui.status.textContent = `Không giao được: ${e.message}`; return; }
  const started = Date.now();
  for (;;) {
    await new Promise((r) => setTimeout(r, 1500));
    const p = await api(`/v1/processes/${job.pid}`).catch(() => null);
    if (!p) continue;
    const secs = Math.round((Date.now() - started) / 1000);
    ui.status.textContent = `PID ${job.pid}: ${p.state} · ${p.state === "SUCCEEDED" ? 100 : Math.round(p.progress)}% · ${secs}s`;
    if (!["SUCCEEDED", "FAILED", "CANCELLED", "FAILED_FINAL"].includes(p.state)) continue;
    const d = await api(`/v1/processes/${job.pid}/detail`);
    if (p.state !== "SUCCEEDED") { ui.status.textContent = `Lỗi: ${d.error?.message ?? p.state}`; return; }
    await onDone(d);
    return;
  }
}

async function loadScript(d) {
  const file = d.files.find((f) => f.type === "storyboard");
  segments = JSON.parse((await api(`/v1/artifacts/${file.artifact_id}`)).content);
  ui.status.textContent = "Đã có kịch bản — sửa bên dưới rồi dựng.";
  draw();
}

async function showResult(d) {
  const videos = d.files.filter((f) => f.mime === "video/mp4");
  const report = d.files.find((f) => f.type === "report");
  const info = report ? await api(`/v1/artifacts/${report.artifact_id}`).then((a) => JSON.parse(a.content)).catch(() => null) : null;
  if (!videos.length) { ui.result.replaceChildren(h("p", { class: "note warn" }, "Không có file video — kiểm tra `paosctl media status`.")); return; }
  ui.result.replaceChildren(
    h("div", { class: "fm-outs" }, ...videos.map((v) => {
      const url = `/v1/artifacts/${v.artifact_id}/raw`;
      const name = String(v.path).split(/[\\/]/).pop();
      return h("figure", { class: "fl-out" }, h("figcaption", {}, v.type === "video" ? "Phim dài" : name), h("video", { src: url, controls: true, preload: "metadata" }), h("a", { class: "btn", href: url, download: name }, "⬇ Tải"));
    })),
    h("div", { class: "row" }, h("button", { class: "btn", onclick: () => postJson("/v1/open-folder", { target: "artifacts", artifact_id: videos[0].artifact_id }).catch((e) => toast(e.message, "err")) }, "📂 Mở thư mục")),
    info?.missing_shots?.length ? h("p", { class: "hint" }, `Còn thiếu ${info.missing_shots.length} đoạn quay: ${info.missing_shots.join("; ")}. Quay thêm thì phim có người thật hoạt động.`) : "");
}

function draw() {
  if (!page) return;
  persist();
  ui.cards.replaceChildren(...TEMPLATES.map(([key, title, hint]) => h("button", { class: state.template === key ? "fm-card on" : "fm-card", onclick: () => { state.template = key; segments = null; draw(); } }, h("strong", {}, title), h("small", {}, hint))));
  ui.photos.replaceChildren(photoPicker());
  const stills = library.filter((m) => m.kind === "photo");
  ui.person.replaceChildren(select([["", "(không có)"], ...stills.map((m) => [m.name, m.name.slice(-30)])], state.model_photo, (v) => { state.model_photo = v; persist(); }));
  ui.slots.replaceChildren(...SHOTS.map(slot));
  ui.count.textContent = `Đã có ${Object.keys(state.clips).length}/12 đoạn quay`;
  ui.comments.hidden = state.template !== "qa";
  ui.script.replaceChildren(scriptEditor());
}

function build() {
  const name = h("input", { type: "text", class: "job-name", placeholder: "Tên phim (đặt tên thư mục lưu)", onchange: () => { state.name = name.value; persist(); } });
  name.value = state.name;
  const info = INFO.map(([key, label, hint]) => {
    const el = h("input", { type: "text", placeholder: hint, onchange: () => { state.info[key] = el.value; segments = null; persist(); draw(); } });
    el.value = state.info[key] ?? "";
    return h("label", { class: "fld" }, h("span", {}, label), el);
  });
  const comments = h("textarea", { rows: "5", placeholder: "Mỗi dòng: câu hỏi thật của khách | câu trả lời của bạn", onchange: () => { state.comments = comments.value; segments = null; persist(); } });
  comments.value = state.comments;
  ui.cards = h("div", { class: "fm-cards" });
  ui.photos = h("div", {});
  ui.person = h("span", {});
  ui.slots = h("div", { class: "fm-slots" });
  ui.count = h("span", { class: "hint" });
  ui.comments = h("div", {}, h("h3", {}, "Câu hỏi của khách"), comments);
  ui.script = h("div", {});
  ui.status = h("span", { class: "hint" });
  ui.result = h("div", {});
  const render = (preview) => submit({ preview, ...(segments ? { segments } : {}) }, showResult);
  return h("div", {},
    ...intro("Phim bán hàng", "Phim 2–3 phút kèm ba bản ngắn. Người mẫu chuyển động là đoạn quay thật của bạn; ô nào trống thì PAOS dùng ảnh thay. Chạy hoàn toàn trên máy."),
    h("div", { class: "panel" }, h("h3", {}, "1. Chọn mẫu"), ui.cards),
    h("div", { class: "panel" }, h("h3", {}, "2. Thông tin bán hàng"), h("p", { class: "hint" }, "Phim chỉ nói những gì bạn điền; dòng trống được bỏ qua."), name, h("div", { class: "row wrap" }, ...info), ui.comments),
    h("div", { class: "panel" }, h("h3", {}, "3. Ảnh sản phẩm"), h("p", { class: "hint" }, "Ảnh số 1 là ảnh chính (nên là ảnh trải phẳng, nền trơn)."), ui.photos,
      h("label", { class: "fld" }, h("span", {}, "Ảnh người ĐANG MẶC món này (tùy chọn)"), ui.person)),
    h("div", { class: "panel" }, h("div", { class: "row between" }, h("h3", {}, "4. Đoạn quay người mẫu"), ui.count), h("p", { class: "hint" }, "Quay dọc, đứng gần cửa sổ, mỗi đoạn 5–10 giây."), ui.slots),
    h("div", { class: "panel" }, h("h3", {}, "5. Dựng"),
      h("div", { class: "row wrap" },
        h("label", { class: "fld" }, h("span", {}, "Khung"), select([["9:16", "Dọc 9:16"], ["16:9", "Ngang 16:9"], ["1:1", "Vuông 1:1"]], state.aspect, (v) => { state.aspect = v; persist(); })),
        h("button", { class: "btn", onclick: () => submit({ plan_only: true }, loadScript) }, "📝 Xem kịch bản"),
        h("button", { class: "btn", onclick: () => render(true) }, "▶ Xem trước (nhanh)"),
        h("button", { class: "btn primary", onclick: () => render(false) }, "⚡ Dựng phim"),
        ui.status),
      ui.result, ui.script));
}

export async function render(root) {
  library = await api("/v1/media");
  state ??= restore();
  page ??= build();
  root.replaceChildren(page);
  draw();
}
