// Hoạt hình kể chuyện (ADR-0053): 8 bước từ chữ tiếng Việt tới video.
// Người dùng LUÔN phải xem kịch bản và bấm Xác nhận; máy chủ cũng từ chối dựng bản chưa xác nhận.
import { api, h, toast, intro, postJson } from "./lib.js";
import { NAMES, actsTab, castTab, labelled, listCast, lookEditor, modelPicker, newId, pairs, placesTab, portrait, saveCast, select } from "./toon-library.js";

const ICONS = { conversation: "💬", story: "📖", education: "🎓", concept: "💡", analysis: "🔍", comparison: "⚖️", debate: "🗣", documentary: "🎥", news: "📰", product: "🛍" };
const LENGTH_NAMES = { 30: "Khoảng 30 giây", 60: "Khoảng 1 phút", 120: "Khoảng 2 phút", 180: "Khoảng 3 phút" };
const ASPECTS = [["16:9", "Ngang 16:9 (YouTube)"], ["9:16", "Dọc 9:16 (TikTok, Reels)"], ["1:1", "Vuông 1:1"]];
const SUBS = [["yes", "Chỉ ngôn ngữ của video"], ["both", "Thêm dòng tiếng Việt"]];
const DISPLAY = [["over", "Phụ đề trên hình"], ["full", "Hiện tất cả nội dung"], ["none", "Không phụ đề"]];
const LOOKS = [["karaoke", "Chữ sáng theo tiếng"], ["pop", "Từ đang nói nảy lên"], ["box", "Có khung nền"], ["outline", "Chữ trắng viền đen"]];
const SIZES = [["small", "Nhỏ"], ["medium", "Vừa"], ["large", "Lớn"]];
const PLACES = [["bottom", "Dưới cùng"], ["lower", "Cao hơn một chút"], ["top", "Trên cùng"]];
const FONTS = [["BeVietnamPro", "Be Vietnam Pro"], ["Rounded", "Bahnschrift"], ["Serif", "Cambria (có chân)"]];
const CARD_NAMES = { points: "Ý chính", steps: "Các bước", bars: "Biểu đồ cột", number: "Con số", versus: "So sánh hai cột" };
const STEPS = ["Nội dung", "Hình thức", "Ngôn ngữ", "AI viết và dịch", "Kiểm tra, xác nhận", "Hình, giọng, phụ đề", "Tạo video", "Kết quả"];
const DONE = ["SUCCEEDED", "FAILED", "CANCELLED", "FAILED_FINAL"];
const STEP_NAMES = { write: "Đang viết và dịch kịch bản", translate: "Đang dịch lại câu đã sửa", make: "Đang tạo video", draft: "Đang tạo bản nháp", peek: "Đang dựng thử một lời" };
const SAMPLE = "Lan: Minh ơi, tớ đậu phỏng vấn rồi!\nMinh: Thật á? Cậu giỏi quá!\nLan: Nhưng mà... tớ phải chuyển vào Sài Gòn.\nMinh: Tớ sẽ nhớ cậu lắm.";
const artifactUrl = (id) => `/v1/artifacts/${id}/raw`;
const baseName = (path) => String(path).split(/[\\/]/).pop();

let page = null;
let project = null;
let options = null;
let library = [];
let savedCast = [];
let tab = "projects";
let running = null;
let saveTimer = null;
const ui = {};

const fresh = () => ({
  id: `tn-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`, title: "", text: "",
  settings: { form: options.defaults.form, language: "vi", length: 60, theme: "", style: options.defaults.style, aspect: "16:9", quality: "1080", sounds: true, engine: localStorage.getItem("paos-toon-engine") ?? "", subtitles: "yes", captions: { look: "karaoke", size: "medium", place: "bottom", font: "BeVietnamPro", reading: true }, music: "auto", picture: "" },
  script: {}, confirmed: {}, jobs: {}, export: {},
});

// Phải giống hệt `fingerprint` ở agents/dialogue/agent.py: đây là thứ người dùng đã đồng ý.
const fingerprint = (script) => ({ language: script.language || "vi", lines: (script.lines ?? []).map((x) => [x.speaker, x.original, x.spoken, x.act ? [x.act.character, x.act.action, x.act.target ?? "", x.act.prop ?? ""] : null]) });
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
async function startStep(step, only = 0) {
  const names = { write: "viết kịch bản", translate: "dịch lại", make: "tạo video", draft: "bản nháp", peek: `xem lời ${only}` };
  const sent = structuredClone(project);
  sent.settings.preview = step === "draft" || step === "peek";
  if (only) sent.settings.only = only;
  if (step === "write") sent.script = {};
  const job = await postJson("/v1/jobs", { intent: "toon.make", name: `${names[step]} · ${(project.script.title || project.text).slice(0, 40)}`, spec: { toon: { mode: ["draft", "peek"].includes(step) ? "make" : step, project: sent } } });
  project.jobs = { [step]: job.pid };
  if (step === "write") project.settings.pending = basis(); // chữ có thể đổi trong lúc máy viết
  await save();
  return follow(step, job.pid, project.id, only);
}

async function follow(step, pid, projectId, only = 0) {
  const run = { step, pid, only, started: Date.now(), percent: 0, shots: null };
  running = run;
  draw();
  let detail = null;
  for (;;) {
    await new Promise((r) => setTimeout(r, 1500));
    if (running !== run || project?.id !== projectId) return false;
    const p = await api(`/v1/processes/${pid}`).catch(() => null);
    if (!p) continue;
    run.percent = Math.round(p.progress ?? 0);
    if (run.percent >= 55 && p.process_id) run.shots = await api(`/v1/toon/progress/${p.process_id}`).catch(() => null);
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
  document.getElementById(ok && step === "write" ? "tn-5" : ok && !["translate", "peek"].includes(step) ? "tn-8" : "tn-none")?.scrollIntoView({ behavior: "smooth" });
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
    if (step === "write") {
      project.settings.basis = project.settings.pending;
      project.export = {};
      if (["ja", "zh", "ko"].includes(project.script.language) && project.script.translated && project.settings.subtitles === "yes") project.settings.subtitles = "both";
    }
    return;
  }
  const video = files.find((f) => f.mime === "video/mp4");
  const srt = files.find((f) => baseName(f.path).endsWith(".srt"));
  if (step === "peek") { ui.peek = video ? { n: running?.only, video: video.artifact_id } : null; return; }
  const images = files.filter((f) => baseName(f.path).startsWith("canh-")).map((f) => f.artifact_id);
  if (video) project.export = { images, video: video.artifact_id, subtitle: srt?.artifact_id ?? "", draft: step === "draft" };
}

const launch = (step, only = 0) => { ui.message = ""; startStep(step, only).catch((e) => { toast(e.message, "err"); running = null; draw(); }); };
async function cancel() {
  if (running) await postJson(`/v1/processes/${running.pid}/cancel`, {}).catch((e) => toast(e.message, "err"));
}
function write() {
  if (running) return;
  if (!project.text.trim()) { toast("Nhập nội dung ở bước 1 trước", "err"); return; }
  if (!project.settings.engine) { toast("Chọn ai viết và dịch ở bước 3 trước", "err"); return; }
  const edited = written() && project.script.lines.some((x) => x.edited);
  if (edited && !confirm("Viết lại sẽ thay kịch bản bạn đã sửa. Vẫn viết lại?")) return;
  launch("write");
}

// Máy chủ chỉ báo phần trăm; các mốc này là mốc agent báo (agents/dialogue/agent.py).
const PHASES = [[55, "diễn và dựng hình"], [32, "vẽ bối cảnh và thu giọng"], [0, "chuẩn bị"]];
function showProgress() {
  if (!running || !ui.fill) return;
  let text = ["make", "draft", "peek"].includes(running.step) ? PHASES.find(([at]) => running.percent >= at)[1] : "";
  let percent = running.percent;
  if (running.shots?.total) { // giai đoạn dựng: đếm từng cảnh quay thật
    const { done, total, seconds } = running.shots;
    percent = Math.round(55 + 45 * (done / total));
    text = `đã dựng ${done}/${total} cảnh quay${done && done < total ? `, còn khoảng ${Math.max(1, Math.round((seconds / done) * (total - done)))} giây` : ""}`;
  }
  ui.fill.style.width = `${percent}%`;
  ui.label.textContent = `${STEP_NAMES[running.step]}… ${percent}% · ${Math.round((Date.now() - running.started) / 1000)} giây${text ? ` · ${text}` : ""}`;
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
      labelled("Ai viết và dịch", select([...(s.engine ? [] : [["", "Bạn chọn…"]]), ["local", "AI trên máy (chữ không rời máy, không hết lượt)"], ["chatgpt", "ChatGPT miễn phí (có hạn mức)"]], s.engine, (v) => { localStorage.setItem("paos-toon-engine", v); setSetting("engine", v); })),
      s.engine === "local" && s.language !== "vi" ? labelled("Cách dịch", select([["fast", "Nhanh (khoảng 2 giây mỗi lời)"], ["careful", "Kỹ (khoảng 20 giây mỗi lời, đúng hơn)"]], s.care ?? "fast", (v) => setSetting("care", v))) : ""),
    s.engine === "chatgpt"
      ? (options.ready.chatgpt ? h("p", { class: "hint" }, "Nội dung ở bước 1 sẽ được gửi tới OpenAI qua tài khoản ChatGPT của bạn.") : h("p", { class: "rv-flag" }, "Chưa đăng nhập ChatGPT. ", h("a", { href: "#settings" }, "Mở Cài đặt để đăng nhập"), ", hoặc chọn mô hình trên máy."))
      : !s.engine ? h("p", { class: "rv-flag" }, "Chọn một trong hai. AI trên máy không gửi gì đi và không hết lượt nhưng chậm hơn; ChatGPT thì nội dung được gửi tới OpenAI và có hạn mức.")
      : s.language !== "vi" && !options.ready.translator ? h("p", { class: "rv-flag" }, "Chưa cài máy dịch nên bản dịch sẽ sai nhiều. Chạy: python -m providers.local_translate.install")
      : h("p", { class: "hint" }, "Lời thoại được dịch bằng Hy-MT3 ngay trên máy. Cách nhanh hợp để làm nháp; cách kỹ đúng hơn cho video thật. Câu nào máy không chắc sẽ có dấu ⚠ ở bước 5."));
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
      script.translated ? labelled(lang(script.language).name, area(line.spoken, (v) => { line.spoken = v; line.back = ""; line.check = []; line.seen = false; line.stale = false; meaning.textContent = "Bạn đã sửa tay câu này."; touch(line); })) : ""),
    script.translated ? meaning : "",
    ...(line.check ?? []).map((x) => h("p", { class: "rv-flag" }, `⚠ ${x}`)),
    script.translated ? h("div", { class: "row wrap" },
      (line.check ?? []).length ? h("button", { class: line.seen ? "btn on" : "btn", "aria-pressed": String(Boolean(line.seen)), onclick: () => { line.seen = !line.seen; saveSoon(); draw(); } }, line.seen ? "✓ Bạn đã xem câu này" : "Tôi đã xem, câu này đúng") : "",
      h("button", { class: "btn", disabled: Boolean(running), title: "Dùng mô hình dịch lớn cho riêng câu này (khoảng 20 giây); bản cũ vẫn được giữ", onclick: () => { line.retry = (line.retry ?? 0) + 1; line.stale = true; line.seen = false; saveSoon(); launch("translate"); } }, "🔍 Dịch kỹ câu này")) : "",
    actingRow(line, i));
  return row;
}

// Storyboard của một lời: làm gì, với ai, cầm gì, nét mặt, cử chỉ, góc máy.
function actingRow(line, i) {
  const lib = options.library;
  const people = project.script.characters.filter((c) => !c.offscreen).map((c) => [c.name, c.name]);
  const act = line.act;
  const now = lib.acts.find((a) => a.id === act?.action);
  const flat = project.settings.style !== "anime3d";
  const change = () => { line.edited = true; saveSoon(); draw(); };
  const setAct = (id) => {
    if (!id) { line.act = null; change(); return; }
    const next = lib.acts.find((a) => a.id === id);
    const who = act?.character ?? (people.find(([n]) => n === line.speaker) ?? people[0])?.[0] ?? "";
    line.act = { character: who, action: id, target: next.target ? (people.find(([n]) => n !== who)?.[0] ?? "") : "", prop: next.prop ? (act?.prop || "gift") : "", duration: 0 };
    change();
  };
  const said = [now ? `${act.character} ${now.name.toLowerCase().replace(/ (chỗ ai|cho ai)$/, (x) => x.replace("ai", ""))}${act.target ? ` ${act.target}` : ""}`.replace(/\s+/g, " ") : "", NAMES.emotion[line.emotion], line.camera ? NAMES.camera[line.camera] : ""].filter(Boolean).join(" · ");
  const alone = people.length < 2;
  const box = h("details", { class: "tn-acting", open: ui.openActs.has(line), ontoggle: () => { if (box.open) ui.openActs.add(line); else ui.openActs.delete(line); } }, h("summary", {}, `🎬 Diễn xuất: ${said}`),
    h("div", { class: "row wrap" },
      people.length ? labelled("Hành động", select([["", "Không có"], ...lib.acts.filter((a) => (!alone || !a.target) && (!flat || a.flat)).map((a) => [a.id, a.name])], act?.action ?? "", setAct)) : "",
      act ? labelled("Ai làm", select(people, act.character, (v) => { act.character = v; if (act.target === v) act.target = people.find(([n]) => n !== v)?.[0] ?? ""; change(); })) : "",
      now?.target ? labelled("Với ai", select(people.filter(([n]) => n !== act.character), act.target, (v) => { act.target = v; change(); })) : "",
      now?.prop ? labelled("Đồ vật", select(lib.props.map((p) => [p.id, p.name]), act.prop, (v) => { act.prop = v; change(); })) : "",
      labelled("Cảm xúc", select(pairs(lib.emotions, NAMES.emotion), line.emotion, (v) => { line.emotion = v; change(); })),
      labelled("Cử chỉ khi nói", select(pairs(lib.gestures, NAMES.gesture), line.action, (v) => { line.action = v; change(); })),
      labelled("Góc máy", select([["", "Tự chọn"], ...pairs(lib.cameras, NAMES.camera)], line.camera ?? "", (v) => { line.camera = v; change(); }))),
    h("div", { class: "row wrap" },
      h("button", { class: "btn", "data-make": "1", onclick: () => launch("peek", i + 1) }, "▶ Xem thử lời này"),
      (line.history ?? []).length ? h("button", { class: "btn", onclick: () => { const old = line.history.pop(); line.history.unshift(line.spoken); line.spoken = old; line.back = ""; line.check = []; change(); } }, `↩ Bản dịch trước (${line.history.length})`) : ""),
    running?.step === "peek" && running.only === i + 1 ? progressBar("peek") : "",
    ui.peek?.n === i + 1 ? h("video", { src: artifactUrl(ui.peek.video), controls: true, autoplay: true, playsinline: true, class: "tn-peek" }) : "");
  return box;
}

function placeRow(place) {
  const mine = library.filter((m) => m.kind === "photo" && m.name.startsWith("canh-"));
  const look = area(place.scene_en, (v) => { place.scene_en = v; saveSoon(); }, 2);
  return h("div", { class: "tn-card" }, h("div", { class: "row wrap" },
    h("strong", {}, `Từ lời ${place.from_line}: ${place.name || "bối cảnh"}`),
    labelled("Hình nền", select([["", "Máy vẽ theo mô tả"], ...mine.map((m) => [m.name, m.name.replace(/^canh-/, "").replace(/\.\w+$/, "").slice(0, 32)])], place.picture ?? "", (v) => { place.picture = v; saveSoon(); draw(); }))),
    place.picture ? h("img", { class: "tn-place", src: `/v1/media/${encodeURIComponent(place.picture)}/raw`, alt: "" }) : labelled("Mô tả cho máy vẽ (tiếng Anh)", look));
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
  const doubtful = project.script.lines.filter((x) => (x.check ?? []).length && !x.seen).length;
  ui.gate.replaceChildren(
    waiting ? h("button", { class: "btn", disabled: Boolean(running), onclick: () => launch("translate") }, `🔁 Dịch lại câu đã sửa (${waiting})`) : "",
    h("button", { class: ok ? "btn cv-go" : "btn primary cv-go", disabled: Boolean(running) || ok || waiting > 0 || doubtful > 0 || outdated(), onclick: () => { project.confirmed = fingerprint(project.script); saveSoon(); draw(); document.getElementById("tn-6")?.scrollIntoView({ behavior: "smooth" }); } }, ok ? "✓ Đã xác nhận" : "✅ Tôi đã đọc, xác nhận kịch bản"),
    h("span", { class: "hint" }, ok ? "Sửa chữ hay hành động nào thì phải xác nhận lại." : waiting ? "Dịch lại câu đã sửa rồi mới xác nhận được." : doubtful ? `Còn ${doubtful} lời máy không chắc (dấu ⚠): xem từng lời, bấm “Tôi đã xem” hoặc sửa lại.` : "Video chỉ được tạo sau khi bạn xác nhận."));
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
    h("details", {}, h("summary", {}, `Bối cảnh (${(script.places ?? []).length})`), ...(script.places ?? []).map(placeRow)),
    progressBar("translate"), ui.gate);
}

const drawnStyle = () => project.settings.style === "drawn";
// Phong cách nhân vật vẽ sẵn: máy chọn trước người giống hồ sơ nhất, bạn đổi được.
async function fillModels() {
  const people = (project.script.characters ?? []).filter((c) => !c.offscreen);
  if (!drawnStyle() || !people.length || people.every((c) => c.look.model)) return;
  const mine = project;
  try {
    const parts = await api("/v1/toon/models/cast", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(people) });
    for (const c of people) c.look.model ||= parts[c.name];
    if (mine === project) { saveSoon(); draw(); }
  } catch (e) { toast(e.message, "err"); }
}

function voiceRow(person) {
  const language = project.script.language || "vi";
  const list = options.voices[language] ?? [];
  const groups = list.map((v) => [v.id, `${v.name}${/^(Nữ|Nam)/.test(v.name) ? "" : v.gender === "female" ? " (nữ)" : " (nam)"}`]);
  const speed = h("input", { type: "range", min: "0.8", max: "1.25", step: "0.01", "aria-label": `Tốc độ của ${person.name}`, oninput: () => { person.voice.rate = Number(speed.value); saveSoon(); } });
  speed.value = person.voice.rate;
  const apply = (id) => { // lấy ngoại hình, tính cách và giọng từ thư viện, giữ tên trong truyện
    const from = savedCast.find((x) => x.id === id);
    if (!from) return;
    Object.assign(person, { gender: from.gender, age: from.age, manner: from.manner, look: { ...from.look } });
    if (from.voices[language]) person.voice.id = from.voices[language];
    saveSoon(); draw();
  };
  const keep = async () => {
    try { await saveCast({ ...person, id: newId(), role: (person.role ?? "").slice(0, 80), voices: { [language]: person.voice.id } }); savedCast = await listCast(); toast(`Đã lưu ${person.name} vào thư viện`); draw(); } catch (e) { toast(e.message, "err"); }
  };
  const looks = person.offscreen ? "" : h("details", { open: ui.openLooks.has(person.name), ontoggle: (e) => { if (e.target.open) ui.openLooks.add(person.name); else ui.openLooks.delete(person.name); } }, h("summary", {}, "Đổi ngoại hình"), drawnStyle() ? modelPicker(person, options.library, () => { saveSoon(); draw(); }) : lookEditor(person, options.library, () => { saveSoon(); draw(); }),
    h("div", { class: "row wrap" }, savedCast.length ? labelled("Lấy từ thư viện", select([["", "Chọn nhân vật…"], ...savedCast.map((x) => [x.id, x.name])], "", apply)) : "", h("button", { class: "btn", onclick: keep }, "Lưu vào thư viện")));
  const speaks = project.script.lines.some((x) => x.speaker === person.name);
  return h("div", { class: "tn-castrow" }, person.offscreen || !(project.settings.style === "anime3d" || (drawnStyle() && person.look.model)) ? "" : portrait(drawnStyle() ? person : { ...person, look: { ...person.look, model: "" } }), h("div", {}, h("div", { class: "row wrap tn-voice" }, h("strong", {}, person.name), h("span", { class: "hint" }, person.role),
    !speaks ? "" : labelled("Giọng", select(groups, person.voice.id, (v) => { person.voice.id = v; saveSoon(); })),
    labelled("Nói chậm – nhanh", speed),
    h("button", { class: "btn", title: `Nghe thử giọng của ${person.name}`, onclick: () => { ui.player.src = `/v1/toon/voices/${language}/${encodeURIComponent(person.voice.id)}/sample`; toast("Đang lấy câu đọc thử…"); ui.player.play().catch(() => toast("Chưa đọc thử được", "err")); } }, "▶ Nghe thử")), looks));
}

// Câu mẫu đúng bố cục thật: cách đọc ở trên (tiếng Nhật), ở dưới (Nhật, Trung, Hàn), rồi tiếng Việt.
const DEMO = {
  ja: [["遅刻", "ちこく", "chikoku"], ["です", "", "desu"], ["よ。", "", "yo"]],
  zh: [["你", "", "nǐ"], ["迟到", "", "chídào"], ["了。", "", "le"]],
  ko: [["지각", "", "jigak"], ["이에요.", "", "ieyo"]],
  en: [["You're", "", ""], ["late!", "", ""]],
  vi: [["Bạn", "", ""], ["đến", "", ""], ["muộn!", "", ""]],
};
function captionDemo() {
  const c = project.settings.captions;
  const code = project.script.language || "vi";
  const reading = c.reading !== false;
  const words = DEMO[code].map(([w, top, low], i) => h("span", { class: `tn-word ${i === 0 && c.look !== "outline" ? "on" : ""}` },
    reading && code === "ja" ? h("i", {}, top || "\u00a0") : "", h("b", {}, w), reading && low ? h("small", {}, low) : ""));
  const vietnamese = code !== "vi" && (c.look === "full" || project.settings.subtitles === "both") ? h("div", { class: "tn-vi" }, "Bạn đến muộn đó.") : "";
  if (c.look === "full") {
    const wide = project.settings.aspect === "16:9";
    const block = (dim) => h("div", { class: dim ? "tn-block dim" : "tn-block" }, h("div", { class: "tn-words" }, ...words.map((w) => w.cloneNode(true))), vietnamese ? vietnamese.cloneNode(true) : "");
    return h("div", { class: wide ? "tn-full wide" : "tn-full" }, h("img", { src: options.styles.find((x) => x.id === project.settings.style)?.image ?? "toon/anime3d.jpg", alt: "" }), h("div", {}, block(false), block(true)));
  }
  return h("div", { class: `tn-demo at-${c.place} size-${c.size} look-${c.look} font-${c.font}` }, h("div", {}, h("div", { class: "tn-words" }, ...words), vietnamese));
}

function lookStep() {
  if (!written()) return step(6, "Hình, giọng, phụ đề", false, h("p", { class: "hint" }, "Chọn sau khi có kịch bản."));
  const s = project.settings;
  const sounds = library.filter((m) => m.kind === "audio");
  const styles = options.styles.map((x) => h("button", { class: x.id === s.style ? "tn-style on" : "tn-style", "aria-pressed": String(x.id === s.style), onclick: () => setSetting("style", x.id) }, h("img", { src: x.image, alt: "", loading: "lazy" }), h("span", {}, x.name)));
  const subs = project.script.translated ? SUBS : SUBS.slice(0, 1);
  return step(6, "Hình, giọng, phụ đề", true,
    h("h4", {}, "Phong cách"), h("div", { class: "tn-styles" }, ...styles),
    s.style === "anime3d" && !options.ready.cast3d ? h("p", { class: "rv-flag" }, "Chưa tải nhân vật 3D. Chạy: python -m providers.local_toon.cast3d") : "",
    h("h4", {}, "Nhân vật và giọng nói"), ...project.script.characters.map(voiceRow), ui.player,
    h("h4", {}, "Phụ đề"),
    chips(DISPLAY, s.subtitles === "none" ? "none" : s.captions.look === "full" ? "full" : "over", (v) => {
      if (v === "none") s.subtitles = "none";
      else {
        if (s.subtitles === "none") s.subtitles = project.script.translated ? "both" : "yes";
        s.captions = { ...s.captions, look: v === "full" ? "full" : s.captions.look === "full" ? "karaoke" : s.captions.look };
      }
      saveSoon(); draw();
    }),
    s.captions.look === "full" && s.subtitles !== "none" ? h("p", { class: "hint" }, `Hình ở ${s.aspect === "16:9" ? "bên trái" : "phía trên"}, toàn bộ lời thoại ở ${s.aspect === "16:9" ? "bên phải" : "phía dưới"}: ${project.script.translated ? `tiếng ${lang(project.script.language).name} kèm cách đọc và dòng tiếng Việt` : "tiếng Việt"}. Từ đang nói được tô sáng, bảng tự cuộn theo tiếng.`) : "",
    s.subtitles === "none" ? "" : h("div", { class: "row wrap" },
      s.captions.look === "full" ? "" : labelled("Nội dung", select(subs, s.subtitles, (v) => setSetting("subtitles", v))),
      s.captions.look === "full" ? "" : labelled("Kiểu", select(LOOKS, s.captions.look, (v) => setCaption("look", v))),
      labelled("Cỡ chữ", select(SIZES, s.captions.size, (v) => setCaption("size", v))),
      s.captions.look === "full" ? "" : labelled("Vị trí", select(PLACES, s.captions.place, (v) => setCaption("place", v))),
      ["ja", "zh", "ko"].includes(project.script.language) ? labelled(project.script.language === "ja" ? "Furigana và romaji" : "Cách đọc bên dưới", select([["yes", "Hiện"], ["no", "Ẩn"]], s.captions.reading === false ? "no" : "yes", (v) => setCaption("reading", v === "yes"))) : "",
      ["vi", "en"].includes(project.script.language) ? labelled("Font", select(FONTS, s.captions.font, (v) => setCaption("font", v))) : ""),
    s.subtitles === "none" ? "" : captionDemo(),
    h("h4", {}, "Khung hình và nhạc"),
    h("div", { class: "row wrap" },
      labelled("Khung hình", select(ASPECTS, s.aspect, (v) => setSetting("aspect", v))),
      labelled("Độ nét", select([["1080", "1080p"], ["720", "720p (dựng nhanh hơn)"]], s.quality ?? "1080", (v) => setSetting("quality", v))),
      labelled("Tiếng động", select([["yes", "Có (bước chân, cửa…)"], ["no", "Không"]], s.sounds === false ? "no" : "yes", (v) => setSetting("sounds", v === "yes"))),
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
      h("button", { class: "btn", onclick: () => postJson("/v1/open-folder", { target: "artifacts", artifact_id: out.video }).catch((e) => toast(e.message, "err")) }, "📂 Mở thư mục")),
    (out.images ?? []).length ? h("details", {}, h("summary", {}, "Giữ lại bối cảnh cho video sau"), h("div", { class: "tn-grid" }, ...out.images.map((id, i) => h("figure", { class: "tn-act" }, h("img", { src: artifactUrl(id), alt: "", loading: "lazy" }), h("figcaption", {}, h("button", { class: "btn", onclick: async () => {
      try { const blob = await (await fetch(artifactUrl(id))).blob(); const label = (project.script.places?.[i]?.name || project.title).replace(/[^\p{L}\p{N}]+/gu, "-").slice(0, 40); await api(`/v1/media/${encodeURIComponent(`canh-${label}.png`)}`, { method: "PUT", body: blob }); library = await api("/v1/media"); toast("Đã lưu vào thư viện bối cảnh"); } catch (e) { toast(e.message, "err"); }
    } }, "Lưu vào thư viện")))))) : "");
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

const TABS = [["projects", "Video của tôi"], ["cast", "Nhân vật"], ["acts", "Hành động"], ["places", "Bối cảnh"]];
async function openTab(id) {
  tab = id;
  if (id === "projects") [savedCast, library] = await Promise.all([listCast(), api("/v1/media").catch(() => library)]); // vừa thêm ở thư viện thì dùng được ngay
  if (tab === id) draw();
}
function drawTabs() {
  ui.tabs.replaceChildren(...TABS.map(([id, name]) => h("button", { class: id === tab ? "cv-chip on" : "cv-chip", "aria-pressed": String(id === tab), onclick: () => openTab(id) }, name)));
}

function draw() {
  if (!page) return;
  drawTabs();
  if (project && tab === "projects") fillModels();
  ui.tabs.hidden = Boolean(project) && tab === "projects";
  if (tab !== "projects") {
    ui.status.textContent = "";
    ({ cast: () => castTab(ui.body, options), acts: () => actsTab(ui.body, options), places: () => placesTab(ui.body) })[tab]();
    return;
  }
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
  ui.tabs = h("div", { class: "row wrap tn-tabs" });
  ui.openActs = new Set();
  ui.openLooks = new Set();
  ui.status = h("span", { role: "status" });
  ui.player = h("audio", { controls: true, class: "rd-player" });
  return h("div", {}, ...intro("Hoạt hình kể chuyện", "Nhập tiếng Việt, chọn hình thức và ngôn ngữ, đọc lại kịch bản rồi tạo video có nhân vật diễn, giọng nói và phụ đề."),
    ui.tabs, ui.body, h("div", { class: "rv-status" }, ui.status));
}

export async function render(root) {
  [options, library, savedCast] = await Promise.all([api("/v1/toon/options"), api("/v1/media"), listCast()]);
  page ??= build();
  root.replaceChildren(page);
  if (!running) draw();
}
