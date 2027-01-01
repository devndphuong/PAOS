// Màn 1 — Processes (doc 10 §8): bảng như Task Manager, làm mới liên tục.
import { approvalPanel, schedulePanel, whenPicker } from "./care.js";
import { postJson, api, h, empty, fmtDuration, money, whyNumber, kv, intro, table } from "./lib.js";
import { mediaPicker, pickedMedia, setPickedMedia } from "./media.js";
import { showJob, renameJob, deleteJob } from "./jobs.js";

const ACTIVE = new Set(["CREATED", "PLANNING", "QUEUED", "RUNNING", "WAITING", "PAUSED", "COMPENSATING"]);

async function costCell(p) {
  try {
    const cost = await api(`/v1/processes/${p.pid}/cost`);
    return whyNumber(money(cost.total, cost.currency), `Chi phí của PID ${p.pid}`, async () => {
      if (cost.entries.length === 0) return h("p", {}, "Chưa có dòng chi phí nào — Process chưa gọi provider tính phí.");
      return h("table", {}, h("tr", {}, ...["Provider", "Capability", "Số lượng", "Thành tiền", "Loại"].map((t) => h("th", {}, t))),
        ...cost.entries.map((e) => h("tr", {},
          h("td", {}, e.provider_id ?? "—"), h("td", {}, e.capability ?? "—"),
          h("td", { class: "num" }, e.qty == null ? "—" : `${e.qty} ${e.unit ?? ""}`),
          h("td", { class: "num" }, money(e.amount, e.currency)),
          h("td", {}, e.estimated ? "ước lượng" : "thực tế"))));
    });
  } catch { return "—"; }
}

const KINDS = {
  video: { label: "Tạo video", hint: "Nhập chủ đề/ý tưởng; PAOS chia cảnh và dựng video dọc có chữ động, giọng đọc, nhạc. Muốn sửa từng cảnh, xem trước, chọn mẫu: dùng màn “Studio video”.", spec: (t) => (pickedMedia().length ? { text: t, media: pickedMedia() } : { text: t }), ref: null, intent: "video.create" },
  summarize: { label: "Tóm tắt văn bản", hint: "Dán một đoạn văn bản; PAOS tóm tắt bằng provider local.", spec: (t) => ({ text: t }), ref: "agent:summarize.agent@1", intent: "summarize" },
  research: { label: "Nghiên cứu chủ đề", hint: "Nhập chủ đề. Cần cài plugin paos_research (màn Hệ thống). Hỏi tri thức đã có trước, chỉ tìm mới khi chưa biết.", spec: (t) => ({ topic: t }), ref: null, intent: "research.topic" },
};

// Dựng MỘT lần rồi dùng lại: làm mới 2s không được xóa chữ người dùng đang gõ dở.
let launcherBox = null;
let launcherCtx = null;
let reuse = () => {}; // "Sửa & chạy lại": nạp nội dung việc cũ vào khung giao việc

function launcher(ctx) {
  launcherCtx = ctx;
  if (launcherBox) return launcherBox;
  const kind = h("select", {}, ...Object.entries(KINDS).map(([k, v]) => h("option", { value: k }, v.label)));
  const text = h("textarea", { placeholder: "Nội dung / chủ đề…" });
  const hint = h("p", { class: "hint" }, KINDS.video.hint);
  const msg = h("span", { class: "hint" });
  const title = h("input", { type: "text", class: "job-name", maxlength: "120", placeholder: "Tên việc (đặt tên thư mục lưu kết quả)" });
  reuse = (d) => {
    title.value = d.name; text.value = d.text; kind.value = "video"; picker.hidden = false;
    setPickedMedia(d.media); msg.textContent = "Sửa lại rồi bấm Giao việc.";
    launcherBox.scrollIntoView({ behavior: "smooth" });
  };
  const picker = mediaPicker();
  const timing = whenPicker();
  kind.addEventListener("change", () => { hint.textContent = KINDS[kind.value].hint; picker.hidden = kind.value !== "video"; });
  const go = async () => {
    const k = KINDS[kind.value];
    if (!title.value.trim()) { msg.textContent = "Hãy điền tên việc."; title.focus(); return; }
    if (!text.value.trim()) { msg.textContent = "Hãy nhập nội dung."; return; }
    try {
      const body = { intent: k.intent, spec: k.spec(text.value.trim()), name: title.value.trim() };
      if (k.ref) body.workflow_ref = k.ref;
      const later = timing.read();
      if (later) {
        await postJson("/v1/schedules", { ...body, ...later });
        msg.textContent = "Đã đặt lịch, xem ở khung Lịch chạy."; text.value = ""; title.value = ""; timing.clear(); setPickedMedia([]); launcherCtx.refresh();
        return;
      }
      const out = await api("/v1/jobs", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      msg.textContent = `Đã giao việc, PID ${out.pid} — xem tiến độ ở bảng bên dưới, kết quả ở màn Sản phẩm.`; text.value = ""; title.value = ""; setPickedMedia([]); launcherCtx.refresh();
    } catch (e) { msg.textContent = `Không giao được: ${e.message}`; }
  };
  launcherBox = h("div", { class: "panel", style: "margin-bottom:16px" }, h("h3", {}, "Giao việc mới"),
    h("div", { class: "row" }, kind, h("button", { class: "btn primary", onclick: go }, "Giao việc"), msg), hint, title, text, picker, timing.box);
  return launcherBox;
}

let drawn = "";
const signature = (list) => list.map((p) => `${p.pid}:${p.state}:${p.progress}`).join("|");
// Đang có việc chạy thì vẽ lại (đồng hồ thời gian nhảy); đứng yên thì không đụng màn hình.
export async function changed() {
  const list = await api("/v1/processes");
  return list.some((p) => ACTIVE.has(p.state)) || signature(list) !== drawn;
}

let opened = ""; // mở từ thông báo: hiện chi tiết đúng một lần
export async function render(root, ctx) {
  if (ctx.arg !== opened) { opened = ctx.arg; if (opened) showJob(Number(opened), (d) => reuse(d)); }
  const processes = await api("/v1/processes");
  drawn = signature(processes);
  const box = h("div", {}, await approvalPanel(ctx.refresh), launcher(ctx), await schedulePanel(ctx.refresh));
  if (processes.length === 0) { root.replaceChildren(...intro("Công việc", "Mỗi việc bạn giao là một tiến trình (Process) như trong Task Manager."), box, empty("Chưa có việc nào — giao việc đầu tiên ở khung trên.")); return; }
  const pctOf = (p) => (p.state === "SUCCEEDED" ? 100 : Math.round(p.progress));
  const rows = await Promise.all(processes.map(async (p) => h("tr", {},
    h("td", { class: "num" }, p.pid),
    h("td", {}, p.name),
    h("td", {}, h("span", { class: `pill ${p.state}` }, p.state)),
    h("td", {}, whyNumber(`${pctOf(p)}%`, `Tiến độ của PID ${p.pid}`, async () => {
      const ex = await api(`/v1/processes/${p.pid}/explain`);
      const done = ex.trace.filter((e) => e.type.startsWith("task.") || e.type.startsWith("workflow.step"));
      return h("div", {}, h("p", {}, `Tiến độ ${pctOf(p)}% tính từ các bước đã hoàn tất. ${done.length} sự kiện bước/task đã ghi:`),
        h("ul", {}, ...done.map((e) => h("li", { class: "num" }, `${e.type} — ${JSON.stringify(e.payload.step_id ?? e.payload.task_id ?? "")}`))));
    })),
    h("td", {}, whyNumber(fmtDuration(p.started_at, p.ended_at), `Thời gian của PID ${p.pid}`, async () =>
      kv({ bat_dau: p.started_at, ket_thuc: p.ended_at, trang_thai: p.state, ma_loi: p.error_code }))),
    h("td", {}, await costCell(p)),
    h("td", {},
      h("a", { class: "why", href: `#projects/${p.pid}` }, p.state === "SUCCEEDED" ? "Xem kết quả" : "Sản phẩm"), " · ", h("a", { class: "why", href: `#explain/${p.pid}` }, "Giải thích"), " ",
      ACTIVE.has(p.state) && h("button", { class: "btn danger", onclick: async () => {
        if (!confirm(`Hủy Process PID ${p.pid}?`)) return;
        await api(`/v1/processes/${p.pid}/cancel`, { method: "POST" });
        ctx.refresh();
      } }, "Hủy"),
      h("div", { class: "row actions" },
        h("button", { class: "btn", onclick: () => showJob(p.pid, reuse) }, "Xem"),
        !ACTIVE.has(p.state) && h("button", { class: "btn", onclick: () => renameJob(p, ctx.refresh) }, "Sửa tên"),
        !ACTIVE.has(p.state) && h("button", { class: "btn danger", onclick: () => deleteJob(p, ctx.refresh) }, "Xóa"))))));
  root.replaceChildren(
    ...intro("Công việc", "Mỗi việc là một tiến trình (Process). Tự làm mới mỗi 2 giây. Bấm vào bất kỳ con số nào để xem vì sao. (Chưa có nút tạm dừng — BL-027.)"),
    box,
    table(["PID", "Tên", "Trạng thái", "Tiến độ", "Thời gian", "Chi phí", ""], rows));
}
export const refreshMs = 2000;
