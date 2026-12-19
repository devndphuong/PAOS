// Studio (ADR-0042): brief -> phân cảnh -> sửa -> xem trước -> dựng. Mọi thứ chạy trên máy bạn.
import { api, h, toast, intro, postJson } from "./lib.js";
import { mediaPicker, pickedMedia, setPickedMedia } from "./media.js";

const TEMPLATES = [["", "Tự chọn theo nội dung"], ["fashion", "Thời trang"], ["product", "Giới thiệu sản phẩm"], ["promo", "Khuyến mãi"], ["edu", "Hướng dẫn"], ["story", "Kể chuyện"], ["news", "Bản tin"], ["review", "Đánh giá"], ["cinematic", "Điện ảnh"]];
const ASPECTS = [["9:16", "Dọc 9:16"], ["16:9", "Ngang 16:9"], ["1:1", "Vuông 1:1"]];
const TRANSITIONS = [["", "Theo mẫu"], ["wipe", "Quét"], ["flash", "Lóe sáng"], ["zoom", "Phóng"], ["slide", "Trượt"], ["fade", "Mờ đen"], ["circle", "Vòng tròn"], ["none", "Cắt thẳng"]];
const MOTIONS = [["", "Theo mẫu"], ["zoom_in", "Tiến gần"], ["zoom_out", "Lùi xa"], ["pan_left", "Lia trái"], ["pan_right", "Lia phải"], ["tilt_up", "Nghiêng lên"], ["punch", "Đập mạnh"]];
const LAYOUTS = [["", "Theo mẫu"], ["full", "Toàn khung"], ["card", "Thẻ ảnh"], ["split", "Chia đôi"], ["cinema", "Điện ảnh"]];
const BRIEF = "- Thông điệp: \n- Khách hàng: \n- Sản phẩm: \n- Phong cách: \n- Mục tiêu: \n- Ưu đãi: \n- Giá: \n- Kêu gọi: \n- Thương hiệu: ";

let page = null;
let board = null; // phân cảnh đang sửa
let library = [];
let briefText = "";

const select = (options, value, onchange) => {
  const el = h("select", { onchange: () => onchange(el.value) }, ...options.map(([v, t]) => h("option", { value: v }, t)));
  el.value = value ?? "";
  return el;
};
const field = (label, control) => h("label", { class: "fld" }, h("span", {}, label), control);
const input = (value, onchange, attrs = {}) => {
  const el = h("input", { type: "text", ...attrs, onchange: () => onchange(el.value) });
  el.value = value ?? "";
  return el;
};
const check = (label, value, onchange) => {
  const el = h("input", { type: "checkbox", onchange: () => onchange(el.checked) });
  el.checked = Boolean(value);
  return h("label", { class: "chk" }, el, label);
};
const rawUrl = (name) => `/v1/media/${encodeURIComponent(name)}/raw`;
const estimate = (s) => Math.max(Number(s.duration) || 0, (s.voice || "").split(/\s+/).filter(Boolean).length * 0.3 + 0.7, 2.6);

async function submit(name, spec, status, after) {
  if (!name.trim()) { toast("Hãy điền tên video", "err"); return; }
  status.textContent = "Đang giao việc…";
  let job;
  try { job = await postJson("/v1/jobs", { intent: "video.create", name: name.trim(), spec }); }
  catch (e) { status.textContent = `Không giao được: ${e.message}`; return; }
  const started = Date.now();
  for (;;) {
    await new Promise((r) => setTimeout(r, 1500));
    let p;
    try { p = await api(`/v1/processes/${job.pid}`); } catch { continue; }
    const secs = Math.round((Date.now() - started) / 1000);
    status.textContent = `PID ${job.pid}: ${p.state} · ${p.state === "SUCCEEDED" ? 100 : Math.round(p.progress)}% · ${secs}s`;
    if (["SUCCEEDED", "FAILED", "CANCELLED", "FAILED_FINAL"].includes(p.state)) {
      if (p.state !== "SUCCEEDED") {
        const d = await api(`/v1/processes/${job.pid}/detail`).catch(() => null);
        status.textContent = `Lỗi: ${d?.error?.message ?? p.error_code ?? p.state}`;
        return;
      }
      await after(job);
      return;
    }
  }
}

async function showResult(job, box) {
  const files = (await api(`/v1/processes/${job.pid}/detail`)).files;
  const video = files.find((f) => f.mime === "video/mp4" && (f.type === "video" || f.type === "preview"));
  if (!video) { box.replaceChildren(h("p", { class: "note warn" }, "Không có file video — kiểm tra `paosctl media status`.")); return; }
  const report = files.find((f) => f.type === "report");
  const qc = report ? await api(`/v1/artifacts/${report.artifact_id}`).then((a) => JSON.parse(a.content)).catch(() => null) : null;
  const url = `/v1/artifacts/${video.artifact_id}/raw`;
  box.replaceChildren(
    h("video", { controls: true, src: url, class: `media studio-video r${(board?.aspect || "9:16").replace(":", "x")}` }),
    h("div", { class: "row" },
      h("a", { class: "btn", href: url, download: "video.mp4" }, "⬇ Tải về"),
      h("button", { class: "btn", onclick: () => postJson("/v1/open-folder", { target: "artifacts", artifact_id: video.artifact_id }).catch((e) => toast(e.message, "err")) }, "📂 Mở thư mục")),
    qc ? h("p", { class: "hint" }, qc.warnings?.length ? `Kiểm lỗi: ${qc.warnings.join("; ")}` : `Kiểm lỗi: đạt · dài ${qc.duration_sec}s`) : h("span"));
}

async function loadBoard(job, editor) {
  const d = await api(`/v1/processes/${job.pid}/detail`);
  const f = d.files.find((x) => x.type === "storyboard");
  if (!f) throw new Error("Việc này không có phân cảnh");
  board = JSON.parse((await api(`/v1/artifacts/${f.artifact_id}`)).content);
  briefText = d.text;
  library = await api("/v1/media");
  editor.draw();
}

function recorder(scene, redraw) {
  let rec = null;
  const button = h("button", { class: "btn", onclick: async () => {
    if (rec) { rec.stop(); return; }
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { toast("Không mở được micro", "err"); return; }
    const chunks = [];
    rec = new MediaRecorder(stream);
    rec.ondataavailable = (e) => chunks.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      rec = null;
      try {
        const saved = await api(`/v1/media/${encodeURIComponent(`ghi-am-${Date.now()}.weba`)}`, { method: "PUT", body: new Blob(chunks) });
        scene.voice_file = saved.name;
        library = await api("/v1/media");
        redraw();
      } catch (e) { toast(e.message, "err"); }
    };
    rec.start();
    button.textContent = "■ Dừng ghi";
  } }, "🎤 Ghi giọng");
  return button;
}

// Kéo chuột quanh người trên ảnh để chỉ cho GrabCut đâu là chủ thể.
function boxPicker(name, redraw) {
  const wrap = h("div", { class: "boxpick", title: "Kéo chuột khoanh quanh người/sản phẩm" }, h("img", { src: rawUrl(name), draggable: "false", alt: name }));
  const mark = h("div", { class: "boxmark" });
  wrap.append(mark);
  const paint = (b) => { mark.style.cssText = b ? `left:${b[0] * 100}%;top:${b[1] * 100}%;width:${b[2] * 100}%;height:${b[3] * 100}%` : "display:none"; };
  paint(board.boxes?.[name]);
  let start = null;
  const at = (e) => { const r = wrap.getBoundingClientRect(); return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))]; };
  const rect = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])];
  wrap.addEventListener("pointerdown", (e) => { start = at(e); wrap.setPointerCapture(e.pointerId); });
  wrap.addEventListener("pointermove", (e) => { if (start) paint(rect(start, at(e))); });
  wrap.addEventListener("pointerup", (e) => {
    if (!start) return;
    const b = rect(start, at(e));
    start = null;
    if (b[2] > 0.05 && b[3] > 0.05) { board.boxes = { ...(board.boxes || {}), [name]: b }; redraw(); }
    else paint(board.boxes?.[name]);
  });
  return wrap;
}

function sceneCard(scene, i, redraw, retime) {
  const move = (step) => { const j = i + step; if (j < 0 || j >= board.scenes.length) return; [board.scenes[i], board.scenes[j]] = [board.scenes[j], board.scenes[i]]; redraw(); };
  const visuals = library.filter((m) => m.kind !== "audio");
  const sounds = library.filter((m) => m.kind === "audio");
  const media = visuals.find((m) => m.name === scene.media);
  const effects = new Set(scene.effects ?? []);
  const effect = (name, on) => { if (on) effects.add(name); else effects.delete(name); scene.effects = [...effects]; };
  // chỉ cập nhật timeline: vẽ lại cả trang sẽ làm mất con trỏ khi bạn bấm sang ô khác
  const voice = h("textarea", { rows: "3", onchange: () => { scene.voice = voice.value; retime(); } });
  voice.value = scene.voice || "";
  return h("article", { class: "scene panel", id: `scene-${i}` },
    h("div", { class: "row between" }, h("strong", {}, `Cảnh ${i + 1} · ${scene.role || ""}`),
      h("div", { class: "row" },
        h("button", { class: "btn", onclick: () => move(-1) }, "↑"),
        h("button", { class: "btn", onclick: () => move(1) }, "↓"),
        h("button", { class: "btn", onclick: () => { board.scenes.splice(i + 1, 0, { ...scene }); redraw(); } }, "Nhân đôi"),
        h("button", { class: "btn danger", onclick: () => { if (board.scenes.length > 1) { board.scenes.splice(i, 1); redraw(); } } }, "Xóa"))),
    h("div", { class: "scene-grid" },
      h("div", {},
        media && media.kind === "photo" ? boxPicker(media.name, redraw) : media ? h("video", { src: rawUrl(media.name), muted: true, controls: true, preload: "metadata", class: "boxpick" }) : h("p", { class: "hint" }, "Không có ảnh: nền chuyển động"),
        media?.kind === "photo" && board.boxes?.[media.name] ? h("button", { class: "btn", onclick: () => { delete board.boxes[media.name]; redraw(); } }, "Bỏ khoanh") : h("span")),
      h("div", {},
        field("Chữ trên hình", input(scene.title, (v) => { scene.title = v; })),
        field("Lời đọc", voice),
        h("div", { class: "row wrap" },
          field("Ảnh / clip", select([["", "(không)"], ...visuals.map((m) => [m.name, m.name.slice(-28)])], scene.media, (v) => { scene.media = v || undefined; redraw(); })),
          field("Bố cục", select(LAYOUTS, scene.layout, (v) => { scene.layout = v || undefined; })),
          field("Máy quay", select(MOTIONS, scene.motion, (v) => { scene.motion = v || undefined; })),
          field("Chuyển cảnh", select(TRANSITIONS, scene.transition, (v) => { scene.transition = v || undefined; })),
          field("Giây (0 = tự)", input(scene.duration || 0, (v) => { scene.duration = Number(v) || undefined; retime(); }, { type: "number", min: "0", max: "30", step: "0.5" }))),
        h("div", { class: "row wrap" },
          field("Nhãn", input(scene.label, (v) => { scene.label = v; })),
          field("Giá / ưu đãi", input(scene.price, (v) => { scene.price = v; })),
          field("Nút kêu gọi", input(scene.cta, (v) => { scene.cta = v; }))),
        h("div", { class: "row wrap" },
          check("Tách người (chữ nằm sau)", scene.cutout, (v) => { scene.cutout = v; }),
          check("Tuyết", effects.has("snow"), (v) => effect("snow", v)),
          check("Lấp lánh", effects.has("sparkle"), (v) => effect("sparkle", v)),
          check("Pháo giấy", effects.has("confetti"), (v) => effect("confetti", v)),
          check("Rung máy", effects.has("shake"), (v) => effect("shake", v))),
        h("div", { class: "row wrap" },
          field("Giọng đọc", select([["", "Giọng máy"], ...sounds.map((m) => [m.name, m.name.slice(-28)])], scene.voice_file, (v) => { scene.voice_file = v || undefined; redraw(); })),
          recorder(scene, redraw),
          scene.voice_file ? h("audio", { controls: true, src: rawUrl(scene.voice_file) }) : h("span")))));
}

function buildEditor(nameInput) {
  const root = h("div", { class: "studio-editor" });
  const result = h("div", { class: "studio-result" });
  const status = h("span", { class: "hint" });
  const render = (preview) => {
    const used = [...new Set(board.scenes.map((s) => s.media).filter(Boolean))];
    submit(nameInput.value, { text: briefText || nameInput.value, media: used, storyboard: board, preview }, status, (job) => showResult(job, result));
  };
  const draw = () => {
    if (!board) { root.replaceChildren(h("p", { class: "empty" }, "Chưa có phân cảnh. Điền brief ở trên rồi bấm “Lập phân cảnh”, hoặc mở một phân cảnh cũ.")); return; }
    const timeline = h("div", { class: "timeline" });
    const summary = h("p", { class: "hint" });
    const retime = () => {
      summary.textContent = `${board.scenes.length} cảnh · khoảng ${Math.round(board.scenes.reduce((a, s) => a + estimate(s), 0))} giây`;
      timeline.replaceChildren(...board.scenes.map((s, i) => h("button", { class: `tl r${i % 4}`, style: `flex:${estimate(s)} 1 0`, title: s.voice || "", onclick: () => document.getElementById(`scene-${i}`)?.scrollIntoView({ behavior: "smooth", block: "start" }) }, `${i + 1}. ${s.title || s.role || ""}`)));
    };
    retime();
    const sounds = library.filter((m) => m.kind === "audio");
    root.replaceChildren(
      h("div", { class: "panel" },
        h("div", { class: "row wrap" },
          field("Mẫu", select(TEMPLATES.slice(1), board.template, (v) => { board.template = v; })),
          field("Khung", select(ASPECTS, board.aspect, (v) => { board.aspect = v; })),
          field("Nhạc nền", select([["auto", "Tự sinh theo mẫu"], ["none", "Không nhạc"], ...sounds.map((m) => [m.name, m.name.slice(-28)])], board.music || "auto", (v) => { board.music = v; })),
          field("Thương hiệu", input(board.brand, (v) => { board.brand = v; })),
          check("Tiếng động", board.sfx !== false, (v) => { board.sfx = v; }),
          check("Phụ đề", board.subtitles !== false, (v) => { board.subtitles = v; })),
        summary,
        timeline,
        h("div", { class: "row wrap" },
          h("button", { class: "btn", onclick: () => render(true) }, "▶ Xem trước (nhanh)"),
          h("button", { class: "btn primary", onclick: () => render(false) }, "⚡ Dựng bản cuối"),
          h("button", { class: "btn", onclick: () => { board.scenes.push({ role: "extra", title: "TIÊU ĐỀ MỚI", voice: "" }); draw(); } }, "+ Thêm cảnh"),
          status),
        result),
      ...board.scenes.map((s, i) => sceneCard(s, i, draw, retime)));
  };
  return { el: root, draw };
}

function build() {
  const name = h("input", { type: "text", class: "job-name", placeholder: "Tên video (đặt tên thư mục lưu)" });
  const brief = h("textarea", { rows: "9" });
  brief.value = BRIEF;
  let template = "";
  let aspect = "9:16";
  let seed = 1;
  const status = h("span", { class: "hint" });
  const editor = buildEditor(name);
  const old = h("select", { onchange: async () => {
    if (!old.value) return;
    const [pid, title] = old.value.split("|");
    try { name.value = title; await loadBoard({ pid: Number(pid) }, editor); } catch (e) { toast(e.message, "err"); }
  } }, h("option", { value: "" }, "Mở phân cảnh đã có…"));
  const refreshOld = async () => {
    const [arts, procs] = await Promise.all([api("/v1/artifacts?limit=200"), api("/v1/processes")]);
    const byId = new Map(procs.map((p) => [p.process_id, p]));
    old.replaceChildren(h("option", { value: "" }, "Mở phân cảnh đã có…"), ...arts.filter((a) => a.type === "storyboard" && byId.has(a.process_id)).map((a) => { const p = byId.get(a.process_id); return h("option", { value: `${p.pid}|${p.name}` }, `${p.pid} · ${p.name}`); }));
  };
  const plan = (only) => {
    const text = brief.value.split("\n").filter((l) => !/^-\s*[^:]+:\s*$/.test(l)).join("\n").trim();
    if (!text) { toast("Hãy điền ít nhất chủ đề hoặc sản phẩm", "err"); return; }
    const spec = { text, media: pickedMedia(), aspect, plan_only: only, seed };
    if (template) spec.template = template;
    submit(name.value, spec, status, async (job) => {
      await loadBoard(job, editor);
      await refreshOld();
      if (!only) await showResult(job, editor.el.querySelector(".studio-result"));
      setPickedMedia([]);
      status.textContent = only ? "Đã lập phân cảnh — sửa bên dưới rồi dựng." : "Xong.";
    });
  };
  editor.draw();
  refreshOld().catch(() => {});
  window.addEventListener("media-changed", async () => {
    library = await api("/v1/media").catch(() => library);
    if (board) editor.draw();
  });
  return h("div", {},
    ...intro("Studio", "Nhập nội dung, thêm ảnh/clip, PAOS chia cảnh, bạn sửa rồi dựng. Chạy hoàn toàn trên máy, không tốn phí."),
    h("div", { class: "panel" },
      name,
      h("p", { class: "hint" }, "Điền những dòng bạn có (dòng để trống được bỏ qua), hoặc viết tự do."),
      brief,
      h("div", { class: "row wrap" },
        field("Mẫu video", select(TEMPLATES, "", (v) => { template = v; })),
        field("Khung hình", select(ASPECTS, "9:16", (v) => { aspect = v; }))),
      mediaPicker(),
      h("div", { class: "row wrap" },
        h("button", { class: "btn primary", onclick: () => plan(true) }, "① Lập phân cảnh"),
        h("button", { class: "btn", onclick: () => plan(false) }, "⚡ Dựng luôn"),
        h("button", { class: "btn", onclick: () => { seed += 1; plan(true); } }, "🎲 Lời khác"),
        old, status)),
    editor.el);
}

export async function render(root) {
  library = await api("/v1/media");
  page ??= build();
  root.replaceChildren(page);
}
