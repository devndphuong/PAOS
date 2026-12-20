// Đọc truyện (ADR-0050): toàn văn một tập -> hiểu truyện -> vẽ tranh -> đọc bằng giọng đã chọn.
// Chữ truyện được đọc NGUYÊN VĂN; video dài bao nhiêu là theo chữ. Không có gì tự chạy.
import { api, h, toast, intro, postJson } from "./lib.js";

const STYLES = [["donghua3d", "🐉 Huyền huyễn 3D"], ["painting", "🖌 Tranh thủy mặc"], ["anime", "🌸 Anime"]];
const DENSITY = [["thua", "Ít tranh (khoảng 45 giây một tranh)", 45], ["vua", "Vừa (khoảng 28 giây)", 28], ["day", "Nhiều (khoảng 16 giây)", 16]];
const MOODS = [["0.7", "Điềm tĩnh"], ["0.8", "Truyền cảm (khuyên dùng)"], ["0.95", "Kịch tính"]];
const ASPECTS = [["16:9", "Ngang 16:9 (YouTube)"], ["9:16", "Dọc 9:16 (TikTok, Reels)"]];
const DONE = ["SUCCEEDED", "FAILED", "CANCELLED", "FAILED_FINAL"];
const STEP_NAMES = { study: "Đang đọc hiểu truyện", illustrate: "Đang vẽ tranh (mỗi tranh 1–2 phút)", render: "Đang đọc giọng và dựng video" };
const CHARS_PER_SECOND = 14;
const rawUrl = (name) => `/v1/media/${encodeURIComponent(name)}/raw`;
const artifactUrl = (id) => `/v1/artifacts/${id}/raw`;
const baseName = (path) => String(path).split(/[\\/]/).pop();
const flat = (text) => String(text).replace(/\s+/g, " ").trim();

let page = null;
let project = null;
let episodes = [];
let voices = [];
let library = [];
let running = null;
let saveTimer = null;
let shown = 12; // số cảnh đang hiện, truyện dài có cả trăm cảnh
const ui = {};

const fresh = (series = "", volume = 1, bible = {}) => ({
  id: `st-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
  series, volume, volume_title: "", genre: "Huyền huyễn", text: "",
  settings: { voice: voices[0]?.id ?? "", expression: "0.8", style: "donghua3d", density: "vua", aspect: "16:9", music: "none", intro: true, brand: "RevAll", stale: false },
  bible, scenes: [], jobs: {}, export: {},
});

async function save() {
  clearTimeout(saveTimer);
  if (!project || (!project.text && !project.series && !project.scenes.length)) return;
  await api(`/v1/stories/${project.id}`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(project) })
    .catch((e) => toast(`Chưa lưu được: ${e.message}`, "err"));
}
const saveSoon = () => { clearTimeout(saveTimer); saveTimer = setTimeout(save, 700); };

const chips = (options, value, onpick) => h("div", { class: "row wrap" }, ...options.map(([v, label]) => h("button", { class: v === value ? "cv-chip on" : "cv-chip", onclick: () => onpick(v) }, label)));
const select = (options, value, onchange) => {
  const el = h("select", { onchange: () => onchange(el.value) }, ...options.map(([v, t]) => h("option", { value: v }, t)));
  el.value = value ?? "";
  return el;
};
const labelled = (label, control) => h("label", { class: "fld" }, h("span", {}, label), control);
function field(label, value, onchange, type = "text", hint = "") {
  const el = h("input", { type, placeholder: hint, oninput: () => onchange(el.value) });
  el.value = value ?? "";
  return labelled(label, el);
}
function picker(label, accept, done) {
  const input = h("input", { type: "file", accept, hidden: true });
  input.addEventListener("change", async () => {
    for (const f of input.files) {
      try { done((await api(`/v1/media/${encodeURIComponent(f.name)}`, { method: "PUT", body: f })).name); }
      catch (e) { toast(`${f.name}: ${e.message}`, "err"); }
    }
  });
  return h("span", {}, input, h("button", { class: "btn", onclick: () => input.click() }, label));
}
const setSetting = (key, value) => { project.settings[key] = value; saveSoon(); draw(); };

// Chữ hay mật độ tranh đổi thì các cảnh cũ không còn khớp: phải chia lại, không đọc chữ cũ.
function changed() {
  if (project.scenes.length) project.settings.stale = true;
  saveSoon();
  drawStats();
}

function drawStats() {
  if (!ui.stats || !project) return;
  const text = flat(project.text);
  const words = text ? text.split(" ").length : 0;
  const seconds = text.length / CHARS_PER_SECOND;
  const gap = DENSITY.find((d) => d[0] === project.settings.density)?.[2] ?? 28;
  const images = text ? Math.max(1, Math.round(seconds / gap)) : 0;
  const make = Math.round((images * 2 + (seconds / 60) * 1.6 + 3));
  ui.stats.textContent = text ? `${words.toLocaleString("vi-VN")} chữ · video khoảng ${Math.max(1, Math.round(seconds / 60))} phút · khoảng ${images} tranh · máy làm chừng ${make} phút` : "Chưa có nội dung.";
  if (ui.stale) ui.stale.hidden = !project.settings.stale;
}

// --- chạy việc ------------------------------------------------------------------------------
async function startStep(step) {
  const names = { study: "đọc hiểu", illustrate: "vẽ tranh", render: "dựng video" };
  const job = await postJson("/v1/jobs", {
    intent: "story.read", name: `${names[step]} · ${(project.series || "truyện").slice(0, 30)} tập ${project.volume}`,
    spec: { story: { mode: step, project } },
  });
  project.jobs = { [step]: job.pid };
  await save();
  return follow(step, job.pid, project.id);
}

async function follow(step, pid, projectId) {
  const run = { step, pid, started: Date.now() };
  running = run;
  ui.status.textContent = `${STEP_NAMES[step]}…`;
  draw();
  let detail = null;
  for (;;) {
    await new Promise((r) => setTimeout(r, 2000));
    if (running !== run || project?.id !== projectId) return false;
    const p = await api(`/v1/processes/${pid}`).catch(() => null);
    if (!p) continue;
    ui.status.textContent = `${STEP_NAMES[step]}… ${Math.round(p.progress)}% · ${Math.round((Date.now() - run.started) / 60000)} phút`;
    if (!DONE.includes(p.state)) continue;
    detail = await api(`/v1/processes/${pid}/detail`);
    detail.state = p.state;
    break;
  }
  try { await harvest(step, detail); } catch (e) { toast(e.message, "err"); }
  delete project.jobs[step];
  running = null;
  await save();
  library = await api("/v1/media").catch(() => library);
  draw();
  const ok = detail.state === "SUCCEEDED";
  ui.status.textContent = ok ? `Xong sau ${Math.max(1, Math.round((Date.now() - run.started) / 60000))} phút.`
    : detail.state === "CANCELLED" ? "Đã hủy. Phần làm xong vẫn được giữ."
      : `Không làm được: ${detail.error?.message ?? detail.state}`;
  return ok;
}

async function harvest(step, detail) {
  const files = detail.files ?? [];
  if (step === "study") {
    const plan = files.find((f) => baseName(f.path).startsWith("ke-hoach"));
    if (!plan) return;
    const data = await (await fetch(artifactUrl(plan.artifact_id))).json();
    const old = new Map(project.scenes.filter((s) => s.image).map((s) => [s.text, s.image]));
    project.scenes = data.scenes.map((s) => ({ ...s, image: old.get(s.text) ?? "" })); // đoạn không đổi giữ tranh
    project.bible = data.bible;
    project.settings.stale = false;
    project.export = {};
  } else if (step === "illustrate") {
    for (const f of files.filter((x) => x.mime === "image/png")) {
      const scene = project.scenes.find((s) => baseName(f.path).startsWith(s.id));
      if (!scene || scene.image) continue;
      const blob = await (await fetch(artifactUrl(f.artifact_id))).blob();
      const saved = await api(`/v1/media/${encodeURIComponent(`tranh-${project.id}-${scene.id}.png`)}`, { method: "PUT", body: blob });
      scene.image = saved.name;
    }
  } else {
    const video = files.find((f) => f.mime === "video/mp4");
    const srt = files.find((f) => baseName(f.path).endsWith(".srt"));
    if (video) project.export = { video: video.artifact_id, subtitle: srt?.artifact_id ?? "" };
  }
}

const launch = (step) => startStep(step).catch((e) => { toast(e.message, "err"); running = null; draw(); });

function study() {
  if (running) return;
  if (!project.series.trim()) { toast("Nhập tên truyện đã", "err"); return; }
  if (flat(project.text).length < 100) { toast("Dán toàn văn tập truyện vào ô nội dung", "err"); return; }
  launch("study");
}
function paint() {
  if (!running && project.scenes.some((s) => !s.image)) launch("illustrate");
}
function film() {
  if (running || !project.scenes.length) return;
  const bare = project.scenes.filter((s) => !s.image).length;
  if (bare === project.scenes.length) { toast("Chưa có tranh nào: bấm Vẽ tranh trước", "err"); return; }
  if (bare && !confirm(`Còn ${bare} đoạn chưa có tranh. Vẫn dựng?`)) return;
  launch("render");
}
async function cancel() {
  if (running) await postJson(`/v1/processes/${running.pid}/cancel`, {}).catch((e) => toast(e.message, "err"));
}

// --- giao diện ------------------------------------------------------------------------------
function storyPanel() {
  const text = h("textarea", { rows: 14, placeholder: "Dán toàn văn tập truyện vào đây. Máy đọc đúng từng chữ, không tóm tắt, không cắt.", oninput: () => { project.text = text.value; changed(); } });
  text.value = project.text;
  ui.stats = h("p", { class: "hint" });
  ui.stale = h("p", { class: "rv-flag" }, "Chữ hoặc số tranh đã đổi: bấm “Tìm hiểu truyện” lại để video đọc đúng nội dung mới.");
  return h("div", { class: "panel" }, h("h3", {}, "1. Truyện"),
    h("div", { class: "row wrap" },
      field("Tên truyện", project.series, (v) => { project.series = v; saveSoon(); }),
      field("Tập số", project.volume, (v) => { project.volume = Number(v) || 0; saveSoon(); }, "number"),
      field("Tên tập", project.volume_title, (v) => { project.volume_title = v; saveSoon(); }),
      field("Thể loại", project.genre, (v) => { project.genre = v; saveSoon(); })),
    text,
    h("div", { class: "row wrap" }, picker("📄 Lấy chữ từ file (TXT, DOCX, EPUB, PDF)", ".txt,.md,.docx,.epub,.pdf", async (name) => {
      try {
        const doc = await api(`/v1/media/${encodeURIComponent(name)}/text`);
        project.text = project.text.trim() ? `${project.text.trim()}\n\n${doc.text}` : doc.text;
        changed(); draw();
      } catch (e) { toast(e.message, "err"); }
    })),
    ui.stats, ui.stale);
}

function voicePanel() {
  if (!voices.length) {
    return h("div", { class: "panel" }, h("h3", {}, "2. Giọng đọc"), h("p", { class: "rv-flag" }, "Chưa cài giọng đọc truyền cảm. Chạy: python -m providers.local_voice.install"));
  }
  const cards = voices.map((v, i) => h("div", { class: v.id === project.settings.voice ? "rd-voice on" : "rd-voice" },
    h("button", { class: "rd-pick", onclick: () => setSetting("voice", v.id) }, v.name),
    h("button", { class: "btn", title: `Nghe thử giọng ${v.name}`, onclick: () => { ui.player.src = `/v1/voices/${i}/sample`; ui.player.play().catch(() => toast("Chưa có câu đọc thử", "err")); } }, "▶")));
  return h("div", { class: "panel" }, h("h3", {}, "2. Giọng đọc"),
    h("p", { class: "hint" }, "Bấm ▶ để nghe thử, bấm tên để chọn."),
    h("div", { class: "rd-voices" }, ...cards), ui.player,
    h("div", { class: "row wrap" }, labelled("Cách đọc", select(MOODS, String(project.settings.expression), (v) => setSetting("expression", v)))));
}

function lookPanel() {
  const s = project.settings;
  const sounds = library.filter((m) => m.kind === "audio");
  return h("div", { class: "panel" }, h("h3", {}, "3. Hình ảnh"),
    chips(STYLES, s.style, (v) => setSetting("style", v)),
    h("div", { class: "row wrap" },
      labelled("Số tranh", select(DENSITY.map(([v, t]) => [v, t]), s.density, (v) => { s.density = v; changed(); draw(); })),
      labelled("Khung hình", select(ASPECTS, s.aspect, (v) => setSetting("aspect", v))),
      labelled("Nhạc nền", select([["none", "Không nhạc"], ["auto", "Nhạc nhẹ tự tạo"], ...sounds.map((m) => [m.name, m.name.slice(-30)])], s.music, (v) => setSetting("music", v))),
      labelled("Đọc tên truyện, số tập ở đầu", select([["yes", "Có"], ["no", "Không"]], s.intro ? "yes" : "no", (v) => setSetting("intro", v === "yes"))),
      field("Chữ thương hiệu", s.brand, (v) => { s.brand = v; saveSoon(); })),
    h("p", { class: "hint" }, "Hình là tranh tĩnh có máy quay và hiệu ứng, không phải phim 3D cử động."),
    h("div", { class: "row wrap" }, h("button", { class: "btn primary cv-go", disabled: Boolean(running), onclick: study }, project.scenes.length ? "🔎 Tìm hiểu lại truyện" : "🔎 Tìm hiểu truyện"),
      h("span", { class: "hint" }, "Máy đọc hết truyện, lập hồ sơ nhân vật và chia đoạn. Chưa vẽ gì.")));
}

function entry(list, i, look, title) {
  const item = list[i];
  const area = h("textarea", { rows: 2, placeholder: "Ngoại hình bằng tiếng Anh, vd: young man, long black hair, white robe", oninput: () => { item[look] = area.value; saveSoon(); } });
  area.value = item[look] ?? "";
  return h("div", { class: "rd-entry" },
    h("div", { class: "row between" }, h("strong", {}, item.name), h("span", { class: "hint" }, item.role ?? title),
      h("button", { class: "btn", title: "Bỏ", onclick: () => { list.splice(i, 1); saveSoon(); draw(); } }, "🗑")),
    area);
}

function biblePanel() {
  const bible = project.bible;
  const people = bible.characters ?? [];
  const places = bible.places ?? [];
  const name = h("input", { type: "text", placeholder: "Thêm nhân vật: gõ tên" });
  return h("div", { class: "panel" }, h("h3", {}, "4. Hồ sơ truyện (xem và sửa trước khi vẽ)"),
    h("p", { class: "hint" }, "Ngoại hình ở đây quyết định nhân vật được vẽ thế nào, và được dùng lại cho các tập sau."),
    ...people.map((_, i) => entry(people, i, "appearance_en", "nhân vật")),
    h("div", { class: "row wrap" }, name, h("button", { class: "btn", onclick: () => { if (name.value.trim()) { bible.characters = [...people, { name: name.value.trim(), role: "", appearance_en: "" }]; saveSoon(); draw(); } } }, "➕ Thêm")),
    places.length ? h("h3", {}, "Bối cảnh") : "",
    ...places.map((_, i) => entry(places, i, "look_en", "địa điểm")),
    h("div", { class: "row wrap" }, h("button", { class: "btn primary cv-go", disabled: Boolean(running) || project.settings.stale, onclick: paint },
      `🎨 Vẽ ${project.scenes.filter((s) => !s.image).length} tranh`)));
}

function sceneCard(scene, i) {
  const look = h("textarea", { rows: 2, oninput: () => { scene.visual = look.value; saveSoon(); } });
  look.value = scene.visual ?? "";
  return h("div", { class: project.settings.aspect === "16:9" ? "rv-scene rd-wide" : "rv-scene" },
    h("div", { class: "rv-shot" }, scene.image ? h("img", { src: rawUrl(scene.image), alt: `Tranh đoạn ${i + 1}`, loading: "lazy" }) : h("div", { class: "rv-empty" }, "Chưa có tranh")),
    h("div", { class: "rv-body" }, h("strong", {}, `Đoạn ${i + 1}`), h("p", { class: "rd-text" }, scene.text),
      h("div", { class: "row wrap" },
        h("button", { class: "btn", disabled: Boolean(running), onclick: () => { scene.image = ""; scene.seed = (scene.seed || 1) + 1000; save().then(paint); } }, "🎲 Vẽ lại"),
        picker("Đổi ảnh", ".jpg,.jpeg,.png,.webp", (name) => { scene.image = name; saveSoon(); draw(); })),
      h("details", {}, h("summary", { class: "hint" }, "Tả hình (tiếng Anh, không bắt buộc sửa)"), look)));
}

function scenesPanel() {
  const rest = project.scenes.length - shown;
  return h("div", { class: "panel" }, h("h3", {}, `5. Các đoạn (${project.scenes.length})`),
    ...project.scenes.slice(0, shown).map(sceneCard),
    rest > 0 ? h("button", { class: "btn", onclick: () => { shown += 24; draw(); } }, `Xem thêm ${rest} đoạn`) : "",
    h("div", { class: "row wrap" }, h("button", { class: "btn primary cv-go", disabled: Boolean(running) || project.settings.stale, onclick: film }, "🎬 Đọc và dựng video")));
}

function resultPanel() {
  const out = project.export;
  return h("div", { class: "panel" }, h("h3", {}, "6. Video của bạn"),
    h("video", { src: artifactUrl(out.video), controls: true, playsinline: true, preload: "metadata", class: "rd-result" }),
    h("div", { class: "row wrap" },
      h("a", { class: "btn primary", href: artifactUrl(out.video), download: `tap-${project.volume}.mp4` }, "⬇ Tải video"),
      out.subtitle ? h("a", { class: "btn", href: artifactUrl(out.subtitle), download: `tap-${project.volume}.srt` }, "⬇ Phụ đề") : "",
      h("button", { class: "btn", onclick: () => postJson("/v1/open-folder", { target: "artifacts", artifact_id: out.video }).catch((e) => toast(e.message, "err")) }, "📂 Mở thư mục"),
      h("button", { class: "btn", onclick: async () => { await save(); project = fresh(project.series, (project.volume || 0) + 1, structuredClone(project.bible)); shown = 12; ui.status.textContent = ""; draw(); } }, "➕ Làm tập tiếp theo")));
}

async function open(id) {
  running = null;
  shown = 12;
  project = await api(`/v1/stories/${id}`);
  project.jobs ??= {};
  ui.status.textContent = "";
  draw();
  const [step, pid] = Object.entries(project.jobs)[0] ?? [];
  if (step) follow(step, pid, id);
}

async function newEpisode(series) {
  let bible = {};
  let volume = 1;
  const latest = episodes.filter((e) => e.title === series).sort((a, b) => (b.volume ?? 0) - (a.volume ?? 0))[0];
  if (series && latest) { // tập sau dùng lại hồ sơ nhân vật của tập trước
    bible = (await api(`/v1/stories/${latest.id}`).catch(() => ({}))).bible ?? {};
    volume = (latest.volume ?? 0) + 1;
  }
  project = fresh(series, volume, bible);
  running = null;
  shown = 12;
  ui.status.textContent = "";
  draw();
}

async function drawList() {
  episodes = await api("/v1/stories").catch(() => []);
  if (project) return;
  const series = [...new Set(episodes.map((e) => e.title))];
  ui.body.replaceChildren(
    h("div", { class: "row" }, h("button", { class: "btn primary cv-go", onclick: () => newEpisode("") }, "➕ Truyện mới")),
    ...series.map((name) => h("div", { class: "panel" },
      h("div", { class: "row between" }, h("h3", {}, name), h("button", { class: "btn", onclick: () => newEpisode(name) }, "➕ Tập tiếp theo")),
      ...episodes.filter((e) => e.title === name).sort((a, b) => (a.volume ?? 0) - (b.volume ?? 0)).map((e) => h("div", { class: "row between" },
        h("span", {}, h("strong", {}, `Tập ${e.volume}`), e.volume_title ? ` · ${e.volume_title}` : "", h("span", { class: "hint" }, `${e.done ? " · đã có video" : ""}`)),
        h("span", {}, h("button", { class: "btn", onclick: () => open(e.id) }, "Mở"), " ",
          h("button", { class: "btn", onclick: async () => { if (confirm(`Xóa dự án tập ${e.volume} của “${name}”? Video đã dựng vẫn còn trong thư mục kết quả.`)) { await api(`/v1/stories/${e.id}`, { method: "DELETE" }); drawList(); } } }, "Xóa")))))));
}

function draw() {
  if (!page) return;
  ui.bar.hidden = !running;
  if (!project) { drawList(); return; }
  const scroll = window.scrollY;
  ui.body.replaceChildren(
    h("div", { class: "row" }, h("button", { class: "btn", onclick: async () => { await save(); project = null; running = null; ui.status.textContent = ""; draw(); } }, "← Danh sách truyện")),
    storyPanel(), voicePanel(), lookPanel(),
    project.scenes.length ? biblePanel() : "",
    project.scenes.length ? scenesPanel() : "",
    project.export.video ? resultPanel() : "");
  drawStats();
  window.scrollTo(0, scroll);
}

function build() {
  ui.body = h("div", {});
  ui.status = h("span", {});
  ui.player = h("audio", { controls: true, class: "rd-player" });
  ui.bar = h("button", { class: "btn", onclick: cancel }, "Hủy");
  ui.bar.hidden = true;
  return h("div", {},
    ...intro("Đọc truyện", "Dán toàn văn một tập, chọn giọng, máy tìm hiểu truyện rồi vẽ tranh và đọc thành video. Chạy trên máy bạn."),
    ui.body,
    h("div", { class: "rv-status" }, ui.status, ui.bar));
}

export async function render(root) {
  [voices, library] = await Promise.all([api("/v1/voices").catch(() => []), api("/v1/media")]);
  page ??= build();
  root.replaceChildren(page);
  if (!running) draw();
}
