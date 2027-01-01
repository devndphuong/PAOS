// Việc đã giao cho AI Manager: đã nhận chưa, tới đâu, dừng, sửa, xóa, xem chi tiết (ADR-0076).
import { api, erase, h, pill, postJson, toast } from "./lib.js";

const when = (iso) => (iso ? new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" }) : "—");
const LOG = { CREATED: "Đã nhận việc", QUEUED: "Xếp hàng", PLANNING: "Chuẩn bị", RUNNING: "Bắt đầu chạy", WAITING: "Chờ bạn duyệt", PAUSED: "Tạm dừng", SUCCEEDED: "Xong", FAILED: "Lỗi", FAILED_FINAL: "Lỗi, không thử lại", CANCELLED: "Đã dừng", COMPENSATING: "Đang dừng lại" };
const COLOR = { PLANNED: "info", PRODUCING: "RUNNING", READY: "warn", APPROVED: "ok", SCHEDULED: "ok", PUBLISHING: "RUNNING", PUBLISHED: "ok", NEEDS_ATTENTION: "bad", CANCELLED: "off" };
const POST = { WAITING: "chờ tới giờ", SENDING: "đang gửi", CHECKING: "đang kiểm bài", SCHEDULED: "nền tảng đã giữ giờ", HANDED: "chờ bạn đăng trong TikTok", PUBLISHED: "đã lên", FAILED: "chưa đăng được", UNSURE: "cần bạn mở xem", CANCELLED: "đã hủy" };

const DONE = new Set(["READY", "APPROVED", "SCHEDULED", "PUBLISHING", "PUBLISHED"]);

const track = (steps) => (steps.length ? h("ol", { class: "track" }, ...steps.map((s) => h("li", { class: s.state }, s.name))) : "");

function buttons(m, { refresh, edit, open }) {
  const act = (action, ask) => async () => {
    if (ask && !confirm(ask)) return;
    try { await postJson(`/v1/manager/work/${m.message_id}/${action}`); toast(action === "stop" ? "Đã dừng" : "Chạy tiếp"); await refresh(); } catch (e) { toast(e.message, "err"); }
  };
  const { can } = m.stage, alive = m.videos.filter((v) => v.state !== "CANCELLED").length;
  const ready = m.videos.filter((v) => v.state === "READY" || v.state === "APPROVED");
  return h("div", { class: "row wrap" },
    ready.length && !open ? h("a", { class: "btn primary", href: ready.length === 1 ? `#result/${ready[0].content_id}` : `#manager/${m.message_id}` }, ready.length === 1 ? "Xem và đăng video" : `Xem và đăng ${ready.length} video`) : "",
    open ? "" : h("a", { class: "btn", href: `#manager/${m.message_id}` }, "Xem chi tiết"),
    can.stop ? h("button", { class: "btn", onclick: act("stop", alive ? "Dừng việc này? Video đã dựng xong vẫn còn, video đang dựng dở sẽ dựng lại từ đầu khi bạn chạy tiếp." : "Dừng việc này?") }, "Dừng") : "",
    can.resume ? h("button", { class: "btn primary", onclick: act("resume") }, "Chạy tiếp") : "",
    h("button", { class: "btn", onclick: () => edit(m) }, can.replace ? "Sửa và giao lại" : "Giao việc tương tự"),
    h("button", { class: "btn danger", onclick: () => erase(`/v1/manager/${m.message_id}`, `Xóa việc "${m.request.slice(0, 80)}"${m.videos.length ? ` cùng kế hoạch và ${m.videos.length} video của nó? Video đã gắn với mạng xã hội được giữ lại.` : "?"}`, async () => { if (open) location.hash = "manager"; await refresh(); }) }, "Xóa"));
}

const brief = (text) => (text.length > 140 ? `${text.slice(0, 140).trimEnd()}…` : text);

function head(m, full = false) {
  const failed = m.stage.color === "bad" && m.error;
  return [h("div", { class: "row between" }, h("b", { class: "ask", style: "white-space:pre-line" }, full ? m.request : brief(m.request)), pill(m.stage.text, m.stage.color)),
    h("div", { class: "hint tight" }, `Giao lúc ${when(m.created_at)}`), track(m.stage.steps),
    failed ? h("p", { class: "bad" }, `Lý do: ${m.error}`) : "",
    m.stage.steps.length ? "" : h("p", { style: "white-space:pre-wrap" }, m.reply)];
}

/** Khung "Việc đã giao": năm việc mới nhất, việc cũ hơn gập lại. */
export function workPanel(messages, tools) {
  if (!messages.length) return "";
  const card = (m) => h("div", { class: "where" }, ...head(m), buttons(m, tools));
  const old = messages.slice(5);
  return h("div", { class: "panel" }, h("h3", {}, "Việc đã giao"), ...messages.slice(0, 5).map(card),
    old.length ? h("details", {}, h("summary", {}, `Cũ hơn (${old.length})`), ...old.map(card)) : "");
}

export async function detailPanel(id, tools) {
  const m = await api(`/v1/manager/work/${id}`).catch(() => null);
  const back = h("a", { class: "btn", href: "#manager" }, "Đóng chi tiết");
  if (!m) return h("div", { class: "panel" }, h("p", {}, "Việc này đã bị xóa, hoặc thuộc kênh khác."), back);
  const video = (v) => h("div", { class: "where" }, h("div", { class: "row between" }, h("b", {}, v.title), pill(v.state === "PRODUCING" ? `${v.label} ${v.progress}%` : v.label, COLOR[v.state])),
    h("div", { class: "hint tight" }, `Dự kiến ${when(v.planned_at)}`), v.error ? h("p", { class: "bad" }, v.error) : "",
    ...v.posts.map((p) => h("div", {}, `${p.place}: ${POST[p.state]}`, p.url ? [" ", h("a", { href: p.url, target: "_blank", rel: "noopener" }, "mở bài")] : "", p.error ? ` (${p.error})` : "")),
    h("div", { class: "row wrap" }, DONE.has(v.state) ? h("a", { class: "btn primary", href: `#result/${v.content_id}` }, v.state === "READY" ? "Xem, duyệt và đăng" : "Xem video và bài đăng") : "",
      h("button", { class: "btn danger", onclick: () => erase(`/v1/contents/${v.content_id}`, `Xóa video "${v.title}"?`, tools.refresh) }, "Xóa video")));
  return h("div", { class: "panel" }, h("div", { class: "row between" }, h("h3", { class: "tight" }, "Chi tiết việc"), back), ...head(m, true),
    m.expires_at ? h("p", { class: "hint" }, `Kế hoạch chờ bạn duyệt tới ${when(m.expires_at)}, quá giờ thì coi như từ chối.`) : "",
    buttons(m, { ...tools, open: true }),
    m.videos.length ? [h("h3", {}, `Video (${m.videos.length})`), ...m.videos.map(video)] : "",
    m.plan ? h("details", { open: !m.videos.length }, h("summary", {}, "Kế hoạch"), h("p", { style: "white-space:pre-wrap" }, m.plan)) : "",
    m.sources ? h("details", {}, h("summary", {}, "Tư liệu bạn đã đưa"), h("p", { style: "white-space:pre-wrap" }, m.sources)) : "",
    m.log.length ? h("details", {}, h("summary", {}, "Nhật ký"), h("ul", {}, ...m.log.map((x) => h("li", {}, `${when(x.at)}: ${LOG[x.state] ?? x.state}`)))) : "");
}
