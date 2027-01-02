// Hoạt hình kể chuyện (ADR-0053): 8 bước từ chữ tiếng Việt tới video.
// Người dùng LUÔN phải xem kịch bản và bấm Xác nhận; máy chủ cũng từ chối dựng bản chưa xác nhận.
import { erase, api, h, toast, intro, postJson } from "./lib.js";
import { NAMES, actsTab, castTab, labelled, listCast, lookEditor, modelPicker, newId, pairs, placesTab, portrait, saveCast, select } from "./toon-library.js";

const ICONS = { conversation: "💬", story: "📖", education: "🎓", concept: "💡", analysis: "🔍", comparison: "⚖️", debate: "🗣", documentary: "🎥", news: "📰", product: "🛍" };
const LENGTH_NAMES = { 30: "Khoảng 30 giây", 60: "Khoảng 1 phút", 120: "Khoảng 2 phút", 180: "Khoảng 3 phút" };
const SUBS = [["yes", "Chỉ ngôn ngữ của video"], ["both", "Thêm dòng tiếng Việt"]];
const DISPLAY = [["over", "Phụ đề trên hình"], ["full", "Hiện tất cả nội dung"], ["none", "Không phụ đề"]];
const LOOKS = [["karaoke", "Chữ sáng theo tiếng"], ["pop", "Từ đang nói nảy lên"], ["box", "Có khung nền"], ["outline", "Chữ trắng viền đen"]];
const SIZES = [["small", "Nhỏ"], ["medium", "Vừa"], ["large", "Lớn"]];
const PLACES = [["bottom", "Dưới cùng"], ["lower", "Cao hơn một chút"], ["top", "Trên cùng"]];
const FONTS = [["BeVietnamPro", "Be Vietnam Pro"], ["Rounded", "Bahnschrift"], ["Serif", "Cambria (có chân)"]];
const CARD_NAMES = { points: "Ý chính", steps: "Các bước", bars: "Biểu đồ cột", number: "Con số", versus: "So sánh hai cột" };
const STEPS = ["Nội dung", "Hình thức", "Ngôn ngữ", "AI viết và dịch", "Kiểm tra, xác nhận", "Hình và giọng", "Khung hình, tạo video", "Kết quả"];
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
let running = null; // việc đang chạy của dự án đang mở
const runs = new Map(); // mọi việc đang theo dõi, theo mã dự án: rời dự án thì vẫn theo dõi và lưu đúng chỗ
let saveTimer = null;
const ui = {};

const fresh = () => ({
  id: `tn-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`, title: "", text: "",
  settings: { form: options.defaults.form, language: "vi", length: 60, theme: "", style: options.defaults.style, aspect: "16:9", quality: "1080", sounds: true, engine: localStorage.getItem("paos-toon-engine") ?? "", subtitles: "yes", captions: { look: "karaoke", size: "medium", place: "bottom", font: "BeVietnamPro", reading: true }, music: "auto", picture: "" },
  script: {}, confirmed: {}, jobs: {}, export: {},
});

// Phải giống hệt `fingerprint` ở agents/dialogue/agent.py: đây là thứ người dùng đã đồng ý.
const fingerprint = (script) => ({ language: script.language || "vi", lines: (script.lines ?? []).map((x) => [x.speaker, x.original, x.spoken, x.act ? [x.act.character, x.act.action, x.act.target ?? "", x.act.prop ?? ""] : null, ...(x.thing ? [[x.thing.key ?? "", x.thing.picture ?? "", x.thing.place ?? ""]] : [])]) });
const own = (s = project.settings) => Boolean(s.given) && s.form === "conversation" && s.language !== "vi"; // dùng bản dịch của người dùng
const basis = () => { const s = project.settings; return JSON.stringify([project.text.trim(), s.form, s.language, s.form === "conversation" ? 0 : s.length, s.theme, ...(own() ? [s.translation ?? ""] : [])]); };
const written = () => (project.script.lines ?? []).length > 0;
const outdated = () => written() && project.settings.basis !== basis();
const confirmed = () => written() && !outdated() && JSON.stringify(project.confirmed) === JSON.stringify(fingerprint(project.script));
// Mỗi khung hình một kiểu phụ đề riêng; dự án cũ chỉ có một khung thì lấy lựa chọn cũ làm khung đó.
const FRAMES = ["9:16", "16:9", "1:1"];
const FRAME_NAMES = { "9:16": "Dọc 9:16 · TikTok, Reels, Shorts", "16:9": "Ngang 16:9 · YouTube", "1:1": "Vuông 1:1 · Facebook, Instagram" };
function frames(mine = project) {
  const s = mine.settings;
  s.frames ??= Object.fromEntries(FRAMES.map((a) => [a, a === s.aspect
    ? { on: true, subtitles: s.subtitles, captions: { ...s.captions } }
    : { on: false, subtitles: s.subtitles === "none" ? "yes" : s.subtitles, captions: { ...s.captions, look: a === "9:16" ? "full" : "karaoke" } }]));
  return s.frames;
}
const chosen = () => FRAMES.filter((a) => frames()[a].on);
const outputs = () => chosen().map((a) => ({ aspect: a, subtitles: frames()[a].subtitles, captions: frames()[a].captions }));
const stale = () => (project.script.lines ?? []).filter((x) => x.stale).length;
const lang = (id) => options.languages.find((x) => x.id === id) ?? { name: id, native: id };
const formOf = () => options.forms.find((x) => x.id === project.settings.form) ?? options.forms[0];

async function save(mine = project) {
  if (mine === project) clearTimeout(saveTimer);
  const has = (mine?.script.lines ?? []).length > 0;
  if (!mine || (!mine.text.trim() && !has)) return;
  mine.title = mine.script.title || mine.settings.brief?.title || mine.text.trim().split("\n")[0].slice(0, 60);
  await api(`/v1/toons/${mine.id}`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(mine) })
    .catch((e) => toast(`Chưa lưu được: ${e.message}`, "err"));
}
const saveSoon = () => { clearTimeout(saveTimer); const mine = project; saveTimer = setTimeout(() => save(mine), 700); };

const chips = (list, value, onpick) => h("div", { class: "row wrap" }, ...list.map(([v, label]) => h("button", { class: v === value ? "cv-chip on" : "cv-chip", "aria-pressed": String(v === value), onclick: () => onpick(v) }, label)));
const setSetting = (key, value) => { project.settings[key] = value; saveSoon(); draw(); };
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
  sent.settings.outputs = only ? outputs().slice(0, 1) : outputs();
  if (only) sent.settings.only = only;
  if (step === "write") sent.script = {};
  const job = await postJson("/v1/jobs", { intent: "toon.make", name: `${names[step]} · ${(project.script.title || project.settings.brief?.title || project.text).slice(0, 40)}`, spec: { toon: { mode: ["draft", "peek"].includes(step) ? "make" : step, project: sent } } });
  project.jobs = { [step]: job.pid };
  if (step === "write") project.settings.pending = basis(); // chữ có thể đổi trong lúc máy viết
  if (["make", "draft"].includes(step)) project.export = { ...project.export, wanted: chosen() }; // video cũ còn đó tới khi có bản mới
  await save();
  return follow(step, job.pid, project, only);
}

// Theo dõi một việc tới khi xong rồi cất kết quả vào ĐÚNG dự án của nó (`mine`), dù bạn đang mở dự án khác.
async function follow(step, pid, mine, only = 0) {
  if (runs.has(mine.id)) return false;
  const run = { step, pid, only, mine, started: Date.now(), percent: 0, shots: null };
  runs.set(mine.id, run);
  const here = () => project === mine;
  if (here()) draw();
  let detail = null;
  let lost = 0;
  while (!detail) {
    await new Promise((r) => setTimeout(r, 1500));
    let p = null;
    try { p = await api(`/v1/processes/${pid}`); lost = 0; } catch (e) {
      if (String(e.message).startsWith("404") && ++lost >= 3) { detail = { state: "GONE", files: [] }; } // việc đã bị xóa ở màn Công việc
      continue;
    }
    run.percent = Math.round(p.progress ?? 0);
    if (run.percent >= 55 && p.process_id) run.shots = await api(`/v1/toon/progress/${p.process_id}`).catch(() => null);
    if (["make", "draft"].includes(step) && run.percent >= 55) await showFinished(run);
    if (here()) showProgress();
    if (DONE.includes(p.state)) detail = { ...(await api(`/v1/processes/${pid}/detail`).catch(() => ({ files: [] }))), state: p.state };
  }
  try { await harvest(run, detail); } catch (e) { toast(e.message, "err"); }
  delete mine.jobs[step];
  runs.delete(mine.id);
  await save(mine);
  const seconds = Math.round((Date.now() - run.started) / 1000);
  const ok = detail.state === "SUCCEEDED";
  const told = ok ? `Xong sau ${seconds} giây.` : detail.state === "CANCELLED" ? "Đã hủy. Phần làm xong vẫn được giữ."
    : detail.state === "GONE" ? "Việc này đã bị xóa nên không lấy được kết quả. Hãy bấm làm lại."
    : `Không làm được: ${[detail.error?.message ?? detail.state, detail.error?.hint].filter(Boolean).join(". ")}`;
  if (!here()) { if (step !== "peek") toast(`${mine.title}: ${told}`, ok ? undefined : "err"); if (!project) draw(); return ok; }
  ui.message = told;
  draw();
  const goal = ok && step === "write" ? "tn-5" : ok && !["translate", "peek"].includes(step) ? "tn-8" : "";
  if (goal) document.getElementById(goal)?.scrollIntoView({ behavior: "smooth" });
  return ok;
}

// Video của từng khung hình trong các tệp một lần tạo đã lưu.
function finished(run, files) {
  const found = {};
  for (const f of files) {
    const [, size, kind] = baseName(f.path).match(/^hoat-hinh-(\d+x\d+)\.(mp4|srt)$/) ?? [];
    if (size) (found[size.replace("x", ":")] ??= { draft: run.step === "draft", pid: run.pid })[kind === "mp4" ? "video" : "subtitle"] = f.artifact_id;
  }
  return Object.fromEntries(Object.entries(found).filter(([, x]) => x.video));
}
// Khung nào xong thì hiện ngay khung đó, không đợi các khung còn lại.
async function showFinished(run) {
  const detail = await api(`/v1/processes/${run.pid}/detail`).catch(() => null);
  const have = results(run.mine);
  const fresh = Object.entries(finished(run, detail?.files ?? [])).filter(([a, x]) => have[a]?.video !== x.video);
  if (!fresh.length) return;
  run.mine.export.outputs = { ...have, ...Object.fromEntries(fresh) };
  run.mine.export.video = fresh[0][1].video;
  await save(run.mine);
  for (const [a] of fresh) {
    if (project === run.mine) ui.results?.[a]?.replaceWith(resultCard(a));
    toast(`${run.mine.title}: xong khung ${FRAME_NAMES[a]}`);
  }
}

async function harvest(run, detail) {
  const { step, mine } = run;
  const files = detail.files ?? [];
  if (["make", "draft"].includes(step)) { // hủy hay lỗi giữa chừng thì những khung đã xong vẫn được giữ
    const made = finished(run, files);
    if (!Object.keys(made).length) return;
    const images = files.filter((f) => baseName(f.path).startsWith("canh-")).map((f) => f.artifact_id);
    mine.export = { ...mine.export, images, video: Object.values(made)[0].video, outputs: { ...results(mine), ...made } };
    return;
  }
  if (detail.state !== "SUCCEEDED") return;
  if (step === "peek") {
    const video = files.find((f) => f.mime === "video/mp4");
    if (project === mine) ui.peek = video ? { n: run.only, video: video.artifact_id } : null;
    return;
  }
  const plan = files.find((f) => baseName(f.path).startsWith("kich-ban"));
  if (!plan) throw new Error("Không thấy kịch bản vừa viết");
  mine.script = await (await fetch(artifactUrl(plan.artifact_id))).json();
  mine.confirmed = {};
  if (step !== "write") return;
  mine.settings.basis = mine.settings.pending;
  mine.export = {};
  if (["ja", "zh", "ko"].includes(mine.script.language) && mine.script.translated) for (const f of Object.values(frames(mine))) if (f.subtitles === "yes") f.subtitles = "both";
}
// Video đã có của từng khung; dự án làm từ bản cũ chỉ lưu một video.
function results(mine = project) {
  const out = mine.export;
  if (out.video && !out.outputs) out.outputs = { [mine.settings.aspect]: { video: out.video, subtitle: out.subtitle, draft: out.draft } };
  return out.outputs ?? {};
}

const launch = (step, only = 0) => { ui.message = ""; startStep(step, only).catch((e) => { toast(e.message, "err"); draw(); }); };
async function cancel() {
  if (running) await postJson(`/v1/processes/${running.pid}/cancel`, {}).catch((e) => toast(e.message, "err"));
}
function write() {
  if (running) return;
  if (!project.text.trim()) { toast("Nhập nội dung ở bước 1 trước", "err"); return; }
  if (!own() && !project.settings.engine) { toast("Chọn ai viết và dịch ở bước 3 trước", "err"); return; }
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
  const all = project.export.wanted?.length ?? 1;
  const made = Object.values(results()).filter((x) => x.pid === running.pid).length;
  if (running.shots?.total) { // giai đoạn dựng: đếm từng cảnh quay thật
    const { done, total, seconds } = running.shots;
    percent = Math.round(55 + 45 * ((Math.min(made, all - 1) + done / total) / all));
    text = `${running.step !== "peek" && all > 1 ? `khung ${Math.min(made + 1, all)}/${all} (${project.export.wanted[Math.min(made, all - 1)]}): ` : ""}đã dựng ${done}/${total} cảnh quay${done && done < total ? `, còn khoảng ${Math.max(1, Math.round((seconds / done) * (total - done)))} giây` : ""}`;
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

/** Đọc đề bài, tự chọn hình thức, ngôn ngữ, khung hình, nhân vật, rồi viết kịch bản luôn. */
async function understand() {
  if (running || !project.text.trim()) { if (!running) toast("Dán đề bài vào ô trước", "err"); return; }
  const mine = project;
  const r = await postJson("/v1/toon/understand", { text: mine.settings.raw && mine.text === mine.settings.cleaned ? mine.settings.raw : mine.text }).catch((e) => { toast(e.message, "err"); return null; });
  if (!r || project !== mine) return;
  const s = mine.settings, raw = mine.text === s.cleaned ? s.raw : mine.text, { frames: wanted, english, ...rest } = r.settings;
  Object.assign(s, { given: false, translation: "" }, rest, { raw, cleaned: r.text, translation: r.translation, said: r.said, english: english || Boolean(s.english && s.language !== "en"), brief: { title: r.title, scene: r.scene, people: r.people } });
  s.engine ||= "local";
  mine.text = r.text;
  for (const a of FRAMES) frames(mine)[a].on = wanted.includes(a);
  ui.pairs = null;
  await save(mine);
  write();
}

function contentStep() {
  const talk = project.settings.form === "conversation";
  const count = h("p", { class: "hint" });
  const tell = () => { count.textContent = `${project.text.trim().length.toLocaleString("vi-VN")} ký tự. ${talk ? "Mỗi dòng một lời, dạng “Tên: lời nói”. Không ghi tên cũng được." : "Viết càng đủ ý thì kịch bản càng đúng; chỉ ghi đề tài cũng được."}`; };
  const box = area(project.text, (v) => { project.text = v; tell(); saveSoon(); drawSoon(); }, 9, talk ? SAMPLE : "Nhập nội dung, ý chính hoặc bài viết bằng tiếng Việt.");
  tell();
  const said = project.settings.said ?? [];
  return step(1, "Nội dung của bạn", true, h("p", { class: "hint" }, "Dán nguyên đề bài, giống như bên Giao việc. PAOS tự hiểu và điền các bước dưới; bạn chỉ xem lại kịch bản rồi bấm tạo video."), box, count,
    h("div", { class: "row wrap" }, h("button", { class: "btn primary cv-go", disabled: Boolean(running), onclick: understand }, "⚡ Hiểu và viết kịch bản giúp tôi"), h("span", { class: "hint" }, "Hoặc tự chọn từng bước bên dưới.")),
    said.length ? h("ul", { class: "tn-said" }, ...said.map((x) => h("li", {}, x))) : "", h("div", { class: "row wrap" },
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
    s.language === "en" ? "" : englishBox(),
    s.language !== "vi" && !options.ready.voice_other ? h("p", { class: "rv-flag" }, "Chưa cài giọng cho ngôn ngữ này. Chạy: python -m providers.local_voice.polyglot") : "",
    s.language === "vi" ? "" : talk ? translationBox()
      : h("div", { class: "row wrap" }, h("button", { class: "btn", onclick: () => { s.form = "conversation"; s.given = true; ui.pairs = null; saveSoon(); draw(); checkTranslation(); } }, "📋 Tôi đã có bản dịch"), h("span", { class: "hint" }, "Chuyển sang hình thức Hội thoại để giữ đúng từng câu của bạn.")),
    h("div", { class: "row wrap" },
      talk ? "" : labelled("Độ dài", select(options.lengths.map((x) => [String(x), LENGTH_NAMES[x] ?? `${x} giây`]), String(s.length), (v) => setSetting("length", Number(v)))),
      labelled("Không khí", select([["", "Theo hình thức"], ...options.themes.map((t) => [t.id, t.name])], s.theme, (v) => setSetting("theme", v))),
      own() ? "" : labelled("Ai viết và dịch", select([...(s.engine ? [] : [["", "Bạn chọn…"]]), ["local", "AI trên máy (chữ không rời máy, không hết lượt)"], ["chatgpt", "ChatGPT miễn phí (có hạn mức)"]], s.engine, (v) => { localStorage.setItem("paos-toon-engine", v); setSetting("engine", v); })),
      !own() && s.engine === "local" && s.language !== "vi" ? labelled("Cách dịch", select([["fast", "Nhanh (khoảng 2 giây mỗi lời)"], ["careful", "Kỹ (khoảng 20 giây mỗi lời, đúng hơn)"]], s.care ?? "fast", (v) => setSetting("care", v))) : ""),
    own() ? "" : s.engine === "chatgpt"
      ? (options.ready.chatgpt ? h("p", { class: "hint" }, "Nội dung ở bước 1 sẽ được gửi tới OpenAI qua tài khoản ChatGPT của bạn.") : h("p", { class: "rv-flag" }, "Chưa đăng nhập ChatGPT. ", h("a", { href: "#settings" }, "Mở Cài đặt để đăng nhập"), ", hoặc chọn mô hình trên máy."))
      : !s.engine ? h("p", { class: "rv-flag" }, "Chọn một trong hai. AI trên máy không gửi gì đi và không hết lượt nhưng chậm hơn; ChatGPT thì nội dung được gửi tới OpenAI và có hạn mức.")
      : s.language !== "vi" && !options.ready.translator ? h("p", { class: "rv-flag" }, "Chưa cài máy dịch nên bản dịch sẽ sai nhiều. Chạy: python -m providers.local_translate.install")
      : h("p", { class: "hint" }, "Lời thoại được dịch bằng Hy-MT3 ngay trên máy. Cách nhanh hợp để làm nháp; cách kỹ đúng hơn cho video thật. Câu nào máy không chắc sẽ có dấu ⚠ ở bước 5."));
}

// Nghĩa tiếng Anh ngay dưới lời thoại, để người nước ngoài cũng xem được.
function englishBox() {
  const box = h("input", { type: "checkbox", onchange: () => setSetting("english", box.checked) });
  box.checked = Boolean(project.settings.english);
  return h("label", { class: "row tn-english" }, box, h("span", {}, h("strong", {}, "Thêm nghĩa tiếng Anh ở dưới"), h("span", { class: "hint" }, " Mỗi lời có thêm một dòng tiếng Anh, máy dịch sẵn và bạn sửa được ở bước 5.")));
}

// Người dùng đã có câu dịch thì không dịch nữa: ghép từng lời, thiếu lời nào nói rõ lời đó.
function translationBox() {
  const s = project.settings;
  const name = lang(s.language).name;
  const pick = (v) => { s.given = v; ui.pairs = null; saveSoon(); draw(); if (v) checkTranslation(); };
  const box = h("div", { class: "tn-given" }, h("strong", {}, `Bản dịch tiếng ${name}`),
    chips([[false, "🤖 Để máy dịch"], [true, "📋 Tôi đã có bản dịch"]], Boolean(s.given), pick));
  if (!s.given) {
    box.append(h("div", { class: "row wrap" }, h("button", { class: "btn", onclick: checkTranslation }, "🔍 Kiểm tra nội dung đã có câu dịch chưa"), found()));
    return box;
  }
  const text = area(s.translation, (v) => { s.translation = v; ui.pairs = null; saveSoon(); drawSoon(); clearTimeout(ui.pairTimer); ui.pairTimer = setTimeout(checkTranslation, 900); }, 7,
    `Dán bản dịch tiếng ${name} vào đây, mỗi lời một dòng, cùng thứ tự với nội dung ở bước 1.\nNếu ở bước 1 đã có cả hai thứ tiếng thì để trống ô này.`);
  box.append(labelled(`Dán câu tiếng ${name} vào đây`, text),
    h("p", { class: "hint" }, "Dán kiểu nào cũng được: riêng ở ô này, hoặc ngay ở bước 1 (xen kẽ từng dòng, hay chung một dòng cách nhau bằng dấu / | – hoặc ngoặc). Câu của bạn được giữ nguyên từng chữ."),
    h("div", { class: "row wrap" }, h("button", { class: "btn", onclick: checkTranslation }, "🔍 Kiểm tra bản dịch"), found()));
  return box;
}
function found() {
  return (ui.found = h("div", { class: "tn-found", role: "status" }, ...foundView()));
}
function foundView() {
  const r = ui.pairs;
  if (!r) return [];
  const s = project.settings;
  const out = [h("p", { class: r.ready ? "tn-ok" : "rv-flag" }, `${r.ready ? "✅" : r.done ? "⚠" : "ℹ"} ${r.reason}${r.done ? ` Ghép được ${r.done}/${r.lines.length} lời.` : ""}`)];
  if (!r.done) { if (!s.given) out.push(h("p", { class: "hint" }, "Nội dung chưa có câu dịch: cứ để máy dịch, hoặc chọn “Tôi đã có bản dịch” rồi dán vào.")); return out; }
  if (!s.given) out.push(h("button", { class: "btn primary", onclick: () => { s.given = true; saveSoon(); draw(); } }, "Dùng bản dịch này, không dịch lại"));
  if (r.missing.length) out.push(h("p", { class: "hint" }, `Lời chưa có câu dịch: ${r.missing.slice(0, 12).join(", ")}${r.missing.length > 12 ? "…" : ""}. Bạn điền ở bước 5, hoặc bấm “Dịch lại” ở đó để máy dịch riêng những lời này.`));
  out.push(h("details", { open: !r.ready }, h("summary", {}, "Xem máy ghép từng lời thế nào"), h("table", { class: "tn-pairs" },
    ...r.lines.map((x, i) => h("tr", { class: x.spoken ? "" : "bad" }, h("td", {}, String(i + 1)), h("td", {}, x.speaker), h("td", {}, x.original || "—"), h("td", {}, x.spoken || "(chưa có)"))))));
  return out;
}
async function checkTranslation() {
  const mine = project;
  if (!mine?.text.trim()) { toast("Nhập nội dung ở bước 1 trước", "err"); return; }
  const s = mine.settings;
  const r = await postJson("/v1/toon/bilingual", { text: mine.text, translation: s.given ? s.translation ?? "" : "", language: s.language }).catch((e) => { toast(e.message, "err"); return null; });
  if (!r || project !== mine) return;
  ui.pairs = r;
  ui.found?.replaceChildren(...foundView());
}

function writeStep() {
  const s = project.settings;
  const ready = project.text.trim().length > 0;
  return step(4, own() ? "Ghép kịch bản" : "AI viết và dịch", ready,
    h("div", { class: "row wrap" }, h("button", { class: "btn primary cv-go", disabled: Boolean(running) || !ready, onclick: write }, own() ? (written() ? "🔁 Ghép lại từ bản dịch của tôi" : "📋 Dùng bản dịch của tôi") : written() ? "🔁 Viết lại" : s.language === "vi" ? "✍️ Viết kịch bản" : `✍️ Viết và dịch sang tiếng ${lang(s.language).name}`),
      h("span", { class: "hint" }, own() ? "Không dịch, không sửa chữ nào của bạn. Chỉ mất vài giây." : "Chưa vẽ hay dựng gì. Bạn xem và sửa ở bước 5 trước.")),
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
    "meaning" in line && !script.translated ? labelled("Nghĩa tiếng Việt", area(line.meaning, (v) => { line.meaning = v; line.edited = true; saveSoon(); }, 1)) : "",
    project.settings.english && "english" in line ? labelled("Nghĩa tiếng Anh", area(line.english, (v) => { line.english = v; line.edited = true; saveSoon(); }, 1)) : "",
    ...(line.check ?? []).map((x) => h("p", { class: "rv-flag" }, `⚠ ${x}`)),
    script.translated ? h("div", { class: "row wrap" },
      (line.check ?? []).length ? h("button", { class: line.seen ? "btn on" : "btn", "aria-pressed": String(Boolean(line.seen)), onclick: () => { line.seen = !line.seen; saveSoon(); draw(); } }, line.seen ? "✓ Bạn đã xem câu này" : "Tôi đã xem, câu này đúng") : "",
      h("button", { class: "btn", disabled: Boolean(running), title: "Dùng mô hình dịch lớn cho riêng câu này (khoảng 20 giây); bản cũ vẫn được giữ", onclick: () => { line.retry = (line.retry ?? 0) + 1; line.stale = true; line.seen = false; saveSoon(); launch("translate"); } }, "🔍 Dịch kỹ câu này")) : "",
    ...(puppetStyle() ? [moodRow(line)] : [thingRow(line), actingRow(line, i)]));
  return row;
}

// Vật được nhắc tới trong lời này: hiện trong tay ai hoặc ở đằng xa, kèm cảnh cận và tên gọi.
// Danh sách dài lặp ở mỗi lời: chỉ dựng đủ khi người dùng sắp mở, trang có trăm lời vẫn nhẹ.
function lazySelect(list, value, onchange) {
  const el = select(list.filter(([v]) => v === value), value, onchange);
  const fill = () => { if (el.options.length < list.length) { el.replaceChildren(...list.map(([v, t]) => h("option", { value: v }, t))); el.value = value; } };
  for (const e of ["pointerdown", "focus", "keydown"]) el.addEventListener(e, fill);
  return el;
}
const THING_PLACES = [["near", "Trong tay người nói"], ["there", "Ở chỗ người nghe"], ["far", "Ở đằng xa, người nói chỉ tay"], ["said", "Chỉ hiện cận cảnh"]];
function thingRow(line) {
  const now = line.thing;
  const set = (thing) => { line.thing = thing; line.thing_set = true; line.edited = true; saveSoon(); draw(); };
  const other = project.script.characters.find((c) => c.name !== line.speaker && !c.offscreen)?.name ?? "";
  const put = (base, place) => ({ ...base, place, holder: place === "near" ? line.speaker : place === "there" ? other : "", new: true, point: place === "there" || place === "far" });
  const photos = library.filter((m) => m.kind === "photo");
  const all = [["", "Không có vật nào"], ...options.library.things.map((t) => [t.id, t.name]), ...photos.map((m) => [`@${m.name}`, `Ảnh: ${m.name.slice(0, 30)}`])];
  const current = now ? now.key || `@${now.picture}` : "";
  const pick = lazySelect(all, current, (v) => set(!v ? null : put(v.startsWith("@") ? { key: "", picture: v.slice(1), name: "" } : { key: v, picture: "" }, now?.place ?? "near")));
  const image = now ? h("img", { class: "tn-thing", src: now.key ? `/v1/toon/things/${now.key}.png` : `/v1/media/${encodeURIComponent(now.picture)}/raw`, alt: "" }) : "";
  const title = now && !now.key ? h("input", { type: "text", placeholder: "Tên gọi hiện dưới ảnh", oninput: (e) => { now.name = e.target.value; line.thing_set = true; saveSoon(); } }) : "";
  if (title) title.value = now.name ?? "";
  return h("div", { class: "row wrap tn-thingrow" }, image, labelled("🖼 Vật trong hình", pick),
    now ? labelled("Ở đâu", select(THING_PLACES, now.place, (v) => set(put(now, v)))) : "",
    title ? labelled("Tên gọi", title) : "",
    now?.ask ? h("span", { class: "hint" }, "Đang hỏi nên tên gọi để dấu “?”") : "",
    picker("＋ Ảnh của tôi", ".jpg,.jpeg,.png,.webp", async (name) => { library = await api("/v1/media"); set(put({ key: "", picture: name, name: "" }, now?.place ?? "near")); }));
}

// Tên nhân vật viết bằng chữ Nhật, Hàn, Trung. Sửa ở đây thì mọi lời đổi theo.
const SCRIPT_NAMES = { ja: "tiếng Nhật", ko: "tiếng Hàn", zh: "tiếng Trung" };
const latin = (word) => new RegExp(`(?<![A-Za-zÀ-ỹ])${word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![A-Za-zÀ-ỹ])`, "g");
function renameAll(word, from, to) {
  for (const x of project.script.lines) {
    const next = from ? x.spoken.split(from).join(to) : x.spoken.replace(latin(word), to);
    if (next !== x.spoken) { x.spoken = next; x.edited = true; }
  }
  project.script.names = { ...project.script.names, [word]: to };
  saveSoon(); draw();
}
function namesBox() {
  const code = project.script.language;
  if (!SCRIPT_NAMES[code] || !project.script.translated) return "";
  const words = [...new Set(project.script.characters.flatMap((c) => c.name.match(/[A-Za-zÀ-ỹ]+/g) ?? []))];
  const left = words.filter((w) => project.script.lines.some((x) => latin(w).test(x.spoken)));
  const forms = project.script.names ?? {};
  const fix = async () => {
    const found = await postJson("/v1/toon/names", { names: left, language: code }).catch(() => ({}));
    for (const w of left) if (found[w]) renameAll(w, "", found[w]);
    const rest = left.filter((w) => !found[w]);
    if (rest.length) toast(`Chưa biết cách viết ${rest.join(", ")}: hãy tự điền ở ô tên`, "err");
  };
  const rows = [...new Set([...Object.keys(forms), ...left])].map((w) => {
    const box = h("input", { type: "text", class: "tn-name", onchange: () => { const v = box.value.trim(); if (v && v !== forms[w]) renameAll(w, forms[w] ?? "", v); } });
    box.value = forms[w] ?? "";
    return labelled(w, box);
  });
  if (!rows.length) return "";
  return h("div", { class: "tn-names" }, h("strong", {}, `Tên nhân vật bằng ${SCRIPT_NAMES[code]}`),
    left.length ? h("p", { class: "rv-flag" }, `Còn để chữ Latin trong câu dịch: ${left.join(", ")}. `, h("button", { class: "btn", onclick: fix }, `Đổi hết sang ${SCRIPT_NAMES[code]}`)) : "",
    h("div", { class: "row wrap" }, ...rows));
}

// Nhân vật truyền thống chỉ có nửa người: diễn bằng nét mặt và dáng đầu, chưa cầm đồ hay đi lại.
const moodRow = (line) => h("div", { class: "row wrap" }, labelled("Cảm xúc", select(pairs(options.library.emotions, NAMES.emotion), line.emotion, (v) => { line.emotion = v; line.felt = true; line.edited = true; saveSoon(); })));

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
  if (!ui.gate || !written()) return; // ô xác nhận có thể còn sót từ dự án vừa mở trước đó
  const waiting = stale();
  const ok = confirmed();
  const doubtful = project.script.lines.filter((x) => (x.check ?? []).length && !x.seen).length;
  ui.gate.replaceChildren(
    waiting ? h("button", { class: "btn", disabled: Boolean(running), onclick: () => launch("translate") }, `🔁 Dịch lại câu đã sửa (${waiting})`) : "",
    h("button", { class: ok ? "btn cv-go" : "btn primary cv-go", disabled: Boolean(running) || ok || waiting > 0 || doubtful > 0 || outdated(), onclick: () => { project.confirmed = fingerprint(project.script); ui.unfold = true; saveSoon(); draw(); document.getElementById("tn-6")?.scrollIntoView({ behavior: "smooth" }); } }, ok ? "✓ Đã xác nhận" : "✅ Tôi đã đọc, xác nhận kịch bản"),
    h("span", { class: "hint" }, ok ? "Sửa chữ hay hành động nào thì phải xác nhận lại." : waiting ? "Dịch lại câu đã sửa rồi mới xác nhận được." : doubtful ? `Còn ${doubtful} lời máy không chắc (dấu ⚠): xem từng lời, bấm “Tôi đã xem” hoặc sửa lại.` : "Video chỉ được tạo sau khi bạn xác nhận."));
  for (const b of page?.querySelectorAll("[data-make]") ?? []) b.disabled = Boolean(running) || !ok;
}

function reviewStep() {
  if (!written()) return step(5, "Kiểm tra và xác nhận", false, h("p", { class: "hint" }, "Kịch bản sẽ hiện ở đây."));
  const script = project.script;
  ui.gate = h("div", { class: "row wrap tn-gate" });
  const found = script.source_language && script.source_language !== "vi" ? ` · nội dung gốc: ${lang(script.source_language).name}` : "";
  return step(5, "Kiểm tra và xác nhận", true,
    h("p", {}, h("strong", {}, script.title || "Chưa có tên"), script.title_translated && script.translated ? ` · ${script.title_translated}` : "", h("span", { class: "hint" }, ` · ${script.lines.length} lời · ${script.given ? "bản dịch của bạn" : script.engine === "chatgpt" ? "ChatGPT viết" : "mô hình trên máy viết"}${found}`)),
    ...(script.notes ?? []).map((n) => h("p", { class: "rv-flag" }, n)),
    script.translated && !script.given ? h("p", { class: "hint" }, "“Dịch ngược” là nghĩa tiếng Việt của đúng câu sẽ được đọc, để bạn kiểm được cả khi không biết thứ tiếng đó.") : "",
    namesBox(),
    confirmed() && !ui.unfold ? h("div", { class: "row wrap" }, h("p", { class: "hint" }, `${script.lines.length} lời đã xác nhận.`), h("button", { class: "btn", onclick: () => { ui.unfold = true; draw(); } }, "Xem và sửa từng lời"))
      : h("div", { class: "tn-lines" }, ...script.lines.map(lineRow)),
    (script.cards ?? []).length ? h("details", { open: true }, h("summary", {}, `Bảng minh họa (${script.cards.length})`), ...script.cards.map(cardRow)) : "",
    h("details", {}, h("summary", {}, `Bối cảnh (${(script.places ?? []).length})`), ...(script.places ?? []).map(placeRow)),
    progressBar("translate"), ui.gate);
}

const puppetStyle = () => project.settings.style === "puppet"; // tranh gốc, cùng dàn nhân vật với Giao việc
const drawnStyle = () => project.settings.style === "drawn" || puppetStyle();
// Phong cách tranh gốc chỉ dùng những người đã có giọng đúng tuổi.
const castLibrary = () => (puppetStyle() ? { ...options.library, models: options.library.models.filter((m) => options.puppets.includes(m.id)) } : options.library);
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

// Đổi sang hình của giới khác thì giọng cũng phải đổi theo, không để hình nữ nói giọng nam.
function matchVoice(person, model) {
  if (model.gender === person.gender && model.age === person.age) return;
  const changed = model.gender !== person.gender;
  Object.assign(person, { gender: model.gender, age: model.age });
  if (!changed || !person.voice) return;
  const used = project.script.characters.filter((c) => c !== person).map((c) => c.voice?.id);
  const list = (options.voices[project.script.language || "vi"] ?? []).filter((v) => v.gender === model.gender);
  const next = list.find((v) => !used.includes(v.id)) ?? list[0];
  if (next) { person.voice.id = next.id; toast(`${person.name}: đã đổi sang giọng ${next.name}`); }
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
  const looks = person.offscreen ? "" : h("details", { open: ui.openLooks.has(person.name), ontoggle: (e) => { if (e.target.open) ui.openLooks.add(person.name); else ui.openLooks.delete(person.name); } }, h("summary", {}, "Đổi ngoại hình"), drawnStyle() ? modelPicker(person, castLibrary(), (m) => { matchVoice(person, m); saveSoon(); draw(); }) : lookEditor(person, options.library, () => { saveSoon(); draw(); }),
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
function captionDemo(aspect) {
  const frame = frames()[aspect];
  const c = frame.captions;
  const code = project.script.language || "vi";
  const reading = c.reading !== false;
  const words = DEMO[code].map(([w, top, low], i) => h("span", { class: `tn-word ${i === 0 && c.look !== "outline" ? "on" : ""}` },
    reading && code === "ja" ? h("i", {}, top || "\u00a0") : "", h("b", {}, w), reading && low ? h("small", {}, low) : ""));
  const vietnamese = code !== "vi" && (c.look === "full" || frame.subtitles === "both") ? h("div", { class: "tn-vi" }, "Bạn đến muộn đó.") : "";
  const picture = options.styles.find((x) => x.id === project.settings.style)?.image ?? "toon/anime3d.jpg";
  if (frame.subtitles === "none") return h("div", { class: "tn-demo at-bottom" });
  if (c.look === "full") {
    const block = (dim) => h("div", { class: dim ? "tn-block dim" : "tn-block" }, h("div", { class: "tn-words" }, ...words.map((w) => w.cloneNode(true))), vietnamese ? vietnamese.cloneNode(true) : "");
    return h("div", { class: aspect === "16:9" ? "tn-full wide" : "tn-full" }, h("img", { src: picture, alt: "" }), h("div", {}, block(false), block(true)));
  }
  return h("div", { class: `tn-demo at-${c.place} size-${c.size} look-${c.look} font-${c.font}` }, h("div", {}, h("div", { class: "tn-words" }, ...words), vietnamese));
}

// Một khung hình: có làm không, và phụ đề của riêng nó.
function frameCard(aspect) {
  const frame = frames()[aspect];
  const c = frame.captions;
  const code = project.script.language || "vi";
  const set = (part) => { Object.assign(frame, part); saveSoon(); draw(); };
  const setLook = (key, value) => set({ captions: { ...c, [key]: value } });
  const box = h("input", { type: "checkbox", onchange: () => set({ on: box.checked }) });
  box.checked = frame.on;
  const show = (v) => set(v === "none" ? { subtitles: "none" } : {
    subtitles: frame.subtitles === "none" ? (project.script.translated ? "both" : "yes") : frame.subtitles,
    captions: { ...c, look: v === "full" ? "full" : c.look === "full" ? "karaoke" : c.look },
  });
  const full = c.look === "full";
  return h("div", { class: frame.on ? "tn-frame on" : "tn-frame" },
    h("label", { class: "tn-pick" }, box, h("span", { class: `tn-ratio r${aspect.replace(":", "x")}` }), h("strong", {}, FRAME_NAMES[aspect])),
    !frame.on ? "" : h("div", {},
      labelled("Phụ đề", select(DISPLAY, frame.subtitles === "none" ? "none" : full ? "full" : "over", show)),
      frame.subtitles === "none" ? "" : h("div", { class: "row wrap" },
        full ? "" : labelled("Nội dung", select(project.script.translated ? SUBS : SUBS.slice(0, 1), frame.subtitles, (v) => set({ subtitles: v }))),
        full ? "" : labelled("Kiểu", select(LOOKS, c.look, (v) => setLook("look", v))),
        labelled("Cỡ chữ", select(SIZES, c.size, (v) => setLook("size", v))),
        full ? "" : labelled("Vị trí", select(PLACES, c.place, (v) => setLook("place", v))),
        ["ja", "zh", "ko"].includes(code) ? labelled(code === "ja" ? "Furigana, romaji" : "Cách đọc", select([["yes", "Hiện"], ["no", "Ẩn"]], c.reading === false ? "no" : "yes", (v) => setLook("reading", v === "yes"))) : "",
        ["vi", "en"].includes(code) ? labelled("Font", select(FONTS, c.font, (v) => setLook("font", v))) : ""),
      captionDemo(aspect)));
}

function lookStep() {
  if (!written()) return step(6, "Hình và giọng", false, h("p", { class: "hint" }, "Chọn sau khi có kịch bản."));
  const s = project.settings;
  const sounds = library.filter((m) => m.kind === "audio");
  const styles = options.styles.map((x) => h("button", { class: x.id === s.style ? "tn-style on" : "tn-style", "aria-pressed": String(x.id === s.style), onclick: () => setSetting("style", x.id) }, h("img", { src: x.image, alt: "", loading: "lazy" }), h("span", {}, x.name)));
  return step(6, "Hình và giọng", true,
    h("h4", {}, "Phong cách"), h("div", { class: "tn-styles" }, ...styles),
    s.style === "anime3d" && !options.ready.cast3d ? h("p", { class: "rv-flag" }, "Chưa tải nhân vật 3D. Chạy: python -m providers.local_toon.cast3d") : "",
    h("h4", {}, "Nhân vật và giọng nói"), ...project.script.characters.map(voiceRow), ui.player,
    h("h4", {}, "Âm thanh và độ nét"),
    h("div", { class: "row wrap" },
      labelled("Độ nét", select([["1080", "1080p"], ["720", "720p (dựng nhanh hơn)"]], s.quality ?? "1080", (v) => setSetting("quality", v))),
      labelled("Tiếng động", select([["yes", "Có (bước chân, cửa…)"], ["no", "Không"]], s.sounds === false ? "no" : "yes", (v) => setSetting("sounds", v === "yes"))),
      labelled("Nhạc nền", select([["auto", "Nhạc nhẹ tự tạo"], ["none", "Không nhạc"], ...sounds.map((m) => [m.name, m.name.slice(-30)])], s.music, (v) => setSetting("music", v))),
      formOf().picture ? picker(s.picture ? "🖼 Đổi ảnh sản phẩm" : "🖼 Thêm ảnh sản phẩm", ".jpg,.jpeg,.png,.webp", (name) => setSetting("picture", name)) : "",
      formOf().picture && s.picture ? h("button", { class: "btn", onclick: () => setSetting("picture", "") }, `Bỏ ảnh ${s.picture.slice(-24)}`) : ""));
}

/** Khung hình của phong cách tranh gốc: phụ đề đã thiết kế sẵn trong thẻ lời thoại. */
function puppetFrame(aspect) {
  const frame = frames()[aspect];
  const box = h("input", { type: "checkbox", onchange: () => { frame.on = box.checked; saveSoon(); draw(); } });
  box.checked = frame.on;
  return h("div", { class: frame.on ? "tn-frame on" : "tn-frame" }, h("label", { class: "tn-pick" }, box, h("span", { class: `tn-ratio r${aspect.replace(":", "x")}` }), h("strong", {}, FRAME_NAMES[aspect])));
}

function makeStep() {
  const ok = confirmed();
  const count = written() ? chosen().filter((a) => !puppetStyle() || a !== "1:1").length : 0;
  return step(7, "Khung hình, tạo video", ok,
    written() ? h("div", {}, h("p", { class: "hint" }, "Chọn một hay nhiều khung hình. Mỗi khung có phụ đề riêng; giọng đọc chỉ thu một lần, và khung nào xong sẽ hiện ngay ở bước 8."),
      puppetStyle() ? h("div", { class: "tn-frames" }, ...FRAMES.slice(0, 2).map(puppetFrame)) : h("div", { class: "tn-frames" }, ...FRAMES.map(frameCard))) : "",
    h("div", { class: "row wrap" },
      h("button", { class: "btn primary cv-go", "data-make": "1", disabled: Boolean(running) || !ok || !count, onclick: () => launch("make") }, count > 1 ? `🎬 Tạo ${count} video` : "🎬 Tạo video"),
      h("button", { class: "btn", "data-make": "1", disabled: Boolean(running) || !ok || !count, onclick: () => launch("draft") }, "Xem nháp trước"),
      h("span", { class: "hint" }, !ok ? "Xác nhận kịch bản ở bước 5 trước." : !count ? "Chọn ít nhất một khung hình." : "Bản nháp nhỏ và ít khung hình hơn. Giọng, tranh đã làm được dùng lại cho bản chính.")),
    running && ["make", "draft"].includes(running.step) ? h("p", { class: "hint" }, "Tiến độ và video đã xong nằm ở phần Kết quả, đầu trang.") : "");
}

// Đã có video hay đang làm: kết quả nằm trên đầu, không phải cuộn qua cả kịch bản dài.
const hasResults = () => Object.keys(results()).length > 0 || (running && ["make", "draft"].includes(running.step));

function resultCard(aspect) {
  const out = results()[aspect];
  const making = running && ["make", "draft"].includes(running.step);
  const older = out && making && out.pid !== running.pid && project.export.wanted?.includes(aspect);
  const card = h("div", { class: "tn-result" }, h("strong", {}, FRAME_NAMES[aspect]),
    !out ? h("p", { class: "hint" }, making ? "Đang làm, xong sẽ hiện ở đây." : "Chưa dựng được khung này. Bấm Tạo video để thử lại.") : h("div", {},
      older ? h("p", { class: "hint" }, "Bản trước. Bản mới đang được làm.") : "",
      out.draft ? h("p", { class: "rv-flag" }, "Đây là bản nháp.") : "",
      h("video", { src: artifactUrl(out.video), controls: true, playsinline: true, preload: "metadata", class: "rd-result" }),
      h("div", { class: "row wrap" },
        h("a", { class: "btn primary", href: artifactUrl(out.video), download: `${project.id}-${aspect.replace(":", "x")}.mp4` }, "⬇ Tải video"),
        out.subtitle ? h("a", { class: "btn", href: artifactUrl(out.subtitle), download: `${project.id}-${aspect.replace(":", "x")}.srt` }, "⬇ Phụ đề") : "",
        h("button", { class: "btn", onclick: () => postJson("/v1/open-folder", { target: "artifacts", artifact_id: out.video }).catch((e) => toast(e.message, "err")) }, "📂 Mở thư mục"))));
  ui.results = { ...ui.results, [aspect]: card };
  return card;
}

function resultStep() {
  const out = project.export;
const have = results();
  const list = FRAMES.filter((a) => have[a] || out.wanted?.includes(a));
  if (!list.length) return step(8, "Kết quả", false, h("p", { class: "hint" }, "Video sẽ hiện ở đây."));
  return step(8, "Kết quả", true,
    progressBar("make", "draft"),
    !running && !confirmed() && written() ? h("p", { class: "hint" }, "Kịch bản đã đổi sau khi tạo video này. Muốn có bản mới thì xác nhận lại ở bước 5.") : "",
    h("div", { class: "tn-results" }, ...list.map(resultCard)),
    (out.images ?? []).length ? h("details", {}, h("summary", {}, "Giữ lại bối cảnh cho video sau"), h("div", { class: "tn-grid" }, ...out.images.map((id) => h("figure", { class: "tn-act" }, h("img", { src: artifactUrl(id), alt: "", loading: "lazy" }), h("figcaption", {}, h("button", { class: "btn", onclick: async () => {
      try { const blob = await (await fetch(artifactUrl(id))).blob(); const label = `${(project.script.places?.[0]?.name || project.title).replace(/[^\p{L}\p{N}]+/gu, "-").slice(0, 36)}-${id.slice(-4)}`; await api(`/v1/media/${encodeURIComponent(`canh-${label}.png`)}`, { method: "PUT", body: blob }); library = await api("/v1/media"); toast("Đã lưu vào thư viện bối cảnh"); } catch (e) { toast(e.message, "err"); }
    } }, "Lưu vào thư viện")))))) : "");
}

function rail() {
  const at = Object.keys(results()).length && !running ? 9 : hasResults() ? 8 : confirmed() ? 7 : written() && !outdated() ? 5 : project.text.trim() ? 4 : 1;
  return h("ol", { class: "tn-rail" }, ...STEPS.map((name, i) => h("li", { class: i + 1 < at ? "done" : i + 1 === at ? "now" : "" }, h("a", { href: `#tn-${i + 1}`, onclick: (e) => { e.preventDefault(); document.getElementById(`tn-${i + 1}`)?.scrollIntoView({ behavior: "smooth" }); } }, h("b", {}, String(i + 1)), h("span", {}, name)))));
}

// Kịch bản viết từ trước chưa có phần vật trong hình: tra một lần khi mở.
async function findThings() {
  const lines = project.script.lines ?? [];
  if (!lines.length || (project.script.script_language ?? "vi") !== "vi" || lines.some((x) => "thing" in x)) return;
  const found = await postJson("/v1/toon/things/find", { lines: lines.map((x) => ({ speaker: x.speaker, original: x.original })) }).catch(() => null);
  if (found?.some(Boolean)) lines.forEach((x, i) => { x.thing = found[i]; });
}

async function open(id) {
  ui.message = "";
  ui.unfold = false;
  ui.pairs = null;
  if (runs.has(id)) project = runs.get(id).mine; // đang theo dõi: dùng đúng bản đang được cập nhật
  else {
    const base = fresh();
    const data = await api(`/v1/toons/${id}`);
    project = { ...base, ...data, settings: { ...base.settings, ...data.settings } };
    await findThings();
    resume(project);
  }
  draw();
  if (Object.keys(results()).length) window.scrollTo(0, 0);
}
// Việc giao từ lần mở trước (đóng trình duyệt, tắt máy): theo dõi tiếp, xong rồi thì cất kết quả luôn.
function resume(mine) {
  const [name, pid] = Object.entries(mine.jobs ?? {})[0] ?? [];
  if (name) follow(name, pid, mine);
}

const stateOf = (p) => { // trạng thái thật của một dự án trong danh sách
  const run = runs.get(p.id);
  if (run) return `⏳ ${STEP_NAMES[run.step].toLowerCase()} ${run.percent}%`;
  return p.done ? "✅ đã có video" : p.lines ? "📝 đã có kịch bản, chưa tạo video" : "chưa viết kịch bản";
};
async function drawList() {
  clearTimeout(ui.listTimer);
  const found = await api("/v1/toons").catch(() => []);
  if (project || tab !== "projects") return;
  for (const p of found) {
    if (!Object.keys(p.jobs ?? {}).length || runs.has(p.id)) continue;
    const base = fresh();
    const data = await api(`/v1/toons/${p.id}`).catch(() => null);
    if (data) resume({ ...base, ...data, settings: { ...base.settings, ...data.settings } });
  }
  if (project) return;
  ui.body.replaceChildren(
    h("div", { class: "row" }, h("button", { class: "btn primary cv-go", onclick: () => { project = fresh(); ui.message = ""; ui.pairs = null; ui.unfold = false; draw(); } }, "➕ Video mới")),
    found.length ? h("div", { class: "panel" }, ...found.map((p) => h("div", { class: "row between tn-item" },
      h("span", {}, `${ICONS[p.form] ?? "🎬"} `, h("strong", {}, p.title), h("span", { class: "hint" }, ` · ${stateOf(p)}`)),
      h("span", {}, h("button", { class: "btn", onclick: () => open(p.id).catch((e) => toast(e.message, "err")) }, p.done ? "Xem" : "Mở"), " ",
        h("button", { class: "btn", onclick: () => erase(`/v1/toons/${p.id}`, `Xóa dự án “${p.title}” cùng các video đã dựng từ nó?`, drawList) }, "Xóa"))))) : h("p", { class: "empty" }, "Chưa có video nào. Bấm “Video mới” để bắt đầu."));
  if (runs.size) ui.listTimer = setTimeout(() => { if (!project && tab === "projects") drawList(); }, 3000);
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
  running = project ? runs.get(project.id) ?? null : null;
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
    h("div", { class: "row" }, h("button", { class: "btn", onclick: async () => { await save(); project = null; draw(); } }, "← Danh sách video")),
    rail(), ...(hasResults() ? [resultStep()] : []), contentStep(), formStep(), languageStep(), writeStep(), reviewStep(), lookStep(), makeStep(), ...(hasResults() ? [] : [resultStep()]));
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

export async function render(root, ctx = {}) {
  [options, library, savedCast] = await Promise.all([api("/v1/toon/options"), api("/v1/media"), listCast()]);
  page ??= build();
  root.replaceChildren(page);
  if (ctx.arg) { // mở thẳng một dự án từ màn Công việc: #toon/<mã>
    history.replaceState(null, "", "#toon");
    tab = "projects";
    if (project?.id !== ctx.arg) {
      await save();
      project = null;
      await open(ctx.arg).catch(() => toast("Dự án này đã bị xóa", "err"));
    }
  }
  draw();
}
