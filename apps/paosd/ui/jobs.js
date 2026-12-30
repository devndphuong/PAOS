// Thao tác trên một việc: xem chi tiết, đổi tên, xóa (thư mục trên đĩa đổi theo), ADR-0041.
import { api, h, toast, bytes, postJson } from "./lib.js";

const json = (method, body) => ({ method, headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

export async function renameJob(p, refresh) {
  const name = prompt("Tên mới cho việc này (thư mục trên máy đổi theo):", p.name);
  if (!name || !name.trim() || name.trim() === p.name) return;
  try { await api(`/v1/processes/${p.pid}`, json("PATCH", { name: name.trim() })); toast("Đã đổi tên"); refresh(); }
  catch (e) { toast(e.message, "err"); }
}

export async function deleteJob(p, refresh) {
  if (!confirm(`Xóa việc "${p.name}" (PID ${p.pid})?\n\nVideo, ảnh, âm thanh, kịch bản của việc này vào Thùng rác, lấy lại được trong 30 ngày ở màn Cài đặt.`)) return;
  try { await api(`/v1/processes/${p.pid}`, { method: "DELETE" }); toast("Đã chuyển vào thùng rác"); refresh(); }
  catch (e) { toast(e.message, "err"); }
}

export async function showJob(pid, onReuse) {
  let d;
  try { d = await api(`/v1/processes/${pid}/detail`); } catch (e) { toast(e.message, "err"); return; }
  const dialog = h("dialog", { class: "job-dialog" });
  const close = () => { dialog.close(); dialog.remove(); };
  const rows = d.files.map((f) => h("tr", {},
    h("td", {}, f.type),
    h("td", {}, h("a", { class: "why", href: `/v1/artifacts/${f.artifact_id}/raw`, target: "_blank" }, f.path.split(/[\\/]/).pop())),
    h("td", { class: "num" }, f.bytes == null ? "—" : bytes(f.bytes))));
  dialog.append(
    h("div", { class: "row between" }, h("h3", { class: "tight" }, `PID ${d.pid} · ${d.name}`), h("button", { class: "btn", onclick: close }, "Đóng")),
    h("p", {}, h("span", { class: `pill ${d.state}` }, d.state)),
    d.error ? h("div", { class: "note warn" }, `Lỗi: ${d.error.message ?? d.error.code ?? JSON.stringify(d.error)}`) : h("span"),
    h("h4", {}, "Nội dung bạn đã nhập"), h("pre", { class: "doc" }, d.text || "(trống)"),
    d.media.length ? h("p", { class: "hint" }, `Ảnh/clip: ${d.media.join(", ")}`) : h("span"),
    h("h4", {}, "Thư mục trên máy"), h("code", {}, d.folder || "(chưa có file nào)"),
    h("table", {}, ...rows),
    h("div", { class: "row" },
      d.folder && d.files.length ? h("button", { class: "btn", onclick: () => postJson("/v1/open-folder", { target: "artifacts", artifact_id: d.files[d.files.length - 1].artifact_id }).catch((e) => toast(e.message, "err")) }, "📂 Mở thư mục") : h("span"),
      d.toon ? h("a", { class: "btn primary", href: `#toon/${d.toon}`, onclick: close }, "🎭 Mở trong Hoạt hình kể chuyện")
        : h("button", { class: "btn primary", onclick: () => { close(); onReuse(d); } }, "↻ Sửa & chạy lại")));
  document.body.append(dialog);
  dialog.showModal();
}
