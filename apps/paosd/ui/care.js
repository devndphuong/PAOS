// Lịch chạy, sao lưu và thùng rác (ADR-0061, ADR-0062).
import { erase, api, bytes, h, pill, postJson, table, toast } from "./lib.js";

const when = (iso) => (iso ? new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" }) : "—");
const STATE = { ACTIVE: ["đang chờ", "ok"], PAUSED: ["tạm dừng", "warn"], DONE: ["đã xong", "info"] };
const RUN = { STARTED: "đã tạo việc", CLAIMED: "đang tạo việc", MISSED: "bỏ lỡ vì máy tắt", FAILED: "không tạo được việc" };
const KIND = { process: "Việc", artifact: "Sản phẩm", media: "Ảnh, clip, nhạc", project: "Dự án", character: "Nhân vật", flow: "Quy trình" };
const REPEAT = { once: "Một lần", daily: "Hằng ngày", weekly: "Hằng tuần" };

/** Ô chọn giờ hẹn. `read()` trả null khi người dùng muốn chạy ngay. */
export function whenPicker() {
  const at = h("input", { type: "datetime-local", "aria-label": "Giờ hẹn" });
  const repeat = h("select", { "aria-label": "Lặp lại" }, ...Object.entries(REPEAT).map(([k, v]) => h("option", { value: k }, v)));
  const box = h("div", { class: "row wrap" }, h("span", { class: "hint" }, "Hẹn giờ (để trống là chạy ngay):"), at, repeat);
  return {
    box,
    clear: () => { at.value = ""; repeat.value = "once"; },
    read: () => {
      if (!at.value) return null;
      const d = new Date(at.value);
      const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (repeat.value === "once") return { run_at: d.toISOString(), timezone };
      const day = repeat.value === "weekly" ? d.getDay() : "*";
      return { cron: `${d.getMinutes()} ${d.getHours()} * * ${day}`, timezone };
    },
  };
}

export async function schedulePanel(refresh) {
  const list = (await api("/v1/schedules"));
  if (!list.length) return null;
  const run = (path, options) => async () => {
    try { await api(`/v1/schedules/${path}`, options); refresh(); } catch (e) { toast(e.message, "err"); }
  };
  const post = { method: "POST" };
  return h("div", { class: "panel", style: "margin-bottom:16px" }, h("h3", {}, "Lịch chạy"), table(["Tên", "Trạng thái", "Lần tới", "Lần gần nhất", ""], list.map((s) => {
    const last = s.runs[0];
    return h("tr", {}, h("td", {}, s.name), h("td", {}, pill(...STATE[s.state])), h("td", {}, when(s.next_run_at), s.cron ? " (lặp lại)" : ""),
      h("td", { title: last?.detail ?? "" }, last ? `${when(last.due_at)}: ${RUN[last.state]}` : "—"),
      h("td", {}, h("div", { class: "row actions" },
        s.state === "ACTIVE" && h("button", { class: "btn", onclick: run(`${s.schedule_id}/pause`, post) }, "Tạm dừng"),
        s.state === "PAUSED" && h("button", { class: "btn", onclick: run(`${s.schedule_id}/resume`, post) }, "Bật lại"),
        h("button", { class: "btn danger", onclick: () => erase(`/v1/schedules/${s.schedule_id}`, `Xóa lịch "${s.name}"? Việc mà lịch đã tạo thì vẫn còn.`, refresh) }, "Xóa"))));
  })));
}

export async function carePanels(refresh) {
  const [backups, trash] = await Promise.all([api("/v1/backups"), api("/v1/trash")]);
  const make = async () => {
    try { await postJson("/v1/backups"); toast("Đã sao lưu"); refresh(); } catch (e) { toast(e.message, "err"); }
  };
  const back = (item) => async () => {
    try { await postJson(`/v1/trash/${item.id}/restore`); toast("Đã khôi phục"); refresh(); } catch (e) { toast(e.message, "err"); }
  };
  const latest = backups[0];
  return [
    h("div", { class: "panel" }, h("h3", {}, "Sao lưu ", latest ? pill("có bản sao", "ok") : pill("chưa có", "warn")),
      h("p", { class: "hint" }, "PAOS tự sao lưu mỗi ngày và giữ 14 bản: cơ sở dữ liệu, dự án, nhân vật, quy trình. Video và ảnh không nằm trong bản sao vì quá nặng. Chữ của thứ bạn đã xóa còn nằm trong các bản cũ cho tới khi chúng hết hạn."),
      latest ? h("div", { class: "where" }, h("b", {}, `${backups.length} bản, mới nhất: `), h("code", {}, latest.path), ` ${bytes(latest.bytes)}`) : null,
      h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "btn", onclick: make }, "Sao lưu ngay"),
        h("span", { class: "hint" }, "Khôi phục: tắt PAOS rồi chạy paosctl backup restore <tên bản>"))),
    trash.length ? h("div", { class: "panel" }, h("h3", {}, "Thùng rác cũ"),
      h("p", { class: "hint" }, "Thứ đã xóa trước khi PAOS chuyển sang xóa hẳn. Từ nay bấm xóa là mất ngay, không vào đây nữa."),
      h("button", { class: "btn danger", style: "margin-bottom:12px", onclick: () => erase("/v1/trash", `Xóa hẳn ${trash.length} mục trong thùng rác?`, refresh) }, "Xóa hết thùng rác"),
      table(["Loại", "Tên", "Xóa lúc", ""], trash.slice(0, 50).map((t) => h("tr", {}, h("td", {}, KIND[t.kind] ?? t.kind), h("td", {}, t.label), h("td", {}, when(t.at)),
        h("td", {}, h("button", { class: "btn", onclick: back(t) }, "Khôi phục")))))) : "",
  ];
}

const LEVEL = { ok: ["ổn", "ok"], warn: ["cần xem", "warn"], bad: ["cần sửa", "bad"] };

export async function healthPanel() {
  const report = await api("/v1/checkup");
  const rows = report.items.map((i) => h("div", { class: "where" }, pill(...LEVEL[i.level]), " ", h("b", {}, `${i.name}: `), i.text, i.fix ? `. ${i.fix}.` : ""));
  return h("div", { class: "panel" }, h("h3", {}, "Sức khỏe hệ thống ", pill(...LEVEL[report.level])), ...rows);
}

/** Việc đang chờ người dùng quyết định. null khi không có gì chờ. */
export async function approvalPanel(refresh) {
  const list = await api("/v1/approvals");
  if (!list.length) return null;
  const decide = (a, approved) => async () => {
    const note = approved ? "" : prompt(`Vì sao từ chối "${a.title}"? (có thể để trống)`);
    if (note === null) return;
    try {
      await api(`/v1/approvals/${a.approval_id}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ approved, note }) });
      toast(approved ? "Đã duyệt, việc chạy tiếp" : "Đã từ chối"); refresh();
    } catch (e) { toast(e.message, "err"); }
  };
  const show = (v) => (typeof v === "string" ? v : JSON.stringify(v));
  return h("div", { class: "panel", style: "margin-bottom:16px" }, h("h3", {}, "Chờ bạn duyệt"), ...list.map((a) => h("div", { class: "where" },
    h("b", {}, a.title), h("div", { class: "hint" }, `Việc ${a.pid} ${a.job}. Quá ${when(a.expires_at)} mà chưa trả lời thì coi là từ chối.`),
    ...Object.entries(a.detail).map(([k, v]) => h("p", { style: "white-space:pre-wrap" }, h("b", {}, `${k}: `), show(v))),
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: decide(a, true) }, "Duyệt"), h("button", { class: "btn danger", onclick: decide(a, false) }, "Từ chối")))));
}

export async function autostartPanel(refresh) {
  const s = await api("/v1/autostart");
  if (!s.supported) return null;
  const good = s.on && !s.stale;
  const turn = async () => {
    try { await api("/v1/autostart", { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ on: !good }) }); refresh(); } catch (e) { toast(e.message, "err"); }
  };
  return h("div", { class: "panel" }, h("h3", {}, "Tự bật cùng Windows ", good ? pill("đang bật", "ok") : pill(s.stale ? "trỏ sai chỗ" : "đang tắt", "warn")),
    h("p", { class: "hint" }, "Lịch chạy và sao lưu chỉ làm việc khi PAOS đang bật. Bật mục này thì PAOS tự chạy ngầm mỗi khi bạn đăng nhập Windows."),
    h("button", { class: "btn", onclick: turn }, good ? "Tắt" : "Bật"));
}
