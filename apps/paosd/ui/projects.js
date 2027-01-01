// Màn "Sản phẩm" (doc 10 §8): xem NỘI DUNG hoàn thiện (video, ảnh, âm thanh, văn bản, JSON),
// biết file nằm đâu trên máy, mở thư mục, tải về, so sánh bản gốc/bản sửa tay.
import { erase, intro, api, h, empty, postJson, toast, bytes, shortTime, pill } from "./lib.js";

const ICON = { video: "🎬", image: "🖼", voice: "🔊", audio: "🔊", script: "📝", plan: "🗂", subtitle: "💬", summary: "📄", research: "🔎" };
let selected = null; // giữ lựa chọn qua các lần vẽ lại

const base = (path) => path.split(/[\\/]/).pop();
const rawUrl = (id) => `/v1/artifacts/${id}/raw`;

function body(a, cur) {
  const mime = a.mime || "";
  if (mime.startsWith("video/")) return h("video", { controls: true, preload: "metadata", src: rawUrl(a.artifact_id), class: "media" });
  if (mime.startsWith("image/")) return h("img", { src: rawUrl(a.artifact_id), alt: a.path, class: "media" });
  if (mime.startsWith("audio/")) return h("audio", { controls: true, src: rawUrl(a.artifact_id), class: "media" });
  if (cur.binary) return empty("File nhị phân — dùng nút Tải về để mở bằng ứng dụng khác.");
  let text = cur.content;
  if (mime === "application/json") { try { text = JSON.stringify(JSON.parse(text), null, 2); } catch { /* giữ nguyên */ } }
  const parts = [];
  if (a.type === "video" && mime.startsWith("text/")) {
    parts.push(h("div", { class: "note warn" }, "Đây là bản MÔ TẢ video (giả lập), chưa phải file .mp4: lúc dựng, máy thiếu công cụ thật. Chạy `paosctl media status` để xem thiếu gì, rồi `paosctl media setup` để cài."));
  }
  parts.push(h("pre", { class: "doc" }, text || "(trống)"));
  return h("div", {}, ...parts);
}

let ctxRefresh = () => {};

function edit(a, cur, refresh) {
  const area = h("textarea", { rows: "16" }); area.value = cur.content;
  const dialog = h("dialog", { class: "job-dialog" });
  const close = () => { dialog.close(); dialog.remove(); };
  dialog.append(h("h3", {}, `Sửa ${base(a.path)}`), h("p", { class: "hint" }, "Lưu thành bản mới cạnh bản gốc (giữ bản gốc để so sánh)."), area,
    h("div", { class: "row" },
      h("button", { class: "btn primary", onclick: async () => {
        try { await postJson(`/v1/artifacts/${a.artifact_id}/edited`, { text: area.value }); close(); toast("Đã lưu"); refresh(); } catch (e) { toast(e.message, "err"); }
      } }, "Lưu"),
      h("button", { class: "btn", onclick: close }, "Hủy")));
  document.body.append(dialog);
  dialog.showModal();
}

async function view(a, list, byId, detail, owner) {
  const cur = await api(`/v1/artifacts/${a.artifact_id}`).catch((e) => ({ content: `(không đọc được: ${e.message})`, binary: false, abs_path: "" }));
  const loc = await api(`/v1/artifacts/${a.artifact_id}/location`).catch(() => null);
  const head = h("div", { class: "row between" },
    h("div", {}, h("h3", { class: "tight" }, base(a.path)), h("div", { class: "meta" }, pill(a.type, "info"), ` ${a.mime} · ${shortTime(a.created_at)}${loc?.bytes != null ? ` · ${bytes(loc.bytes)}` : ""}`)),
    h("div", { class: "row" },
      h("a", { class: "btn", href: rawUrl(a.artifact_id), download: base(a.path) }, "⬇ Tải về"),
      a.type === "video" && h("a", { class: "btn primary", href: `#post/${a.artifact_id}` }, "Đăng video này"),
      h("button", { class: "btn", onclick: async () => { try { await postJson("/v1/open-folder", { target: "artifacts", artifact_id: a.artifact_id }); } catch (e) { toast(e.message, "err"); } } }, "📂 Mở thư mục"),
      (a.mime || "").startsWith("text/") && h("button", { class: "btn", onclick: () => edit(a, cur, ctxRefresh) }, "✎ Sửa nội dung"),
      h("button", { class: "btn danger", onclick: () => erase(`/v1/artifacts/${a.artifact_id}`, `Xóa tệp "${base(a.path)}"?`, ctxRefresh) }, "Xóa tệp"),
      owner && h("button", { class: "btn danger", onclick: () => erase(`/v1/processes/${owner.pid}`, `Xóa cả việc "${owner.name}" cùng mọi tệp của nó?`, ctxRefresh) }, "Xóa cả việc")));
  const where = h("div", { class: "where" }, h("span", { class: "dim" }, "Lưu tại máy bạn: "), h("code", {}, cur.abs_path || loc?.path || "—"),
    loc && !loc.exists ? h("span", { class: "pill bad" }, "file không còn trên đĩa") : null);
  const parts = [head, where];
  if (a.supersedes && byId.has(a.supersedes)) {
    const old = await api(`/v1/artifacts/${a.supersedes}`).catch((e) => ({ content: `(không đọc được: ${e.message})` }));
    parts.push(h("p", { class: "hint" }, "Bản này thay thế bản gốc (đã sửa tay). So sánh:"),
      h("div", { class: "diff" }, h("div", {}, h("strong", {}, "Gốc (AI sinh)"), h("pre", { class: "doc" }, old.content)), h("div", {}, h("strong", {}, "Bản mới"), h("pre", { class: "doc" }, cur.content))));
  } else parts.push(body(a, cur));
  const newer = list.filter((x) => x.supersedes === a.artifact_id);
  if (newer.length) parts.push(h("p", { class: "hint" }, `Đã có ${newer.length} bản sửa thay thế bản này.`));
  detail.replaceChildren(...parts);
}

let drawn = "";
const signature = (list) => list.map((a) => a.artifact_id).join("|");
// Chỉ vẽ lại khi có sản phẩm mới: vẽ lại sẽ tạo trình phát mới và video chạy lại từ đầu.
export async function changed() {
  return signature(await api("/v1/artifacts?limit=200")) !== drawn;
}

export async function render(root, ctx) {
  const [all, procs] = await Promise.all([api("/v1/artifacts?limit=200"), api("/v1/processes")]);
  drawn = signature(all);
  ctxRefresh = ctx.refresh;
  const byProc = new Map(procs.map((p) => [p.process_id, p]));
  const filterPid = ctx.arg ? Number(ctx.arg) : null;
  const list = filterPid ? all.filter((a) => byProc.get(a.process_id)?.pid === filterPid) : all;
  const byId = new Map(all.map((a) => [a.artifact_id, a]));
  const detail = h("div", { class: "panel viewer" }, empty("Chọn một sản phẩm ở danh sách bên trái để xem nội dung."));
  const lis = new Map();
  const open = async (a) => {
    selected = a.artifact_id;
    for (const [id, li] of lis) li.classList.toggle("sel", id === selected);
    await view(a, all, byId, detail, byProc.get(a.process_id));
  };
  const items = list.map((a) => {
    const p = byProc.get(a.process_id);
    const li = h("li", { onclick: () => open(a) }, h("span", { class: "ico" }, ICON[a.type] ?? "📦"),
      h("div", { class: "grow" }, h("div", { class: "ell", title: a.path }, base(a.path)), h("small", { class: "ell" }, `${p ? `PID ${p.pid} · ` : ""}${a.type}${a.supersedes ? " · bản sửa" : ""}`)));
    lis.set(a.artifact_id, li);
    return li;
  });
  const filter = filterPid ? h("div", { class: "row" }, pill(`Chỉ việc PID ${filterPid}`, "info"), h("a", { class: "why", href: "#projects" }, "Xem tất cả")) : null;
  root.replaceChildren(...intro("Sản phẩm", "Kết quả hoàn thiện các việc đã tạo (kịch bản, tóm tắt, nghiên cứu, video…): xem nội dung ngay tại đây, biết file nằm đâu trên máy bạn, tải về hoặc mở thư mục. Nếu bạn sửa tay một sản phẩm, bản gốc được giữ lại để so sánh."),
    filter ?? h("span"),
    list.length === 0 ? empty("Chưa có sản phẩm nào. Giao một việc ở màn Công việc, kết quả sẽ hiện ở đây.") : h("div", { class: "cols" }, h("ul", { class: "list panel" }, ...items), detail));
  const pick = list.find((a) => a.artifact_id === selected) ?? list.find((a) => a.type === "video") ?? list[0];
  if (pick) await open(pick);
}
export const refreshMs = 5000;
