// Tạo video (ADR-0046/0047/0048): thả ảnh sản phẩm -> chọn mẫu -> bấm Tạo. Không có gì tự chạy.
// Có chọn người mẫu thì MỌI video đều dựng quanh người mẫu; chưa mặc thử thì bấm Tạo sẽ mặc trước.
// Người bán không phải dựng phim: mọi thứ khác đều có mặc định, đổi cũng được.
import { draftKey, api, h, toast, intro, postJson } from "./lib.js";

const TEMPLATES = [
  ["model", "Người mẫu mặc"], ["commercial", "Quảng cáo thời trang"], ["magic", "Hộp quà phép thuật"], ["beatsync", "Ảnh nhảy theo nhịp"],
  ["transform", "Biến hình tủ đồ"], ["ootd", "OOTD"], ["looks3", "1 món 3 cách phối"], ["showcase", "Trưng bày cận cảnh"],
  ["pov", "POV tìm thấy"], ["luxury", "Sang trọng"], ["beforeafter", "Trước / Sau"], ["fan", "Chuyển cảnh cánh quạt"],
];
const NAMES = Object.fromEntries(TEMPLATES);
const sampleUrl = (template) => `/v1/samples/${template}.mp4`;
const STYLES = [["trending", "🔥 Trending"], ["cinematic", "🎬 Cinematic"], ["minimal", "⚪ Minimal"], ["ugc", "📱 UGC"]];
const CATEGORIES = [["ao", "Áo"], ["quan", "Quần"], ["vay", "Váy"], ["giay", "Giày"], ["tui", "Túi"], ["", "Khác"]];
const MODELS = [["none", "Chỉ sản phẩm"], ["female", "👩 Người mẫu AI nữ"], ["male", "👨 Người mẫu AI nam"], ["mine", "📷 Ảnh người mẫu của tôi"]];
const MODES = [["text", "Nhạc + Chữ (khuyên dùng)"], ["music", "Chỉ nhạc"], ["voice", "Giọng đọc + Nhạc"]];
const MUSIC = [["auto", "Tự chọn theo mẫu"], ["fashion", "Thời trang"], ["drop", "Beat drop"], ["cute", "Dễ thương"], ["luxury", "Sang trọng"], ["chill", "Chill"], ["custom", "Nhạc của tôi"], ["none", "Không nhạc (thêm trong TikTok)"]];
const ASPECTS = [["9:16", "Dọc 9:16"], ["1:1", "Vuông 1:1"], ["16:9", "Ngang 16:9"]];
const STORE = draftKey("paos-create");
const rawUrl = (name) => `/v1/media/${encodeURIComponent(name)}/raw`;
const artifactUrl = (id) => `/v1/artifacts/${id}/raw`;

let page = null;
let state = null;
let library = [];
let results = []; // video đã tạo trong phiên: { template, id, seconds }
let busy = false;
const ui = {};

const persist = () => localStorage.setItem(STORE, JSON.stringify(state));
function restore() {
  const base = { photos: [], person: "", person_key: "", music_file: "", picked: [], model: "female", model_photo: "", model_seed: 1, style: "trending", mode: "text", music: "auto", aspect: "9:16", info: { category: "ao" } };
  try {
    const saved = JSON.parse(localStorage.getItem(STORE) || "{}");
    if (!saved.v) delete saved.model; // bản cũ mặc định không người mẫu
    return { ...base, ...saved, v: 2 };
  } catch { return { ...base, v: 2 }; }
}

const wearable = (s) => ["ao", "quan", "vay"].includes(s.info.category);
const wantsModel = (s) => s.model !== "none" && wearable(s);
// ảnh mặc thử chỉ đúng với đúng món, đúng người mẫu đã dùng để tạo ra nó
const dressKey = (s) => [s.photos[0], s.info.category, s.model, s.model === "mine" ? s.model_photo : s.model_seed].join("|");
const dressed = (s) => wantsModel(s) && s.person_key === dressKey(s) && library.some((m) => m.name === s.person);
const finished = ["SUCCEEDED", "FAILED", "CANCELLED", "FAILED_FINAL"];

const spec = (s, items) => ({
  promo: {
    items, preview: false, photos: s.photos, person: dressed(s) ? s.person : undefined, info: s.info, style: s.style,
    mode: s.mode, music: s.music, music_file: s.music === "custom" ? s.music_file || undefined : undefined, aspect: s.aspect,
  },
});

// Gửi một việc và đợi nó xong; `tick(tiến độ, số giây)` để hiện trạng thái.
async function runJob(intent, name, body, tick) {
  const job = await postJson("/v1/jobs", { intent, name, spec: body });
  const started = Date.now();
  for (;;) {
    await new Promise((r) => setTimeout(r, 1000));
    const p = await api(`/v1/processes/${job.pid}`).catch(() => null);
    tick(Math.round(p?.progress ?? 0), Math.round((Date.now() - started) / 1000));
    if (!p || !finished.includes(p.state)) continue;
    const d = await api(`/v1/processes/${job.pid}/detail`);
    if (p.state !== "SUCCEEDED") throw new Error(d.error?.message ?? p.state);
    return { files: d.files, seconds: Math.round((Date.now() - started) / 1000) };
  }
}

// Cho người mẫu mặc món chính rồi lưu ảnh vào kho; `s` là bản chụp lựa chọn lúc bấm.
async function tryOn(s, tick) {
  if (s.model === "mine" && !s.model_photo) throw new Error("Chọn ảnh người mẫu của bạn trước");
  const ask = { garment: s.photos[0], category: s.info.category, seed: s.model_seed };
  if (s.model === "mine") ask.person = s.model_photo; else ask.model = s.model;
  const out = await runJob("image.tryon", `mặc thử · ${jobName()}`, { tryon: ask }, tick);
  const image = out.files.find((f) => f.mime === "image/png");
  if (!image) throw new Error("Không có ảnh — kiểm tra `paosctl ai status`");
  const blob = await (await fetch(artifactUrl(image.artifact_id))).blob();
  // tên "nguoi-mau-ai-" cho bộ dựng biết được phép làm cử động; ảnh người thật thì không
  const prefix = s.model === "mine" ? "mac-thu" : "nguoi-mau-ai";
  const saved = await api(`/v1/media/${encodeURIComponent(`${prefix}-${Date.now()}.png`)}`, { method: "PUT", body: blob });
  library = await api("/v1/media");
  state.person = s.person = saved.name;
  state.person_key = s.person_key = dressKey(s);
  persist();
}

const templateOf = (file) => String(file.path).split(/[\\/]/).pop().split("-")[0];
const jobName = () => (state.info.name?.trim() || `video ${new Date().toLocaleString("vi-VN")}`).slice(0, 60);

async function generate() {
  if (!state.photos.length) { toast("Thả ảnh sản phẩm vào trước đã", "err"); return; }
  if (!state.picked.length) { toast("Chọn ít nhất một mẫu video", "err"); return; }
  if (busy) return;
  busy = true;
  drawModel(); drawGo();
  const s = structuredClone(state); // đổi lựa chọn giữa chừng không làm lệch mẻ đang làm
  try {
    if (wantsModel(s) && !dressed(s)) {
      await tryOn(s, (_p, sec) => { ui.status.textContent = `Bước 1/2: người mẫu đang mặc thử… ${sec}s (trên GTX 1050 khoảng 7–12 phút)`; });
      drawModel();
    }
    const items = s.picked.map((template) => ({ template }));
    const out = await runJob("video.promo", `${jobName()} · ${items.length} video`, spec(s, items),
      (p, sec) => { ui.status.textContent = `Đang dựng video… ${p}% · ${sec}s`; });
    const videos = out.files.filter((f) => f.mime === "video/mp4");
    results = [...videos.map((f) => ({ template: templateOf(f), id: f.artifact_id })), ...results];
    ui.status.textContent = `Xong ${videos.length} video sau ${out.seconds}s.`;
    drawResults();
    ui.results.scrollIntoView({ behavior: "smooth" });
  } catch (e) { ui.status.textContent = `Không dựng được: ${e.message}`; }
  busy = false;
  drawModel(); drawGo();
}

function card([template, title]) {
  const order = state.picked.indexOf(template);
  const video = h("video", { src: `${sampleUrl(template)}#t=4`, loop: true, playsinline: true, preload: "metadata", class: "cv-video r9x16" });
  video.muted = true;
  const toggle = () => { if (order >= 0) state.picked.splice(order, 1); else state.picked.push(template); persist(); drawGallery(); };
  return h("figure", { class: order >= 0 ? "cv-card on" : "cv-card", role: "button", tabindex: "0", onclick: toggle, onmouseenter: () => video.play().catch(() => {}), onmouseleave: () => video.pause(), onkeydown: (e) => { if (e.key === "Enter") toggle(); } },
    video, order >= 0 ? h("span", { class: "cv-tick" }, "✓") : "", h("figcaption", {}, h("strong", {}, title)));
}

function drawGallery() {
  if (!page) return;
  ui.gallery.replaceChildren(...TEMPLATES.map(card));
  drawGo();
}

function drawGo() {
  const n = state.picked.length;
  ui.go.disabled = busy || !n || !state.photos.length;
  ui.go.textContent = busy ? "Đang tạo…" : n ? `✨ Tạo ${n} video` : "✨ Tạo video";
  ui.plan.textContent = state.model === "none" ? "Video chỉ có sản phẩm, không có người mẫu."
    : !wearable(state) ? "Giày, túi, đồ khác chưa mặc thử được: video chỉ có sản phẩm."
      : dressed(state) ? "Cả loạt video dùng người mẫu trong ảnh ở trên."
        : "Cả loạt video sẽ có người mẫu. Món này chưa mặc thử nên bấm Tạo sẽ mặc trước (7–12 phút).";
  if (!busy && !state.photos.length) ui.status.textContent = "Thả ảnh sản phẩm ở bước 1.";
  else if (!busy && !n) ui.status.textContent = "Chọn mẫu ở bước 2.";
  else if (!busy && ui.status.textContent.startsWith("Thả ảnh")) ui.status.textContent = "";
}

function drawResults() {
  ui.results.replaceChildren(...(results.length ? [h("h3", {}, "Video của bạn")] : []), h("div", { class: "cv-gallery" }, ...results.map((r) => h("figure", { class: "cv-card" },
    h("video", { src: artifactUrl(r.id), controls: true, playsinline: true, preload: "metadata", class: `cv-video r${state.aspect.replace(":", "x")}` }),
    h("figcaption", {}, h("strong", {}, NAMES[r.template] ?? r.template)),
    h("div", { class: "row" }, h("a", { class: "btn primary", href: artifactUrl(r.id), download: `${r.template}.mp4` }, "⬇ Tải về"),
      h("button", { class: "btn", title: "Mở thư mục", onclick: () => postJson("/v1/open-folder", { target: "artifacts", artifact_id: r.id }).catch((e) => toast(e.message, "err")) }, "📂"))))));
}

async function upload(files, done) {
  for (const f of files) {
    try { const m = await api(`/v1/media/${encodeURIComponent(f.name)}`, { method: "PUT", body: f }); done(m.name); }
    catch (e) { toast(`${f.name}: ${e.message}`, "err"); }
  }
  library = await api("/v1/media").catch(() => library);
  persist();
  draw();
  drawResults();
}

// Xem trước người mẫu mặc (không bắt buộc): bấm Tạo cũng tự mặc nếu chưa có.
async function preview(another) {
  if (!state.photos.length) { toast("Thả ảnh sản phẩm vào trước đã", "err"); return; }
  if (!wearable(state)) { toast("Mặc thử chỉ hỗ trợ Áo, Quần, Váy", "err"); return; }
  if (busy) return;
  if (another) state.model_seed += 1;
  busy = true; drawModel(); drawGo();
  const started = Date.now();
  try {
    await tryOn(structuredClone(state), (_p, sec) => { ui.tryStatus.textContent = `Đang mặc thử… ${sec}s (trên GTX 1050 khoảng 7–12 phút)`; });
    ui.tryStatus.textContent = `Xong sau ${Math.round((Date.now() - started) / 1000)}s.`;
  } catch (e) { ui.tryStatus.textContent = `Không mặc thử được: ${e.message}`; }
  busy = false; draw();
}

function drawModel() {
  if (!page) return;
  const stills = library.filter((m) => m.kind === "photo" && !isTryOn(m.name));
  const file = h("input", { type: "file", accept: ".jpg,.jpeg,.png,.webp" });
  file.addEventListener("change", () => upload(file.files, (name) => { state.model_photo = name; }));
  const worn = dressed(state);
  ui.model.replaceChildren(
    chips(MODELS, state.model, (v) => { state.model = v; persist(); draw(); }),
    state.model === "mine" ? h("div", { class: "row wrap" }, labelled("Ảnh người mẫu (đứng thẳng, thấy từ đầu tới gối)", select([["", "(chọn)"], ...stills.map((m) => [m.name, m.name.slice(-30)])], state.model_photo, (v) => { state.model_photo = v; persist(); draw(); })), file) : "",
    state.model !== "none" ? h("div", { class: "row wrap" },
      h("button", { class: "btn", disabled: busy, onclick: () => preview(false) }, "👗 Xem trước mặc thử"),
      state.model !== "mine" && worn ? h("button", { class: "btn", disabled: busy, onclick: () => preview(true) }, "🎲 Người khác") : "",
      ui.tryStatus) : "",
    worn ? h("img", { class: "cv-worn", src: rawUrl(state.person), alt: "Người mẫu đang mặc" }) : "");
}

// Đoán loại sản phẩm từ ảnh chính rồi chọn sẵn nút loại (người bán đổi được). Không tạo gì.
async function recognise() {
  const name = state.photos[0];
  if (!name) return;
  const found = await api(`/v1/media/${encodeURIComponent(name)}/classify`).catch(() => null);
  if (found?.category == null || state.photos[0] !== name) return;
  state.info.category = found.category;
  ui.seen = `AI nhận diện: ${found.name} — bấm nút khác nếu sai.`;
  persist();
  draw();
}

// Ô thả ảnh sản phẩm: kéo file vào, bấm chọn, hoặc chọn ảnh đã có.
function dropZone() {
  const input = h("input", { type: "file", multiple: true, accept: ".jpg,.jpeg,.png,.webp", hidden: true });
  const add = (files) => upload(files, (name) => { if (!state.photos.includes(name)) state.photos.push(name); }).then(recognise);
  input.addEventListener("change", () => add(input.files));
  const zone = h("div", { class: "cv-drop", onclick: (e) => { if (!e.target.closest("button")) input.click(); } },
    h("strong", {}, "Thả ảnh sản phẩm vào đây"), h("small", {}, "hoặc bấm để chọn · ảnh trải phẳng trên nền trơn là đẹp nhất"), input);
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", (e) => { e.preventDefault(); zone.classList.remove("over"); add(e.dataTransfer.files); });
  return zone;
}

// ảnh mặc thử do máy tạo ra không phải "ảnh sản phẩm": không liệt kê lẫn vào ô chọn sản phẩm
const isTryOn = (name) => /^(nguoi-mau|mac-thu|tranh)-/.test(name); // và tranh của màn review

function thumbs() {
  const toggle = (name) => {
    const i = state.photos.indexOf(name);
    if (i >= 0) state.photos.splice(i, 1); else state.photos.push(name);
    persist(); draw();
    recognise();
  };
  return h("div", { class: "fm-thumbs" }, ...library.filter((m) => m.kind === "photo" && !isTryOn(m.name)).map((m) => {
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
const set = (key, value) => { state[key] = value; persist(); draw(); };

function options() {
  const text = (key, label, hint) => {
    const el = h("input", { type: "text", placeholder: hint, onchange: () => { state.info[key] = el.value; persist(); } });
    el.value = state.info[key] ?? "";
    return labelled(label, el);
  };
  const stills = library.filter((m) => m.kind === "photo");
  const sounds = library.filter((m) => m.kind === "audio");
  const musicFile = h("input", { type: "file", accept: ".mp3,.wav,.m4a,.ogg" });
  musicFile.addEventListener("change", () => upload(musicFile.files, (name) => { state.music_file = name; state.music = "custom"; }));
  return h("details", { class: "cv-more", open: ui.open || undefined, ontoggle: (e) => { ui.open = e.target.open; } },
    h("summary", {}, "Tùy chỉnh (không bắt buộc)"),
    h("div", { class: "row wrap" }, text("name", "Tên sản phẩm", "Áo len thêu hình"), text("price", "Giá", "349.000đ"), text("cta", "Lời kêu gọi", "Nhắn tin đặt ngay"), text("brand", "Thương hiệu", "")),
    h("div", { class: "row wrap" },
      labelled("Kiểu video", select(MODES, state.mode, (v) => set("mode", v))),
      labelled("Nhạc", select(MUSIC, state.music, (v) => set("music", v))),
      labelled("Tỷ lệ", select(ASPECTS, state.aspect, (v) => set("aspect", v)))),
    state.music === "custom" ? h("div", { class: "row wrap" }, labelled("File nhạc bạn có quyền dùng", select([["", "(chọn)"], ...sounds.map((m) => [m.name, m.name.slice(-30)])], state.music_file, (v) => set("music_file", v))), musicFile, h("span", { class: "hint" }, "PAOS tự dò nhịp và cắt cảnh theo đó.")) : "");
}

function draw() {
  if (!page) return;
  ui.thumbs.replaceChildren(thumbs());
  ui.seenBox.textContent = ui.seen ?? "";
  ui.category.replaceChildren(chips(CATEGORIES, state.info.category, (v) => { state.info.category = v; persist(); draw(); }));
  ui.style.replaceChildren(chips(STYLES, state.style, (v) => set("style", v)));
  ui.options.replaceChildren(options());
  drawModel();
  drawGallery();
}

function build() {
  ui.thumbs = h("div", {});
  ui.category = h("div", {});
  ui.seenBox = h("p", { class: "hint" });
  ui.style = h("div", {});
  ui.options = h("div", {});
  ui.status = h("span", { class: "hint" });
  ui.gallery = h("div", { class: "cv-gallery" });
  ui.results = h("div", {});
  ui.model = h("div", {});
  ui.tryStatus = h("span", { class: "hint" });
  ui.go = h("button", { class: "btn primary cv-go", onclick: generate }, "✨ Tạo video");
  ui.plan = h("p", { class: "hint" });
  return h("div", {},
    ...intro("Tạo video", "Ba bước: thả ảnh sản phẩm, chọn mẫu, bấm Tạo. Chạy trên máy bạn, không tốn phí."),
    h("div", { class: "panel" }, h("h3", {}, "1. Sản phẩm"), dropZone(), ui.thumbs, h("p", { class: "hint" }, "Ảnh số 1 là món chính. Muốn mẫu “3 cách phối” dùng đồ thật, chọn thêm ảnh quần, giày hoặc túi làm ảnh 2–4."), ui.seenBox, ui.category),
    h("div", { class: "panel" }, h("h3", {}, "Người mẫu"), ui.model),
    h("div", { class: "panel" }, h("h3", {}, "2. Chọn mẫu"), h("p", { class: "hint" }, "Rê chuột để xem video mẫu, bấm để chọn (chọn được nhiều)."), ui.gallery),
    h("div", { class: "panel cv-bar" }, h("h3", {}, "3. Phong cách rồi Tạo"), ui.style, ui.options, ui.plan, h("div", { class: "row wrap" }, ui.go, ui.status)),
    ui.results);
}

export async function render(root) {
  library = await api("/v1/media");
  state ??= restore();
  state.photos = state.photos.filter((n) => library.some((m) => m.name === n));
  page ??= build();
  root.replaceChildren(page);
  draw();
}
