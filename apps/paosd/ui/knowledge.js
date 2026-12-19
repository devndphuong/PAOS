// Màn 4 — Knowledge (doc 10 §8): sở thích đã học, đồ thị tri thức, NÚT QUÊN.
import { api, h, empty, kv, whyNumber } from "./lib.js";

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
      d.edges.length === 0 ? h("p", {}, "Chưa có cạnh nào.") : h("ul", { class: "tree" }, ...d.edges.map((e) =>
        h("li", {}, `${label(e.src)} —${e.rel}→ ${label(e.dst)} `, whyNumber(e.confidence.toFixed(2), `Nguồn gốc của cạnh ${e.rel}`, async () => kv(e.provenance))))));
  };
  root.replaceChildren(h("h2", {}, "Knowledge"),
    h("h3", {}, "Sở thích đã học"),
    prefs.length === 0 ? empty("Chưa học được sở thích nào.") : h("table", {}, h("tr", {}, ...["Khóa", "Nội dung", "Confidence", ""].map((t) => h("th", {}, t))), ...prefRows),
    h("h3", {}, "Đồ thị tri thức"),
    nodes.length === 0 ? empty("Đồ thị còn trống.") : h("div", { class: "cols" },
      h("ul", { class: "list panel" }, ...nodes.map((n) => h("li", { onclick: () => openNode(n) }, n.label, h("small", {}, n.type)))), detail),
    h("p", { class: "hint" }, "Playbook vận hành chưa có (BL-027)."));
}
