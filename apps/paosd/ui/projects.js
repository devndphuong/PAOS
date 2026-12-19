// Màn 3 — Projects (doc 10 §8): xem artifact, so sánh phiên bản (supersedes).
import { intro, api, h, empty } from "./lib.js";

export async function render(root, ctx) {
  const list = await api("/v1/artifacts?limit=200");
  const byId = new Map(list.map((a) => [a.artifact_id, a]));
  const detail = h("div", { class: "panel" }, empty("Chọn một artifact."));
  const open = async (a) => {
    const cur = await api(`/v1/artifacts/${a.artifact_id}`).catch((e) => ({ content: `(không đọc được: ${e.message})` }));
    const parts = [h("h3", {}, a.path), h("p", { class: "hint" }, `${a.type} · ${a.mime} · tạo ${a.created_at} · process ${a.process_id}`)];
    if (a.supersedes && byId.has(a.supersedes)) {
      const old = await api(`/v1/artifacts/${a.supersedes}`).catch((e) => ({ content: `(không đọc được: ${e.message})` }));
      parts.push(h("p", {}, "Bản này thay thế bản gốc (đã sửa tay). So sánh:"),
        h("div", { class: "diff" }, h("div", {}, h("strong", {}, "Gốc (AI sinh)"), h("pre", {}, old.content)), h("div", {}, h("strong", {}, "Bản mới"), h("pre", {}, cur.content))));
    } else parts.push(h("pre", {}, cur.content));
    const newer = list.filter((x) => x.supersedes === a.artifact_id);
    if (newer.length) parts.push(h("p", { class: "hint" }, `Đã có ${newer.length} bản sửa thay thế bản này.`));
    detail.replaceChildren(...parts);
  };
  const items = list.map((a) => h("li", { onclick: () => open(a) }, a.path, h("small", {}, `${a.type}${a.supersedes ? " · bản sửa" : ""}`)));
  root.replaceChildren(...intro("Sản phẩm", "Mọi thứ các việc đã tạo ra (kịch bản, tóm tắt, nghiên cứu…). Nếu bạn sửa tay một sản phẩm, bản gốc được giữ lại để so sánh. Khôi phục phiên bản cũ chưa có (BL-027)."),
    list.length === 0 ? empty("Chưa có artifact nào.") : h("div", { class: "cols" }, h("ul", { class: "list panel" }, ...items), detail));
}
