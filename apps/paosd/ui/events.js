// Màn Sự kiện: nhật ký mọi việc PAOS làm, ghi trước khi xử lý (không mất cả khi tắt đột ngột).
import { api, h, intro, pill, shortTime, kv } from "./lib.js";

let filter = "";
let paused = false;

export async function render(root, ctx) {
  const [events, dead] = await Promise.all([api("/v1/events?tail=150"), api("/v1/events/dead-letters")]);
  const shown = events.filter((e) => !filter || e.type.includes(filter) || e.source.includes(filter)).reverse();
  const detail = h("div", { class: "panel" }, h("p", { class: "hint" }, "Bấm một dòng để xem nội dung đầy đủ của sự kiện."));
  const input = h("input", { placeholder: "Lọc theo loại hoặc nguồn, vd: task, memory, plugin", value: filter, style: "width:340px" });
  input.addEventListener("input", () => { filter = input.value; });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") ctx.refresh(); });
  const feed = h("div", { class: "feed panel", style: "max-height:560px;overflow:auto" }, ...shown.map((e) =>
    h("div", { onclick: () => detail.replaceChildren(h("h3", {}, `#${e.seq} ${e.type}`), kv(e)) },
      h("span", { class: "t" }, `#${e.seq} ${shortTime(e.ts)} `), e.type, h("span", { class: "t" }, `  ← ${e.source}`))));
  root.replaceChildren(
    ...intro("Sự kiện", "Mỗi việc PAOS làm đều để lại một sự kiện. Đây là nguồn để giải thích “vì sao” và để khôi phục khi sự cố. Hiển thị 150 sự kiện mới nhất."),
    h("div", { class: "row" }, input, h("button", { class: "btn", onclick: () => ctx.refresh() }, "Lọc"),
      h("button", { class: "btn", onclick: () => { paused = !paused; ctx.refresh(); } }, paused ? "▶ Tiếp tục tự làm mới" : "⏸ Tạm dừng làm mới"),
      pill(dead.length ? `${dead.length} sự kiện không giao được` : "mọi sự kiện đều được giao", dead.length ? "bad" : "ok")),
    shown.length ? h("div", { class: "cols", style: "grid-template-columns:1fr 1fr" }, feed, detail) : h("div", { class: "empty" }, "Không có sự kiện khớp bộ lọc."));
}
export const refreshMs = 2500;
export const isPaused = () => paused;
