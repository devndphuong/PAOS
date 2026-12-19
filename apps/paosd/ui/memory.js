// Màn Bộ nhớ: 5 tầng ghi nhớ (doc 07 §1). Thấy cái gì PAOS nhớ, nhớ bao lâu, và có thể bắt nó quên.
import { api, h, intro, pill, table, shortTime, kv, whyNumber } from "./lib.js";

const TIERS = {
  L0: "Làm việc — bối cảnh của việc đang chạy, tự mất khi xong",
  L1: "Phiên — nhớ trong một lần làm việc",
  L2: "Dự án — nhớ theo từng dự án",
  L3: "Cá nhân — sở thích học được từ cách bạn dùng (lâu dài)",
  L4: "Bộ đệm thế giới — kết quả tìm kiếm/tài liệu đã đọc, TỰ HẾT HẠN",
};
let current = "L3";

export async function render(root, ctx) {
  const items = await api(`/v1/memory?tier=${current}&limit=200`);
  const tabs = h("div", { class: "tabs" }, ...Object.keys(TIERS).map((t) =>
    h("button", { class: t === current ? "on" : "", onclick: () => { current = t; ctx.refresh(); } }, t)));
  const rows = items.map((m) => h("tr", {},
    h("td", {}, m.key ?? m.kind ?? "—"),
    h("td", {}, m.content.length > 160 ? `${m.content.slice(0, 160)}…` : m.content),
    h("td", {}, whyNumber(m.confidence.toFixed(2), `Vì sao confidence = ${m.confidence.toFixed(2)}`, async () => kv(m))),
    h("td", {}, m.expires_at ? shortTime(m.expires_at) : h("span", { class: "hint" }, "không hết hạn")),
    h("td", {}, shortTime(m.last_used_at)),
    h("td", {}, h("button", { class: "btn danger", onclick: async () => {
      if (!confirm("Quên mục này? Không hoàn tác được.")) return;
      await api(`/v1/memory/${m.memory_id}`, { method: "DELETE" });
      ctx.refresh();
    } }, "Quên"))));
  root.replaceChildren(
    ...intro("Bộ nhớ", "PAOS ghi nhớ theo 5 tầng. Mục ở tầng L4 có hạn dùng: hết hạn thì không còn được dùng khi tìm kiếm và bị dọn khi khởi động lại."),
    tabs, h("p", { class: "hint" }, `${current} — ${TIERS[current]}`),
    items.length ? table(["Khóa / loại", "Nội dung", "Độ tin cậy", "Hết hạn", "Dùng lần cuối", ""], rows)
      : h("div", { class: "empty" }, `Tầng ${current} chưa có gì.`));
}
