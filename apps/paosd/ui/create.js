// Tạo video (ADR-0046): thả ảnh sản phẩm -> PAOS tự dựng mọi mẫu -> chọn và xuất bản nét.
// Người bán không phải dựng phim: mọi thứ khác đều có mặc định, đổi cũng được.
import { api, h, toast, intro, postJson } from "./lib.js";

const TEMPLATES = [
  ["commercial", "Quảng cáo thời trang"], ["magic", "Hộp quà phép thuật"], ["beatsync", "Ảnh nhảy theo nhịp"],
  ["transform", "Biến hình tủ đồ"], ["ootd", "OOTD"], ["looks3", "1 món 3 cách phối"], ["showcase", "Trưng bày cận cảnh"],
  ["pov", "POV tìm thấy"], ["luxury", "Sang trọng"], ["beforeafter", "Trước / Sau"], ["fan", "Chuyển cảnh cánh quạt"],
];
const NAMES = Object.fromEntries(TEMPLATES);
const STYLES = [["trending", "🔥 Trending"], ["cinematic", "🎬 Cinematic"], ["minimal", "⚪ Minimal"], ["ugc", "📱 UGC"]];
const CATEGORIES = [["ao", "Áo"], ["quan", "Quần"], ["vay", "Váy"], ["giay", "Giày"], ["tui", "Túi"], ["", "Khác"]];
const MODES = [["text", "Nhạc + Chữ (khuyên dùng)"], ["music", "Chỉ nhạc"], ["voice", "Giọng đọc + Nhạc"]];
const MUSIC = [["auto", "Tự chọn theo mẫu"], ["fashion", "Thời trang"], ["drop", "Beat drop"], ["cute", "Dễ thương"], ["luxury", "Sang trọng"], ["chill", "Chill"], ["custom", "Nhạc của tôi"], ["none", "Không nhạc (thêm trong TikTok)"]];
const ASPECTS = [["9:16", "Dọc 9:16"], ["1:1", "Vuông 1:1"], ["16:9", "Ngang 16:9"]];
const STORE = "paos-create";
const rawUrl = (name) => `/v1/media/${encodeURIComponent(name)}/raw`;
const artifactUrl = (id) => `/v1/artifacts/${id}/raw`;

let page = null;
let state = null;
let library = [];
let previews = {}; // mẫu -> { id, seconds }
let finals = {}; // mẫu -> id bản nét
let busy = false;
let dirty = false; // đổi lựa chọn trong lúc đang dựng -> dựng lại ngay sau đó
const ui = {};

const persist = () => localStorage.setItem(STORE, JSON.stringify(state));
function restore() {
  const base = { photos: [], person: "", music_file: "", style: "trending", mode: "text", music: "auto", aspect: "9:16", info: { category: "ao" } };
  try { return { ...base, ...JSON.parse(localStorage.getItem(STORE) || "{}") }; } catch { return base; }
}

const spec = (items, preview) => ({
  promo: {
    items, preview, photos: state.photos, person: state.person || undefined, info: state.info, style: state.style,
    mode: state.mode, music: state.music, music_file: state.music === "custom" ? state.music_file || undefined : undefined, aspect: state.aspect,
  },
});

async function runJob(items, preview, name) {
  const job = await postJson("/v1/jobs", { intent: "video.promo", name, spec: spec(items, preview) });
  const started = Date.now();
  for (;;) {
    await new Promise((r) => setTimeout(r, 900));
    const p = await api(`/v1/processes/${job.pid}`).catch(() => null);
    if (!p) continue;
    ui.status.textContent = `Đang dựng… ${Math.round(p.progress)}% · ${Math.round((Date.now() - started) / 1000)}s`;
    if (!["SUCCEEDED", "FAILED", "CANCELLED", "FAILED_FINAL"].includes(p.state)) continue;
    const d = await api(`/v1/processes/${job.pid}/detail`);
    if (p.state !== "SUCCEEDED") throw new Error(d.error?.message ?? p.state);
    return { files: d.files.filter((f) => f.mime === "video/mp4"), seconds: Math.round((Date.now() - started) / 1000) };
  }
}

const templateOf = (file) => String(file.path).split(/[\\/]/).pop().split("-")[0];
const jobName = () => (state.info.name?.trim() || `video ${new Date().toLocaleString("vi-VN")}`).slice(0, 60);

async function generate() {
  if (!state.photos.length) { toast("Thả ảnh sản phẩm vào trước đã", "err"); return; }
  if (busy) { dirty = true; return; }
  busy = true; dirty = false; previews = {}; finals = {};
  drawGallery();
  try {
    const out = await runJob(TEMPLATES.map(([template]) => ({ template })), true, `xem trước · ${jobName()}`);
    for (const f of out.files) previews[templateOf(f)] = { id: f.artifact_id };
    ui.status.textContent = `${out.files.length} video mẫu sẵn sàng sau ${out.seconds}s. Bấm “Xuất bản nét” ở mẫu bạn thích.`;
  } catch (e) { ui.status.textContent = `Không dựng được: ${e.message}`; }
  busy = false;
  drawGallery();
  if (dirty) generate();
}

async function exportFinal(template, button) {
  button.disabled = true; button.textContent = "Đang xuất…";
  try {
    const out = await runJob([{ template }], false, `${jobName()} · ${NAMES[template]}`);
    finals[template] = out.files[0]?.artifact_id;
    ui.status.textContent = `Đã xuất bản nét “${NAMES[template]}” sau ${out.seconds}s.`;
  } catch (e) { toast(e.message, "err"); }
  drawGallery();
}

function card([template, title]) {
  const made = previews[template];
  const media = made
    ? h("video", { src: artifactUrl(made.id), autoplay: true, loop: true, playsinline: true, preload: "auto", class: `cv-video r${state.aspect.replace(":", "x")}` })
    : h("div", { class: `cv-video cv-wait r${state.aspect.replace(":", "x")}` }, busy ? "Đang dựng…" : "Chưa có");
  if (made) {
    media.muted = true;
    media.addEventListener("click", () => { media.muted = !media.muted; });
    media.title = "Bấm để bật/tắt tiếng";
  }
  const actions = [];
  if (made && !finals[template]) actions.push(h("button", { class: "btn primary", onclick: (e) => exportFinal(template, e.target) }, "⬇ Xuất bản nét"));
  if (finals[template]) {
    actions.push(h("a", { class: "btn primary", href: artifactUrl(finals[template]), download: `${template}.mp4` }, "⬇ Tải về"),
      h("button", { class: "btn", onclick: () => postJson("/v1/open-folder", { target: "artifacts", artifact_id: finals[template] }).catch((e) => toast(e.message, "err")) }, "📂"));
  }
  const need = template === "ootd" || template === "transform" ? (state.person ? "có người mẫu" : "đẹp hơn nếu có ảnh người mặc") : "chỉ cần ảnh";
  return h("figure", { class: "cv-card" }, media, h("figcaption", {}, h("strong", {}, title), h("small", {}, need)), h("div", { class: "row" }, ...actions));
}

function drawGallery() {
  if (!page) return;
  ui.go.disabled = busy;
  ui.gallery.replaceChildren(...(state.photos.length ? TEMPLATES.map(card) : []));
}

async function upload(files, done) {
  for (const f of files) {
    try { const m = await api(`/v1/media/${encodeURIComponent(f.name)}`, { method: "PUT", body: f }); done(m.name); }
    catch (e) { toast(`${f.name}: ${e.message}`, "err"); }
  }
  library = await api("/v1/media").catch(() => library);
  persist();
  draw();
}

// Ô thả ảnh sản phẩm: kéo file vào, bấm chọn, hoặc chọn ảnh đã có.
function dropZone() {
  const input = h("input", { type: "file", multiple: true, accept: ".jpg,.jpeg,.png,.webp", hidden: true });
  const add = (files) => upload(files, (name) => { if (!state.photos.includes(name)) state.photos.push(name); }).then(generate);
  input.addEventListener("change", () => add(input.files));
  const zone = h("div", { class: "cv-drop", onclick: (e) => { if (!e.target.closest("button")) input.click(); } },
    h("strong", {}, "Thả ảnh sản phẩm vào đây"), h("small", {}, "hoặc bấm để chọn · ảnh trải phẳng trên nền trơn là đẹp nhất"), input);
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", (e) => { e.preventDefault(); zone.classList.remove("over"); add(e.dataTransfer.files); });
  return zone;
}

function thumbs() {
  const toggle = (name) => {
    const i = state.photos.indexOf(name);
    if (i >= 0) state.photos.splice(i, 1); else state.photos.push(name);
    previews = {}; finals = {}; persist(); draw();
  };
  return h("div", { class: "fm-thumbs" }, ...library.filter((m) => m.kind === "photo").map((m) => {
    const order = state.photos.indexOf(m.name);
    return h("button", { class: order >= 0 ? "fm-thumb on" : "fm-thumb", title: m.name, onclick: () => toggle(m.name) },
      h("img", { src: rawUrl(m.name), alt: m.name, loading: "lazy" }), order >= 0 ? h("span", {}, String(order + 1)) : "");
  }));
}

const chips = (options, value, onpick) => h("div", { class: "row wrap" }, ...options.map(([v, label]) => h("button", { class: v === value ? "cv-chip on" : "cv-chip", onclick: () => onpick(v) }, label)));
const select = (options, value, onchange) => {
  const el = h("select", { onchange: () => onchange(el.value) }, ...options.map(([v, t]) => h("option", { value: v }, t)));
  el.value = value ?? "";
  return el;
};
const labelled = (label, control) => h("label", { class: "fld" }, h("span", {}, label), control);
const set = (key, value) => { state[key] = value; finals = {}; persist(); draw(); if (state.photos.length) generate(); };

function options() {
  const text = (key, label, hint) => {
    const el = h("input", { type: "text", placeholder: hint, onchange: () => { state.info[key] = el.value; finals = {}; persist(); if (state.photos.length) generate(); } });
    el.value = state.info[key] ?? "";
    return labelled(label, el);
  };
  const stills = library.filter((m) => m.kind === "photo");
  const sounds = library.filter((m) => m.kind === "audio");
  const personFile = h("input", { type: "file", accept: ".jpg,.jpeg,.png,.webp" });
  personFile.addEventListener("change", () => upload(personFile.files, (name) => { state.person = name; }).then(generate));
  const musicFile = h("input", { type: "file", accept: ".mp3,.wav,.m4a,.ogg" });
  musicFile.addEventListener("change", () => upload(musicFile.files, (name) => { state.music_file = name; state.music = "custom"; }).then(generate));
  return h("details", { class: "cv-more", open: ui.open || undefined, ontoggle: (e) => { ui.open = e.target.open; } },
    h("summary", {}, "Tùy chỉnh (không bắt buộc)"),
    h("div", { class: "row wrap" }, text("name", "Tên sản phẩm", "Áo len thêu hình"), text("price", "Giá", "349.000đ"), text("cta", "Lời kêu gọi", "Nhắn tin đặt ngay"), text("brand", "Thương hiệu", "")),
    h("div", { class: "row wrap" },
      labelled("Kiểu video", select(MODES, state.mode, (v) => set("mode", v))),
      labelled("Nhạc", select(MUSIC, state.music, (v) => set("music", v))),
      labelled("Tỷ lệ", select(ASPECTS, state.aspect, (v) => set("aspect", v)))),
    state.music === "custom" ? h("div", { class: "row wrap" }, labelled("File nhạc bạn có quyền dùng", select([["", "(chọn)"], ...sounds.map((m) => [m.name, m.name.slice(-30)])], state.music_file, (v) => set("music_file", v))), musicFile, h("span", { class: "hint" }, "PAOS tự dò nhịp và cắt cảnh theo đó.")) : "",
    h("div", { class: "row wrap" }, labelled("Ảnh người đang mặc món này", select([["", "(không có)"], ...stills.map((m) => [m.name, m.name.slice(-30)])], state.person, (v) => set("person", v))), personFile));
}

function draw() {
  if (!page) return;
  ui.thumbs.replaceChildren(thumbs());
  ui.category.replaceChildren(chips(CATEGORIES, state.info.category, (v) => { state.info.category = v; finals = {}; persist(); draw(); if (state.photos.length) generate(); }));
  ui.style.replaceChildren(chips(STYLES, state.style, (v) => set("style", v)));
  ui.options.replaceChildren(options());
  drawGallery();
}

function build() {
  ui.thumbs = h("div", {});
  ui.category = h("div", {});
  ui.style = h("div", {});
  ui.options = h("div", {});
  ui.status = h("span", { class: "hint" });
  ui.gallery = h("div", { class: "cv-gallery" });
  ui.go = h("button", { class: "btn primary cv-go", onclick: generate }, "✨ Tạo video");
  return h("div", {},
    ...intro("Tạo video", "Thả ảnh sản phẩm, PAOS tự dựng 11 mẫu video ngắn. Chạy trên máy bạn, không tốn phí."),
    h("div", { class: "panel" }, dropZone(), ui.thumbs),
    h("div", { class: "panel" }, h("h3", {}, "Loại sản phẩm"), ui.category, h("h3", {}, "Phong cách"), ui.style, ui.options,
      h("div", { class: "row wrap" }, ui.go, ui.status)),
    ui.gallery);
}

export async function render(root) {
  library = await api("/v1/media");
  state ??= restore();
  state.photos = state.photos.filter((n) => library.some((m) => m.name === n));
  page ??= build();
  root.replaceChildren(page);
  draw();
}
