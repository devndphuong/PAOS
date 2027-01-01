// Màn 4 — Knowledge (doc 10 §8): sở thích đã học, đồ thị tri thức, NÚT QUÊN.
import { erase, api, h, empty, kv, whyNumber, intro, table } from "./lib.js";

export async function render(root, ctx) {
  const prefs = await api("/v1/memory?tier=L3&limit=100");
  const nodes = await api("/v1/knowledge/nodes?limit=200");
  const prefRows = prefs.map((m) => h("tr", {},
    h("td", {}, m.key ?? m.kind ?? "—"), h("td", {}, m.content),
    h("td", {}, whyNumber(m.confidence.toFixed(2), `Vì sao confidence = ${m.confidence.toFixed(2)}`, async () =>
      h("div", {}, h("p", {}, `Mức hiện tại: ${m.promotion}. Confidence tăng theo quan sát thực tế (doc 07 §1); lần dùng gần nhất: ${m.last_used_at ?? "chưa"}.`), kv(m)))),
    h("td", {}, h("button", { class: "btn danger", onclick: async () => {
      if (!confirm("Quên mục này? Không hoàn tác được.")) return;
      await api(`/v1/memory/${m.memory_id}`, { method: "DELETE" });
      ctx.refresh();
    } }, "Quên"))));
  const label = (id) => nodes.find((x) => x.node_id === id)?.label ?? id;
  const detail = h("div", { class: "panel" }, empty("Chọn một node để xem vì sao PAOS biết điều này."));
  const openNode = async (n) => {
    const d = await api(`/v1/knowledge/nodes/${n.node_id}`);
    detail.replaceChildren(h("h3", {}, `${n.label} (${n.type})`), h("p", { class: "hint" }, `confidence ${n.confidence.toFixed(2)} · thấy lần đầu ${n.first_seen}`),
      h("button", { class: "btn danger", onclick: () => erase(`/v1/knowledge/nodes/${n.node_id}`, `Xóa "${n.label}" và các liên kết của nó?`, ctx.refresh) }, "Xóa mục này"),
      d.edges.length === 0 ? h("p", {}, "Chưa có cạnh nào.") : h("ul", { class: "tree" }, ...d.edges.map((e) =>
        h("li", {}, `${label(e.src)} —${e.rel}→ ${label(e.dst)} `, whyNumber(e.confidence.toFixed(2), `Nguồn gốc của cạnh ${e.rel}`, async () => kv(e.provenance))))));
  };
  const q = h("input", { placeholder: "Hỏi PAOS đã biết gì về… (vd: MongoDB index)", style: "width:340px" });
  const answer = h("div", {});
  const ask = async () => {
    if (!q.value.trim()) return;
    const r = await api(`/v1/knowledge/search?topic=${encodeURIComponent(q.value.trim())}`);
    answer.replaceChildren(r.matched_topics.length === 0
      ? h("p", { class: "hint" }, "Chưa có tri thức nào về chủ đề này. Giao việc “Nghiên cứu chủ đề” để PAOS học.")
      : h("div", { class: "panel" }, h("p", {}, `Chủ đề liên quan: ${r.matched_topics.map((t) => t.label).join(", ")}`),
        h("ul", {}, ...r.findings.map((f) => h("li", {}, f.text, h("div", { class: "hint" },
          `độ tin cậy ${f.confidence.toFixed(2)} · lấy lúc ${f.retrieved_at} · nguồn: ${f.sources.map((s) => s.title || s.url).join(", ")}`))))));
  };
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") ask(); });
  root.replaceChildren(...intro("Tri thức", "Những gì PAOS đã học: sở thích của bạn (tự học từ cách bạn sửa) và đồ thị tri thức — mỗi liên kết ghi rõ nguồn gốc."),
    h("h3", {}, "Hỏi theo chủ đề"), h("div", { class: "row" }, q, h("button", { class: "btn", onclick: ask }, "Hỏi")), answer,
    h("h3", {}, "Sở thích đã học"),
    prefs.length === 0 ? empty("Chưa học được sở thích nào.") : table(["Khóa", "Nội dung", "Độ tin cậy", ""], prefRows),
    h("h3", {}, "Đồ thị tri thức"),
    nodes.length === 0 ? empty("Đồ thị còn trống.") : h("div", { class: "cols" },
      h("ul", { class: "list panel" }, ...nodes.map((n) => h("li", { onclick: () => openNode(n) }, n.label, h("small", {}, n.type)))), detail),
    h("p", { class: "hint" }, "Playbook vận hành chưa có (BL-027)."));
}
