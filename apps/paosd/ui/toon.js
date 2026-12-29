// Hoạt hình kể chuyện (ADR-0053): 8 bước từ chữ tiếng Việt tới video.
// Người dùng LUÔN phải xem kịch bản và bấm Xác nhận; máy chủ cũng từ chối dựng bản chưa xác nhận.
import { api, h, toast, intro, postJson } from "./lib.js";

const ICONS = { conversation: "💬", story: "📖", education: "🎓", concept: "💡", analysis: "🔍", comparison: "⚖️", debate: "🗣", documentary: "🎥", news: "📰", product: "🛍" };
const LENGTH_NAMES = { 30: "Khoảng 30 giây", 60: "Khoảng 1 phút", 120: "Khoảng 2 phút", 180: "Khoảng 3 phút" };
const ASPECTS = [["16:9", "Ngang 16:9 (YouTube)"], ["9:16", "Dọc 9:16 (TikTok, Reels)"], ["1:1", "Vuông 1:1"]];
const SUBS = [["yes", "Theo tiếng nói"], ["both", "Song ngữ (thêm tiếng gốc)"], ["none", "Không phụ đề"]];
const LOOKS = [["karaoke", "Chữ sáng theo tiếng"], ["pop", "Từ đang nói nảy lên"], ["box", "Có khung nền"], ["outline", "Chữ trắng viền đen"]];
const SIZES = [["small", "Nhỏ"], ["medium", "Vừa"], ["large", "Lớn"]];
const PLACES = [["bottom", "Dưới cùng"], ["lower", "Cao hơn một chút"], ["top", "Trên cùng"]];
const FONTS = [["BeVietnamPro", "Be Vietnam Pro"], ["Rounded", "Bahnschrift"], ["Serif", "Cambria (có chân)"]];
const CARD_NAMES = { points: "Ý chính", steps: "Các bước", bars: "Biểu đồ cột", number: "Con số", versus: "So sánh hai cột" };
const STEPS = ["Nội dung", "Hình thức", "Ngôn ngữ", "AI viết và dịch", "Kiểm tra, xác nhận", "Hình, giọng, phụ đề", "Tạo video", "Kết quả"];
const DONE = ["SUCCEEDED", "FAILED", "CANCELLED", "FAILED_FINAL"];
const STEP_NAMES = { write: "Đang viết và dịch kịch bản", translate: "Đang dịch lại câu đã sửa", make: "Đang tạo video", draft: "Đang tạo bản nháp" };
const SAMPLE = "Lan: Minh ơi, tớ đậu phỏng vấn rồi!\nMinh: Thật á? Cậu giỏi quá!\nLan: Nhưng mà... tớ phải chuyển vào Sài Gòn.\nMinh: Tớ sẽ nhớ cậu lắm.";
const artifactUrl = (id) => `/v1/artifacts/${id}/raw`;
const baseName = (path) => String(path).split(/[\\/]/).pop();

let page = null;
let project = null;
let options = null;
let library = [];
let running = null;
let saveTimer = null;
const ui = {};

const fresh = () => ({
  id: `tn-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`, title: "", text: "",
  settings: { form: options.defaults.form, language: "vi", length: 60, theme: "", style: options.defaults.style, aspect: "16:9", engine: options.ready.chatgpt ? "chatgpt" : "local", subtitles: "yes", captions: { look: "karaoke", size: "medium", place: "bottom", font: "BeVietnamPro" }, music: "auto", picture: "" },
  script: {}, confirmed: {}, jobs: {}, export: {},
});

// Phải giống hệt `fingerprint` ở agents/dialogue/agent.py: đây là thứ người dùng đã đồng ý.
const fingerprint = (script) => ({ language: script.language || "vi", lines: (script.lines ?? []).map((x) => [x.speaker, x.original, x.spoken]) });
const basis = () => { const s = project.settings; return JSON.stringify([project.text.trim(), s.form, s.language, s.form === "conversation" ? 0 : s.length, s.theme]); };
const written = () => (project.script.lines ?? []).length > 0;
const outdated = () => written() && project.settings.basis !== basis();
const confirmed = () => written() && !outdated() && JSON.stringify(project.confirmed) === JSON.stringify(fingerprint(project.script));
const stale = () => (project.script.lines ?? []).filter((x) => x.stale).length;
const lang = (id) => options.languages.find((x) => x.id === id) ?? { name: id, native: id };
const formOf = () => options.forms.find((x) => x.id === project.settings.form) ?? options.forms[0];

async function save() {
  clearTimeout(saveTimer);
  if (!project || (!project.text.trim() && !written())) return;
  project.title = project.script.title || project.text.trim().split("\n")[0].slice(0, 60);
  await api(`/v1/toons/${project.id}`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(project) })
    .catch((e) => toast(`Chưa lưu được: ${e.message}`, "err"));
}
const saveSoon = () => { clearTimeout(saveTimer); saveTimer = setTimeout(save, 700); };

const chips = (list, value, onpick) => h("div", { class: "row wrap" }, ...list.map(([v, label]) => h("button", { class: v === value ? "cv-chip on" : "cv-chip", "aria-pressed": String(v === value), onclick: () => onpick(v) }, label)));
const select = (list, value, onchange) => {
  const el = h("select", { onchange: () => onchange(el.value) }, ...list.map(([v, t]) => h("option", { value: v }, t)));
  el.value = value ?? "";
  return el;
};
const labelled = (label, control) => h("label", { class: "fld" }, h("span", {}, label), control);
const setSetting = (key, value) => { project.settings[key] = value; saveSoon(); draw(); };
const setCaption = (key, value) => { project.settings.captions = { ...project.settings.captions, [key]: value }; saveSoon(); draw(); };
function area(value, oninput, rows = 2, placeholder = "") {
  const el = h("textarea", { rows, placeholder, oninput: () => oninput(el.value) });
  el.value = value ?? "";
  return el;
}
function picker(label, accept, done) {
  const input = h("input", { type: "file", accept, hidden: true });
  input.addEventListener("change", async () => {
    for (const f of input.files) {
      try { await done((await api(`/v1/media/${encodeURIComponent(f.name)}`, { method: "PUT", body: f })).name); }
      catch (e) { toast(`${f.name}: ${e.message}`, "err"); }
    }
  });
  return h("span", {}, input, h("button", { class: "btn", onclick: () => input.click() }, label));
}

// --- chạy việc ------------------------------------------------------------------------------
async function startStep(step) {
  const names = { write: "viết kịch bản", translate: "dịch lại", make: "tạo video", draft: "bản nháp" };
  const sent = structuredClone(project);
  sent.settings.preview = step === "draft";
  if (step === "write") sent.script = {};
  const job = await postJson("/v1/jobs", { intent: "toon.make", name: `${names[step]} · ${(project.script.title || project.text).slice(0, 40)}`, spec: { toon: { mode: step === "draft" ? "make" : step, project: sent } } });
  project.jobs = { [step]: job.pid };
  if (step === "write") project.settings.pending = basis(); // chữ có thể đổi trong lúc máy viết
  await save();
  return follow(step, job.pid, project.id);
}

async function follow(step, pid, projectId) {
  const run = { step, pid, started: Date.now(), percent: 0 };
  running = run;
  draw();
  let detail = null;
  for (;;) {
    await new Promise((r) => setTimeout(r, 1500));
    if (running !== run || project?.id !== projectId) return false;
    const p = await api(`/v1/processes/${pid}`).catch(() => null);
    if (!p) continue;
    run.percent = Math.round(p.progress ?? 0);
    showProgress();
    if (!DONE.includes(p.state)) continue;
    detail = await api(`/v1/processes/${pid}/detail`);
    detail.state = p.state;
    break;
  }
  try { await harvest(step, detail); } catch (e) { toast(e.message, "err"); }
  delete project.jobs[step];
  running = null;
  await save();
  const seconds = Math.round((Date.now() - run.started) / 1000);
  const ok = detail.state === "SUCCEEDED";
  ui.message = ok ? `Xong sau ${seconds} giây.` : detail.state === "CANCELLED" ? "Đã hủy. Phần làm xong vẫn được giữ."
    : `Không làm được: ${[detail.error?.message ?? detail.state, detail.error?.hint].filter(Boolean).join(". ")}`;
  draw();
  document.getElementById(ok && step === "write" ? "tn-5" : ok && step !== "translate" ? "tn-8" : "tn-none")?.scrollIntoView({ behavior: "smooth" });
  return ok;
}

async function harvest(step, detail) {
  if (detail.state !== "SUCCEEDED") return;
  const files = detail.files ?? [];
  if (step === "write" || step === "translate") {
    const plan = files.find((f) => baseName(f.path).startsWith("kich-ban"));
    if (!plan) throw new Error("Không thấy kịch bản vừa viết");
    project.script = await (await fetch(artifactUrl(plan.artifact_id))).json();
    project.confirmed = {};
    if (step === "write") { project.settings.basis = project.settings.pending; project.export = {}; }
    return;
  }
  const video = files.find((f) => f.mime === "video/mp4");
  const srt = files.find((f) => baseName(f.path).endsWith(".srt"));
  if (video) project.export = { video: video.artifact_id, subtitle: srt?.artifact_id ?? "", draft: step === "draft" };
}

const launch = (step) => { ui.message = ""; startStep(step).catch((e) => { toast(e.message, "err"); running = null; draw(); }); };
async function cancel() {
  if (running) await postJson(`/v1/processes/${running.pid}/cancel`, {}).catch((e) => toast(e.message, "err"));
}
function write() {
  if (running) return;
  if (!project.text.trim()) { toast("Nhập nội dung ở bước 1 trước", "err"); return; }
  const edited = written() && project.script.lines.some((x) => x.edited);
  if (edited && !confirm("Viết lại sẽ thay kịch bản bạn đã sửa. Vẫn viết lại?")) return;
  launch("write");
}

// Máy chủ chỉ báo phần trăm; các mốc này là mốc agent báo (agents/dialogue/agent.py).
const PHASES = [[55, "diễn và dựng hình"], [32, "vẽ bối cảnh và thu giọng"], [0, "chuẩn bị"]];
function showProgress() {
  if (!running || !ui.fill) return;
  const text = ["make", "draft"].includes(running.step) ? PHASES.find(([at]) => running.percent >= at)[1] : "";
  ui.fill.style.width = `${running.percent}%`;
  ui.label.textContent = `${STEP_NAMES[running.step]}… ${running.percent}% · ${Math.round((Date.now() - running.started) / 1000)} giây${text ? ` · ${text}` : ""}`;
}
function progressBar(...steps) {
  if (!running || !steps.includes(running.step)) return "";
  ui.fill = h("div", { class: "tn-fill" });
  ui.label = h("span", {});
  const bar = h("div", { class: "tn-progress", role: "status" }, h("div", { class: "tn-track" }, ui.fill), h("div", { class: "row between" }, ui.label, h("button", { class: "btn", onclick: cancel }, "Hủy")));
  showProgress();
  return bar;
}

// --- 8 bước ---------------------------------------------------------------------------------
function step(n, title, open, ...children) {
  return h("section", { class: open ? "panel tn-step" : "panel tn-step off", id: `tn-${n}` }, h("h3", {}, h("span", { class: "tn-no" }, String(n)), title), ...children);
}

function contentStep() {
  const talk = project.settings.form === "conversation";
  const count = h("p", { class: "hint" });
  const tell = () => { count.textContent = `${project.text.trim().length.toLocaleString("vi-VN")} ký tự. ${talk ? "Mỗi dòng một lời, dạng “Tên: lời nói”. Không ghi tên cũng được." : "Viết càng đủ ý thì kịch bản càng đúng; chỉ ghi đề tài cũng được."}`; };
  const box = area(project.text, (v) => { project.text = v; tell(); saveSoon(); drawSoon(); }, 9, talk ? SAMPLE : "Nhập nội dung, ý chính hoặc bài viết bằng tiếng Việt.");
  tell();
  return step(1, "Nội dung của bạn", true, box, count, h("div", { class: "row wrap" },
    picker("📄 Lấy chữ từ file (TXT, DOCX, EPUB, PDF)", ".txt,.md,.docx,.epub,.pdf", async (name) => {
      const doc = await api(`/v1/media/${encodeURIComponent(name)}/text`);
      project.text = project.text.trim() ? `${project.text.trim()}\n\n${doc.text}` : doc.text;
      saveSoon(); draw();
    }),
    talk && !project.text.trim() ? h("button", { class: "btn", onclick: () => { project.text = SAMPLE; saveSoon(); draw(); } }, "Dùng thử hội thoại mẫu") : ""));
}

function formStep() {
  const now = formOf();
  return step(2, "Hình thức", true,
    h("div", { class: "tn-forms" }, ...options.forms.map((f) => h("button", { class: f.id === now.id ? "tn-form on" : "tn-form", "aria-pressed": String(f.id === now.id), onclick: () => setSetting("form", f.id) }, h("strong", {}, `${ICONS[f.id] ?? "🎬"} ${f.name}`), h("small", {}, f.about)))),
    now.beats.length ? h("details", {}, h("summary", { class: "hint" }, `Mạch của “${now.name}”: ${now.beats.length} phần`), h("ol", { class: "tn-beats" }, ...now.beats.map((b) => h("li", {}, b)))) : "",
    now.facts_only ? h("p", { class: "hint" }, "Hình thức này chỉ dùng dữ kiện có trong nội dung bạn nhập, máy không được tự thêm.") : "");
}

function languageStep() {
  const s = project.settings;
  const talk = s.form === "conversation";
  return step(3, "Ngôn ngữ của video", true,
    chips(options.languages.map((x) => [x.id, x.id === "vi" ? x.native : `${x.native} · ${x.name}`]), s.language, (v) => setSetting("language", v)),
    s.language !== "vi" && !options.ready.voice_other ? h("p", { class: "rv-flag" }, "Chưa cài giọng cho ngôn ngữ này. Chạy: python -m providers.local_voice.polyglot") : "",
    h("div", { class: "row wrap" },
      talk ? "" : labelled("Độ dài", select(options.lengths.map((x) => [String(x), LENGTH_NAMES[x] ?? `${x} giây`]), String(s.length), (v) => setSetting("length", Number(v)))),
      labelled("Không khí", select([["", "Theo hình thức"], ...options.themes.map((t) => [t.id, t.name])], s.theme, (v) => setSetting("theme", v))),
      labelled("Ai viết và dịch", select([["chatgpt", "ChatGPT miễn phí (viết hay hơn)"], ["local", "Mô hình trên máy (chữ không rời máy)"]], s.engine, (v) => setSetting("engine", v)))),
    s.engine === "chatgpt"
      ? (options.ready.chatgpt ? h("p", { class: "hint" }, "Nội dung ở bước 1 sẽ được gửi tới OpenAI qua tài khoản ChatGPT của bạn.") : h("p", { class: "rv-flag" }, "Chưa đăng nhập ChatGPT. ", h("a", { href: "#settings" }, "Mở Cài đặt để đăng nhập"), ", hoặc chọn mô hình trên máy."))
      : h("p", { class: "hint" }, "Mô hình trên máy viết đơn giản hơn và dịch có thể sai: hãy đọc kỹ ở bước 5."));
}

function writeStep() {
  const s = project.settings;
  const ready = project.text.trim().length > 0;
  return step(4, "AI viết và dịch", ready,
    h("div", { class: "row wrap" }, h("button", { class: "btn primary cv-go", disabled: Boolean(running) || !ready, onclick: write }, written() ? "🔁 Viết lại" : s.language === "vi" ? "✍️ Viết kịch bản" : `✍️ Viết và dịch sang tiếng ${lang(s.language).name}`),
      h("span", { class: "hint" }, "Chưa vẽ hay dựng gì. Bạn xem và sửa ở bước 5 trước.")),
    progressBar("write"),
    outdated() && !running ? h("p", { class: "rv-flag" }, "Bạn đã đổi nội dung hoặc lựa chọn ở trên: kịch bản bên dưới là bản cũ, hãy viết lại.") : "");
}

function touch(line) { line.edited = true; saveSoon(); drawGate(); }

function lineRow(line, i) {
  const script = project.script;
  const people = script.characters.map((c) => [c.name, c.offscreen ? `${c.name} (ngoài hình)` : c.name]);
  const meaning = h("p", { class: "tn-back" }, line.back ? `Dịch ngược: ${line.back}` : "");
  const original = area(line.original, (v) => {
    line.original = v;
    if (script.translated) { line.stale = true; meaning.textContent = "Bản gốc vừa đổi: bấm “Dịch lại câu đã sửa” ở dưới."; } else line.spoken = v;
    touch(line);
  });
  const row = h("div", { class: "tn-line" },
    h("div", { class: "row between" },
      h("span", { class: "row" }, h("strong", {}, String(i + 1)), select(people, line.speaker, (v) => { line.speaker = v; line.offscreen = Boolean(script.characters.find((c) => c.name === v)?.offscreen); touch(line); })),
      h("button", { class: "btn", title: "Bỏ lời này", onclick: () => { if (script.lines.length > 1) { script.lines.splice(i, 1); saveSoon(); draw(); } } }, "🗑")),
    h("div", { class: script.translated ? "tn-pair" : "" }, script.translated ? labelled("Tiếng gốc", original) : original,
      script.translated ? labelled(lang(script.language).name, area(line.spoken, (v) => { line.spoken = v; line.back = ""; line.stale = false; meaning.textContent = "Bạn đã sửa tay câu này."; touch(line); })) : ""),
    script.translated ? meaning : "");
  return row;
}

function cardRow(card, i) {
  const items = card.items.map((x) => [x.label, x.value, x.text].filter(Boolean).join(" · ")).join("  |  ");
  return h("div", { class: "row between tn-card" }, h("span", {}, h("strong", {}, `${CARD_NAMES[card.kind] ?? card.kind}: ${card.title}`), h("br"), h("span", { class: "hint" }, `${items} · lời ${card.from_line}–${card.to_line}`)),
    h("button", { class: "btn", title: "Bỏ bảng này", onclick: () => { project.script.cards.splice(i, 1); saveSoon(); draw(); } }, "Bỏ"));
}

function drawGate() {
  if (!ui.gate) return;
  const waiting = stale();
  const ok = confirmed();
  ui.gate.replaceChildren(
    waiting ? h("button", { class: "btn", disabled: Boolean(running), onclick: () => launch("translate") }, `🔁 Dịch lại câu đã sửa (${waiting})`) : "",
    h("button", { class: ok ? "btn cv-go" : "btn primary cv-go", disabled: Boolean(running) || ok || waiting > 0 || outdated(), onclick: () => { project.confirmed = fingerprint(project.script); saveSoon(); draw(); document.getElementById("tn-6")?.scrollIntoView({ behavior: "smooth" }); } }, ok ? "✓ Đã xác nhận" : "✅ Tôi đã đọc, xác nhận kịch bản"),
    h("span", { class: "hint" }, ok ? "Sửa bất kỳ chữ nào thì phải xác nhận lại." : waiting ? "Dịch lại câu đã sửa rồi mới xác nhận được." : "Video chỉ được tạo sau khi bạn xác nhận."));
  for (const b of page?.querySelectorAll("[data-make]") ?? []) b.disabled = Boolean(running) || !ok;
}

function reviewStep() {
  if (!written()) return step(5, "Kiểm tra và xác nhận", false, h("p", { class: "hint" }, "Kịch bản sẽ hiện ở đây."));
  const script = project.script;
  ui.gate = h("div", { class: "row wrap tn-gate" });
  const found = script.source_language && script.source_language !== "vi" ? ` · nội dung gốc: ${lang(script.source_language).name}` : "";
  return step(5, "Kiểm tra và xác nhận", true,
    h("p", {}, h("strong", {}, script.title || "Chưa có tên"), script.title_translated && script.translated ? ` · ${script.title_translated}` : "", h("span", { class: "hint" }, ` · ${script.lines.length} lời · ${script.engine === "chatgpt" ? "ChatGPT viết" : "mô hình trên máy viết"}${found}`)),
    ...(script.notes ?? []).map((n) => h("p", { class: "rv-flag" }, n)),
    script.translated ? h("p", { class: "hint" }, "“Dịch ngược” là nghĩa tiếng Việt của đúng câu sẽ được đọc, để bạn kiểm được cả khi không biết thứ tiếng đó.") : "",
    h("div", { class: "tn-lines" }, ...script.lines.map(lineRow)),
    (script.cards ?? []).length ? h("details", { open: true }, h("summary", {}, `Bảng minh họa (${script.cards.length})`), ...script.cards.map(cardRow)) : "",
    progressBar("translate"), ui.gate);
}

function voiceRow(person) {
  const language = project.script.language || "vi";
  const list = options.voices[language] ?? [];
  const groups = list.map((v) => [v.id, `${v.name}${/^(Nữ|Nam)/.test(v.name) ? "" : v.gender === "female" ? " (nữ)" : " (nam)"}`]);
  const speed = h("input", { type: "range", min: "0.8", max: "1.25", step: "0.01", "aria-label": `Tốc độ của ${person.name}`, oninput: () => { person.voice.rate = Number(speed.value); saveSoon(); } });
  speed.value = person.voice.rate;
  return h("div", { class: "row wrap tn-voice" }, h("strong", {}, person.name), h("span", { class: "hint" }, person.role),
    labelled("Giọng", select(groups, person.voice.id, (v) => { person.voice.id = v; saveSoon(); })),
    labelled("Nói chậm – nhanh", speed),
    h("button", { class: "btn", title: `Nghe thử giọng của ${person.name}`, onclick: () => { ui.player.src = `/v1/toon/voices/${language}/${encodeURIComponent(person.voice.id)}/sample`; toast("Đang lấy câu đọc thử…"); ui.player.play().catch(() => toast("Chưa đọc thử được", "err")); } }, "▶ Nghe thử"));
}

function captionDemo() {
  const c = project.settings.captions;
  const word = lang(project.script.language || "vi").native;
  const lit = c.look === "outline" ? "" : "tn-lit";
  return h("div", { class: `tn-demo at-${c.place} size-${c.size} look-${c.look} font-${c.font}` }, h("div", {}, h("p", {}, h("span", { class: lit }, "Phụ đề "), h("span", { class: c.look === "pop" ? "tn-pop" : lit }, "mẫu "), word), project.settings.subtitles === "both" ? h("small", {}, "Dòng tiếng gốc ở dưới") : ""));
}

function lookStep() {
  if (!written()) return step(6, "Hình, giọng, phụ đề", false, h("p", { class: "hint" }, "Chọn sau khi có kịch bản."));
  const s = project.settings;
  const sounds = library.filter((m) => m.kind === "audio");
  const styles = options.styles.map((x) => h("button", { class: x.id === s.style ? "tn-style on" : "tn-style", "aria-pressed": String(x.id === s.style), onclick: () => setSetting("style", x.id) }, h("img", { src: `toon/${x.id}.jpg`, alt: "", loading: "lazy" }), h("span", {}, x.name)));
  const subs = project.script.translated ? SUBS : SUBS.filter(([v]) => v !== "both");
  return step(6, "Hình, giọng, phụ đề", true,
    h("h4", {}, "Phong cách"), h("div", { class: "tn-styles" }, ...styles),
    s.style === "anime3d" && !options.ready.cast3d ? h("p", { class: "rv-flag" }, "Chưa tải nhân vật 3D. Chạy: python -m providers.local_toon.cast3d") : "",
    h("h4", {}, "Giọng nói"), ...project.script.characters.filter((c) => project.script.lines.some((x) => x.speaker === c.name)).map(voiceRow), ui.player,
    h("h4", {}, "Phụ đề"),
    h("div", { class: "tn-subs" }, h("div", { class: "row wrap" },
      labelled("Hiện", select(subs, s.subtitles, (v) => setSetting("subtitles", v))),
      labelled("Kiểu", select(LOOKS, s.captions.look, (v) => setCaption("look", v))),
      labelled("Cỡ chữ", select(SIZES, s.captions.size, (v) => setCaption("size", v))),
      labelled("Vị trí", select(PLACES, s.captions.place, (v) => setCaption("place", v))),
      ["vi", "en"].includes(project.script.language) ? labelled("Font", select(FONTS, s.captions.font, (v) => setCaption("font", v))) : ""),
    s.subtitles === "none" ? "" : captionDemo()),
    h("h4", {}, "Khung hình và nhạc"),
    h("div", { class: "row wrap" },
      labelled("Khung hình", select(ASPECTS, s.aspect, (v) => setSetting("aspect", v))),
      labelled("Nhạc nền", select([["auto", "Nhạc nhẹ tự tạo"], ["none", "Không nhạc"], ...sounds.map((m) => [m.name, m.name.slice(-30)])], s.music, (v) => setSetting("music", v))),
      formOf().picture ? picker(s.picture ? "🖼 Đổi ảnh sản phẩm" : "🖼 Thêm ảnh sản phẩm", ".jpg,.jpeg,.png,.webp", (name) => setSetting("picture", name)) : "",
      formOf().picture && s.picture ? h("button", { class: "btn", onclick: () => setSetting("picture", "") }, `Bỏ ảnh ${s.picture.slice(-24)}`) : ""));
}

function makeStep() {
  const ok = confirmed();
  return step(7, "Tạo video", ok,
    h("div", { class: "row wrap" },
      h("button", { class: "btn primary cv-go", "data-make": "1", disabled: Boolean(running) || !ok, onclick: () => launch("make") }, "🎬 Tạo video"),
      h("button", { class: "btn", "data-make": "1", disabled: Boolean(running) || !ok, onclick: () => launch("draft") }, "Xem nháp trước"),
      h("span", { class: "hint" }, ok ? "Bản nháp nhỏ và ít khung hình hơn. Giọng, tranh đã làm được dùng lại cho bản chính." : "Xác nhận kịch bản ở bước 5 trước.")),
    progressBar("make", "draft"));
}

function resultStep() {
  const out = project.export;
  if (!out.video) return step(8, "Kết quả", false, h("p", { class: "hint" }, "Video sẽ hiện ở đây."));
  return step(8, "Kết quả", true,
    out.draft ? h("p", { class: "rv-flag" }, "Đây là bản nháp. Bấm Tạo video để có bản nét.") : "",
    h("video", { src: artifactUrl(out.video), controls: true, playsinline: true, preload: "metadata", class: "rd-result" }),
    h("div", { class: "row wrap" },
      h("a", { class: "btn primary", href: artifactUrl(out.video), download: `${project.id}.mp4` }, "⬇ Tải video"),
      out.subtitle ? h("a", { class: "btn", href: artifactUrl(out.subtitle), download: `${project.id}.srt` }, "⬇ Phụ đề") : "",
      h("button", { class: "btn", onclick: () => postJson("/v1/open-folder", { target: "artifacts", artifact_id: out.video }).catch((e) => toast(e.message, "err")) }, "📂 Mở thư mục")));
}

function rail() {
  const at = project.export.video ? 8 : confirmed() ? 7 : written() && !outdated() ? 5 : project.text.trim() ? 4 : 1;
  return h("ol", { class: "tn-rail" }, ...STEPS.map((name, i) => h("li", { class: i + 1 < at ? "done" : i + 1 === at ? "now" : "" }, h("a", { href: `#tn-${i + 1}`, onclick: (e) => { e.preventDefault(); document.getElementById(`tn-${i + 1}`)?.scrollIntoView({ behavior: "smooth" }); } }, h("b", {}, String(i + 1)), h("span", {}, name)))));
}

async function open(id) {
  running = null;
  ui.message = "";
  const base = fresh();
  const data = await api(`/v1/toons/${id}`);
  project = { ...base, ...data, settings: { ...base.settings, ...data.settings } };
  const [name, pid] = Object.entries(project.jobs)[0] ?? [];
  if (name) follow(name, pid, id); else draw();
}

async function drawList() {
  const found = await api("/v1/toons").catch(() => []);
  if (project) return;
  ui.body.replaceChildren(
    h("div", { class: "row" }, h("button", { class: "btn primary cv-go", onclick: () => { project = fresh(); ui.message = ""; draw(); } }, "➕ Video mới")),
    found.length ? h("div", { class: "panel" }, ...found.map((p) => h("div", { class: "row between tn-item" },
      h("span", {}, `${ICONS[p.form] ?? "🎬"} `, h("strong", {}, p.title), h("span", { class: "hint" }, p.done ? " · đã có video" : "")),
      h("span", {}, h("button", { class: "btn", onclick: () => open(p.id).catch((e) => toast(e.message, "err")) }, "Mở"), " ",
        h("button", { class: "btn", onclick: async () => { if (confirm(`Xóa dự án “${p.title}”? Video đã dựng vẫn còn trong thư mục kết quả.`)) { await api(`/v1/toons/${p.id}`, { method: "DELETE" }); drawList(); } } }, "Xóa"))))) : h("p", { class: "empty" }, "Chưa có video nào. Bấm “Video mới” để bắt đầu."));
}

let pending = null;
function drawSoon() { // đang gõ ở bước 1: chỉ cập nhật các bước sau, không đụng ô đang gõ
  clearTimeout(pending);
  pending = setTimeout(() => {
    if (!project) return;
    document.getElementById("tn-4")?.replaceWith(writeStep());
    drawGate();
  }, 400);
}

function draw() {
  if (!page) return;
  if (!project) { ui.status.textContent = ""; drawList(); return; }
  const scroll = window.scrollY;
  ui.body.replaceChildren(
    h("div", { class: "row" }, h("button", { class: "btn", onclick: async () => { await save(); project = null; running = null; draw(); } }, "← Danh sách video")),
    rail(), contentStep(), formStep(), languageStep(), writeStep(), reviewStep(), lookStep(), makeStep(), resultStep());
  ui.status.textContent = ui.message ?? "";
  drawGate();
  window.scrollTo(0, scroll);
}

function build() {
  ui.body = h("div", {});
  ui.status = h("span", { role: "status" });
  ui.player = h("audio", { controls: true, class: "rd-player" });
  return h("div", {}, ...intro("Hoạt hình kể chuyện", "Nhập tiếng Việt, chọn hình thức và ngôn ngữ, đọc lại kịch bản rồi tạo video có nhân vật diễn, giọng nói và phụ đề."),
    ui.body, h("div", { class: "rv-status" }, ui.status));
}

export async function render(root) {
  [options, library] = await Promise.all([api("/v1/toon/options"), api("/v1/media")]);
  page ??= build();
  root.replaceChildren(page);
  if (!running) draw();
}
