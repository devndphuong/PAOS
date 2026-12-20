// Review truyện & sách (ADR-0049): đưa tư liệu -> chọn kiểu -> Tạo -> duyệt -> Dựng -> tải về.
// Không có gì tự chạy khi chưa bấm. Dự án lưu ở máy nên đóng app rồi mở lại vẫn làm tiếp được.
import { api, h, toast, intro, postJson } from "./lib.js";

const CATEGORIES = [["manga", "Manga"], ["manhwa", "Manhwa"], ["manhua", "Manhua"], ["comics", "Comics"], ["novel", "Tiểu thuyết"], ["fantasy", "Truyện giả tưởng"], ["fiction", "Hư cấu khác"], ["nonfiction", "Sách phi hư cấu"], ["business", "Sách kinh doanh"], ["education", "Sách học thuật"], ["selfhelp", "Phát triển bản thân"]];
const STYLES = [["cinematic", "🎬 Điện ảnh"], ["anime", "🌸 Anime"], ["documentary", "📽 Tài liệu"], ["editorial", "📰 Biên tập"], ["fantasy", "🐉 Giả tưởng"], ["professional", "📊 Phân tích"], ["viral", "🔥 Viral ngắn"]];
const FORMATS = [["quick", "Review nhanh"], ["complete", "Review đầy đủ"], ["summary", "Tóm tắt truyện"], ["characters", "Phân tích nhân vật"], ["recommendation", "Gợi ý nên đọc"], ["analysis", "Phân tích chuyên sâu"], ["storytelling", "Kể chuyện"]];
const DURATIONS = [["30", "Khoảng 30 giây"], ["60", "Khoảng 1 phút"], ["90", "Khoảng 1,5 phút"], ["180", "Khoảng 3 phút"]];
const ASPECTS = [["9:16", "Dọc 9:16"], ["16:9", "Ngang 16:9"]];
const SECTIONS = { hook: "Mở đầu", intro: "Giới thiệu", main: "Nội dung", story: "Kể chuyện", character: "Nhân vật", analysis: "Phân tích", support: "Dẫn chứng", reason: "Lý do đọc", for_whom: "Dành cho ai", evaluation: "Đánh giá", conclusion: "Kết luận" };
const FROM_SOURCE = [["premise", "Tiền đề"], ["events", "Sự kiện chính"], ["conflicts", "Mâu thuẫn"], ["key_ideas", "Luận điểm chính"]];
const AI_VIEW = [["genre", "Thể loại"], ["themes", "Chủ đề"], ["audience", "Người đọc phù hợp"], ["strengths", "Điểm mạnh"], ["weaknesses", "Điểm yếu"], ["practical_value", "Giá trị thực tế"], ["verdict", "Nhận xét chung"], ["not_for", "Ai có thể không thích"], ["missing", "Tư liệu chưa cho biết"]];
const DONE = ["SUCCEEDED", "FAILED", "CANCELLED", "FAILED_FINAL"];
const STEP_NAMES = { plan: "Đang đọc, phân tích và viết lời (vài phút)", illustrate: "Đang vẽ tranh (mỗi tranh 1–2 phút)", render: "Đang đọc giọng và dựng video" };
const rawUrl = (name) => `/v1/media/${encodeURIComponent(name)}/raw`;
const artifactUrl = (id) => `/v1/artifacts/${id}/raw`;
const baseName = (path) => String(path).split(/[\\/]/).pop();

let page = null;
let project = null; // dự án đang mở
let library = [];
let running = null; // { step, pid, text }
let saveTimer = null;

const fresh = () => ({
  id: `rv-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
  title: "", author: "", category: "novel", source_text: "", source_file: "", cover: "",
  settings: { format: "quick", duration: "60", spoiler: false, style: "cinematic", aspect: "9:16", brand: "RevAll", logo: "" },
  analysis: {}, coverage: {}, scenes: [], jobs: {}, export: {},
});

async function save() {
  clearTimeout(saveTimer);
  if (!project) return;
  await api(`/v1/reviews/${project.id}`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(project) })
    .catch((e) => toast(`Chưa lưu được: ${e.message}`, "err"));
}
const saveSoon = () => { clearTimeout(saveTimer); saveTimer = setTimeout(save, 600); };

const chips = (options, value, onpick) => h("div", { class: "row wrap" }, ...options.map(([v, label]) => h("button", { class: v === value ? "cv-chip on" : "cv-chip", onclick: () => onpick(v) }, label)));
const select = (options, value, onchange) => {
  const el = h("select", { onchange: () => onchange(el.value) }, ...options.map(([v, t]) => h("option", { value: v }, t)));
  el.value = value ?? "";
  return el;
};
const labelled = (label, control) => h("label", { class: "fld" }, h("span", {}, label), control);
function field(label, value, onchange, hint = "") {
  const el = h("input", { type: "text", placeholder: hint, oninput: () => onchange(el.value) });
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

// --- chạy việc ------------------------------------------------------------------------------
async function startStep(step) {
  const names = { plan: "phân tích", illustrate: "vẽ tranh", render: "dựng video" };
  const job = await postJson("/v1/jobs", {
    intent: "review.video", name: `review ${names[step]} · ${(project.title || "chưa tên").slice(0, 40)}`,
    spec: { review: { mode: step, project } },
  });
  project.jobs = { [step]: job.pid };
  await save();
  return follow(step, job.pid, project.id);
}

// Đợi một việc xong rồi nhận kết quả vào dự án. Trả true nếu việc thành công.
async function follow(step, pid, projectId) {
  const run = { step, pid, started: Date.now() };
  running = run;
  ui.status.textContent = `${STEP_NAMES[step]}…`;
  draw();
  let detail = null;
  for (;;) {
    await new Promise((r) => setTimeout(r, 1500));
    if (running !== run || project?.id !== projectId) return false; // đã mở dự án khác
    const p = await api(`/v1/processes/${pid}`).catch(() => null);
    if (!p) continue;
    ui.status.textContent = `${STEP_NAMES[step]}… ${Math.round(p.progress)}% · ${Math.round((Date.now() - run.started) / 1000)}s`;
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
  ui.status.textContent = ok ? `Xong sau ${Math.round((Date.now() - run.started) / 1000)}s.`
    : detail.state === "CANCELLED" ? "Đã hủy. Phần làm xong vẫn được giữ."
      : `Không làm được: ${detail.error?.message ?? detail.state}`;
  return ok;
}

async function harvest(step, detail) {
  const files = detail.files ?? [];
  if (step === "plan") {
    const plan = files.find((f) => baseName(f.path).startsWith("ke-hoach"));
    if (!plan) return;
    const data = await (await fetch(artifactUrl(plan.artifact_id))).json();
    Object.assign(project, { title: data.title, author: data.author, analysis: data.analysis, scenes: data.scenes, coverage: data.coverage, export: {} });
  } else if (step === "illustrate") { // việc hỏng giữa chừng vẫn nhận các tranh đã vẽ xong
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

async function create() {
  if (running) return;
  if (!project.source_file && project.source_text.trim().length < 300) {
    toast("Cần tư liệu: dán ít nhất vài đoạn mô tả nội dung (300 ký tự) hoặc tải file. Chỉ có tên thì máy sẽ bịa.", "err");
    return;
  }
  if (project.scenes.length && !confirm("Tạo lại sẽ thay kịch bản và tranh đang có. Tiếp tục?")) return;
  project.scenes = [];
  project.export = {};
  if (await startStep("plan").catch((e) => { toast(e.message, "err"); running = null; draw(); return false; })) await illustrate();
}

async function illustrate() {
  if (running || !project.scenes.some((s) => !s.image)) return;
  await startStep("illustrate").catch((e) => { toast(e.message, "err"); running = null; draw(); });
}

async function render_video() {
  if (running || !project.scenes.length) return;
  const bare = project.scenes.filter((s) => !s.image).length;
  if (bare && !confirm(`Còn ${bare} cảnh chưa có tranh (sẽ dùng nền màu). Vẫn dựng?`)) return;
  await startStep("render").catch((e) => { toast(e.message, "err"); running = null; draw(); });
}

async function cancel() {
  if (running) await postJson(`/v1/processes/${running.pid}/cancel`, {}).catch((e) => toast(e.message, "err"));
}

// --- giao diện ------------------------------------------------------------------------------
const ui = {};

function sourcePanel() {
  const text = h("textarea", { rows: 9, placeholder: "Dán tóm tắt nội dung, các chương bạn đã đọc, ghi chú và cảm nhận của bạn… Càng đầy đủ, bài review càng đúng.", oninput: () => { project.source_text = text.value; saveSoon(); } });
  text.value = project.source_text;
  return h("div", { class: "panel" }, h("h3", {}, "1. Tác phẩm"),
    h("div", { class: "row wrap" },
      field("Tên truyện / sách", project.title, (v) => { project.title = v; saveSoon(); }),
      field("Tác giả (nếu biết)", project.author, (v) => { project.author = v; saveSoon(); }),
      labelled("Loại", select(CATEGORIES, project.category, (v) => { project.category = v; saveSoon(); }))),
    text,
    h("div", { class: "row wrap" },
      picker("📄 Tải file (TXT, DOCX, EPUB, PDF)", ".txt,.md,.docx,.epub,.pdf", (name) => { project.source_file = name; saveSoon(); draw(); }),
      project.source_file ? h("span", { class: "hint" }, `Đã chọn: ${project.source_file} `, h("button", { class: "btn", onclick: () => { project.source_file = ""; saveSoon(); draw(); } }, "Bỏ")) : "",
      picker("🖼 Ảnh bìa (không bắt buộc)", ".jpg,.jpeg,.png,.webp", (name) => { project.cover = name; saveSoon(); draw(); }),
      project.cover ? h("img", { class: "rv-cover", src: rawUrl(project.cover), alt: "Bìa" }) : ""),
    h("p", { class: "hint" }, "Chỉ dùng nội dung bạn có quyền dùng. Video là bình luận của bạn, không chép lại tác phẩm."));
}

function stylePanel() {
  const s = project.settings;
  return h("div", { class: "panel" }, h("h3", {}, "2. Kiểu video"),
    chips(STYLES, s.style, (v) => setSetting("style", v)),
    h("div", { class: "row wrap" },
      labelled("Dạng", select(FORMATS, s.format, (v) => setSetting("format", v))),
      labelled("Độ dài", select(DURATIONS, String(s.duration), (v) => setSetting("duration", v))),
      labelled("Khung hình", select(ASPECTS, s.aspect, (v) => setSetting("aspect", v))),
      labelled("Tiết lộ nội dung", select([["no", "Không tiết lộ đoạn kết"], ["yes", "Được tiết lộ (spoiler)"]], s.spoiler ? "yes" : "no", (v) => setSetting("spoiler", v === "yes")))),
    h("div", { class: "row wrap" },
      field("Chữ thương hiệu", s.brand, (v) => { s.brand = v; saveSoon(); }),
      picker("Logo (PNG)", ".png,.jpg,.jpeg,.webp", (name) => setSetting("logo", name)),
      s.logo ? h("span", { class: "hint" }, `${s.logo} `, h("button", { class: "btn", onclick: () => setSetting("logo", "") }, "Bỏ")) : ""),
    h("div", { class: "row wrap" }, h("button", { class: "btn primary cv-go", disabled: Boolean(running), onclick: create }, project.scenes.length ? "✨ Tạo lại từ đầu" : "✨ Tạo kịch bản và tranh"),
      h("span", { class: "hint" }, "Giọng đọc: tiếng Việt trên máy. Khoảng 10–20 phút cho video 1 phút.")));
}

const value = (v) => (Array.isArray(v) ? h("ul", {}, ...v.map((x) => h("li", {}, String(x)))) : h("p", {}, String(v)));
const block = (keys, data) => keys.filter(([k]) => data[k] && data[k].length).map(([k, label]) => h("div", {}, h("strong", {}, label), value(data[k])));

function analysisPanel() {
  const a = project.analysis;
  const c = project.coverage;
  const people = (a.characters ?? []).map((p) => h("li", {}, h("strong", {}, p.name), `: ${p.role}`, p.motivation ? ` · ${p.motivation}` : ""));
  const scores = (a.ratings ?? []).map((r) => h("li", {}, `${r.criterion}: ${"★".repeat(r.score)}${"☆".repeat(5 - r.score)} · ${r.why}`));
  return h("details", { class: "panel" }, h("summary", {}, "Phân tích tác phẩm (bấm để xem)"),
    c.chars ? h("p", { class: "hint" }, `Máy đã đọc ${c.read?.toLocaleString("vi-VN")} / ${c.chars.toLocaleString("vi-VN")} ký tự tư liệu.${c.ending_hidden ? " Đoạn cuối được giấu khỏi máy để không lộ kết." : ""}`) : "",
    h("h3", {}, "Rút từ tư liệu của bạn"), ...block(FROM_SOURCE, a),
    people.length ? h("div", {}, h("strong", {}, "Nhân vật"), h("ul", {}, ...people)) : "",
    h("h3", {}, "Nhận định của AI (không phải sự thật, hãy kiểm lại)"), ...block(AI_VIEW, a),
    scores.length ? h("div", {}, h("strong", {}, "Chấm điểm gợi ý"), h("ul", {}, ...scores)) : "");
}

function move(i, step) {
  const j = i + step;
  if (j < 0 || j >= project.scenes.length) return;
  [project.scenes[i], project.scenes[j]] = [project.scenes[j], project.scenes[i]];
  saveSoon(); draw();
}

function sceneCard(scene, i) {
  const words = h("textarea", { rows: 3, oninput: () => { scene.narration = words.value; saveSoon(); } });
  words.value = scene.narration;
  const look = h("textarea", { rows: 2, oninput: () => { scene.prompt = look.value; saveSoon(); } });
  look.value = scene.prompt ?? "";
  const busy = Boolean(running);
  return h("div", { class: "rv-scene" },
    h("div", { class: "rv-shot" }, scene.image ? h("img", { src: rawUrl(scene.image), alt: `Tranh cảnh ${i + 1}`, loading: "lazy" }) : h("div", { class: "rv-empty" }, "Chưa có tranh")),
    h("div", { class: "rv-body" },
      h("div", { class: "row between" }, h("strong", {}, `Cảnh ${i + 1} · ${SECTIONS[scene.section] ?? "Cảnh"}`),
        h("span", {}, h("button", { class: "btn", title: "Lên", onclick: () => move(i, -1) }, "↑"), " ", h("button", { class: "btn", title: "Xuống", onclick: () => move(i, 1) }, "↓"), " ",
          h("button", { class: "btn", title: "Bỏ cảnh", onclick: () => { project.scenes.splice(i, 1); saveSoon(); draw(); } }, "🗑"))),
      words,
      (scene.flags ?? []).length ? h("p", { class: "rv-flag" }, `⚠ ${scene.flags.join(" · ")}`) : "",
      h("div", { class: "row wrap" },
        h("button", { class: "btn", disabled: busy, onclick: () => { scene.image = ""; scene.seed = (scene.seed || 1) + 1000; save().then(illustrate); } }, "🎲 Vẽ lại"),
        picker("Đổi ảnh", ".jpg,.jpeg,.png,.webp", (name) => { scene.image = name; saveSoon(); draw(); }),
        picker(scene.voice_file ? "🎙 Đổi giọng của tôi" : "🎙 Dùng giọng của tôi", ".wav,.mp3,.m4a,.ogg", (name) => { scene.voice_file = name; saveSoon(); draw(); }),
        scene.voice_file ? h("button", { class: "btn", onclick: () => { scene.voice_file = ""; saveSoon(); draw(); } }, "Dùng lại giọng máy") : "",
        labelled("Giây tối thiểu (0 = theo lời)", (() => { const el = h("input", { type: "number", min: 0, max: 120, step: 1, onchange: () => { scene.duration = Number(el.value) || 0; saveSoon(); } }); el.value = scene.duration || 0; return el; })())),
      h("details", {}, h("summary", { class: "hint" }, "Tả hình để vẽ (tiếng Anh, không bắt buộc sửa)"), look)));
}

function reviewPanel() {
  const missing = project.scenes.filter((s) => !s.image).length;
  return h("div", { class: "panel" }, h("h3", {}, "3. Duyệt cảnh (không bắt buộc sửa)"),
    ...project.scenes.map(sceneCard),
    h("div", { class: "row wrap" },
      missing ? h("button", { class: "btn", disabled: Boolean(running), onclick: illustrate }, `Vẽ ${missing} tranh còn thiếu`) : "",
      h("button", { class: "btn primary cv-go", disabled: Boolean(running), onclick: render_video }, "🎬 Dựng video")));
}

function resultPanel() {
  const out = project.export;
  return h("div", { class: "panel" }, h("h3", {}, "4. Video của bạn"),
    h("video", { src: artifactUrl(out.video), controls: true, playsinline: true, preload: "metadata", class: `cv-video r${project.settings.aspect.replace(":", "x")} rv-result` }),
    h("div", { class: "row wrap" },
      h("a", { class: "btn primary", href: artifactUrl(out.video), download: "review.mp4" }, "⬇ Tải video"),
      out.subtitle ? h("a", { class: "btn", href: artifactUrl(out.subtitle), download: "phu-de.srt" }, "⬇ Phụ đề") : "",
      h("button", { class: "btn", onclick: () => postJson("/v1/open-folder", { target: "artifacts", artifact_id: out.video }).catch((e) => toast(e.message, "err")) }, "📂 Mở thư mục")),
    h("p", { class: "hint" }, "Tranh do máy vẽ, không phải hình chính thức của tác phẩm. Sửa lời hay ảnh rồi bấm Dựng lại: chỉ cảnh đổi mới dựng lại."));
}

async function open(id) {
  running = null;
  project = await api(`/v1/reviews/${id}`);
  project.jobs ??= {};
  ui.status.textContent = "";
  draw();
  const [step, pid] = Object.entries(project.jobs)[0] ?? [];
  if (step) follow(step, pid, id).then((ok) => { if (ok && step === "plan") illustrate(); });
}

async function drawList() {
  const list = await api("/v1/reviews").catch(() => []);
  ui.body.replaceChildren(
    h("div", { class: "row" }, h("button", { class: "btn primary cv-go", onclick: () => { project = fresh(); running = null; ui.status.textContent = ""; draw(); } }, "➕ Dự án review mới")),
    list.length ? h("div", { class: "panel" }, h("h3", {}, "Dự án đã lưu"), ...list.map((r) => h("div", { class: "row between" },
      h("span", {}, h("strong", {}, r.title), h("span", { class: "hint" }, ` · ${r.scenes} cảnh${r.done ? " · đã có video" : ""}`)),
      h("span", {}, h("button", { class: "btn", onclick: () => open(r.id) }, "Mở"), " ",
        h("button", { class: "btn", onclick: async () => { if (confirm(`Xóa dự án “${r.title}”? Video đã dựng vẫn còn trong thư mục kết quả.`)) { await api(`/v1/reviews/${r.id}`, { method: "DELETE" }); drawList(); } } }, "Xóa"))))) : "");
}

function draw() {
  if (!page) return;
  if (!project) { drawList(); return; }
  const scroll = window.scrollY;
  ui.body.replaceChildren(
    h("div", { class: "row" }, h("button", { class: "btn", onclick: () => { save(); project = null; running = null; ui.status.textContent = ""; draw(); } }, "← Danh sách dự án")),
    sourcePanel(), stylePanel(),
    project.scenes.length ? analysisPanel() : "",
    project.scenes.length ? reviewPanel() : "",
    project.export.video ? resultPanel() : "");
  ui.bar.hidden = !running;
  window.scrollTo(0, scroll);
}

function build() {
  ui.body = h("div", {});
  ui.status = h("span", {});
  ui.bar = h("button", { class: "btn", onclick: cancel }, "Hủy");
  ui.bar.hidden = true;
  return h("div", {},
    ...intro("Review truyện & sách", "Đưa tư liệu, chọn kiểu, bấm Tạo: máy phân tích, viết lời, vẽ tranh, đọc giọng và dựng video. Tất cả chạy trên máy bạn."),
    ui.body,
    h("div", { class: "rv-status" }, ui.status, ui.bar));
}

export async function render(root) {
  library = await api("/v1/media");
  page ??= build();
  root.replaceChildren(page);
  if (!running) draw();
}
