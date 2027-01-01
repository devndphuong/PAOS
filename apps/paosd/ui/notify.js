// Chuông thông báo: gom mọi kênh của bạn, bấm để mở đúng chỗ, tự xóa sau số ngày bạn chọn (ADR-0076).
import { useBrand } from "./brands.js";
import { api, brandNow, h, postJson, toast } from "./lib.js";

const KEEP = { 1: "sau 1 ngày", 3: "sau 3 ngày", 7: "sau 7 ngày", 30: "sau 30 ngày", 0: "không tự xóa" };
const EVERY = 10000;
const when = (iso) => new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });
let seen = null; // mã đã thấy ở trang này; null là lần đầu, không bật lại thông báo cũ
let panel = null, button = null, data = { items: [], unread: 0, keep_days: 7 };

async function open(note) {
  await postJson(`/v1/notifications/${note.notification_id}/read`).catch(() => {});
  hide();
  if (note.link) location.hash = note.link;
  if (note.brand_id !== brandNow()) useBrand(note.brand_id); else pull();
}

const hide = () => { panel.hidden = true; button.setAttribute("aria-expanded", "false"); };
const run = (work) => async () => { try { await work(); } catch (e) { toast(e.message, "err"); } await pull(); };

function item(note) {
  return h("li", { class: `note-item ${note.kind} ${note.read_at ? "" : "fresh"}` },
    h("button", { class: "note-open", onclick: () => open(note) }, h("b", {}, note.title), h("span", {}, note.body), h("small", {}, `${note.channel} · ${when(note.created_at)}`)),
    h("button", { class: "btn", title: "Xóa thông báo này", "aria-label": `Xóa thông báo ${note.title}`, onclick: run(() => api(`/v1/notifications/${note.notification_id}`, { method: "DELETE" })) }, "✕"));
}

function draw() {
  button.replaceChildren("🔔 Thông báo", data.unread ? h("span", { class: "badge" }, data.unread > 99 ? "99+" : data.unread) : "");
  if (panel.hidden || panel.contains(document.activeElement) && document.activeElement.tagName === "SELECT") return;
  const keep = h("select", { "aria-label": "Tự xóa thông báo" }, ...Object.entries(KEEP).map(([d, text]) => h("option", { value: d, selected: Number(d) === data.keep_days }, text)));
  keep.addEventListener("change", run(async () => { const days = Number(keep.value); keep.blur(); await api("/v1/notifications/keep", { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ days }) }); toast(`Tự xóa thông báo: ${KEEP[days]}`); }));
  panel.replaceChildren(h("div", { class: "row between" }, h("b", {}, "Thông báo"), h("button", { class: "btn", onclick: hide }, "Đóng")),
    h("div", { class: "row wrap" }, h("label", { class: "row" }, h("span", {}, "Tự xóa"), keep),
      data.unread ? h("button", { class: "btn", onclick: run(() => postJson("/v1/notifications/read")) }, "Đã đọc hết") : "",
      data.items.length ? h("button", { class: "btn danger", onclick: run(() => api("/v1/notifications", { method: "DELETE" })) }, "Xóa hết") : ""),
    data.items.length ? h("ul", { class: "note-list" }, ...data.items.map(item)) : h("p", { class: "empty" }, "Chưa có thông báo nào."));
}

/** Thông báo mới thì hiện một ô nhỏ bấm được, ở bất kỳ màn nào. */
function pop(note) {
  const el = h("button", { class: `toast note-pop ${note.kind === "problem" ? "err" : "ok"}`, onclick: () => { el.remove(); open(note); } }, h("b", {}, note.title), h("span", {}, note.body));
  document.body.append(el);
  setTimeout(() => el.remove(), 8000);
}

async function pull() {
  try {
    data = await api("/v1/notifications");
    const fresh = seen ? data.items.filter((n) => !n.read_at && !seen.has(n.notification_id)) : [];
    seen = new Set(data.items.map((n) => n.notification_id));
    fresh.slice(0, 1).forEach(pop);
    draw();
  } catch { /* mất kết nối đã có dòng trạng thái báo */ }
}

export function mountBell(box) {
  panel = h("section", { class: "note-panel", hidden: true, "aria-label": "Thông báo" });
  button = h("button", { class: "bell", "aria-expanded": "false", onclick: () => { if (panel.hidden) { panel.hidden = false; button.setAttribute("aria-expanded", "true"); pull(); } else hide(); } });
  box.replaceChildren(button); document.body.append(panel);
  addEventListener("keydown", (e) => { if (e.key === "Escape" && !panel.hidden) { hide(); button.focus(); } });
  draw(); pull(); setInterval(pull, EVERY);
}
