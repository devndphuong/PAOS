// Màn 2 — Explain (doc 10 §8): cây trace tương tác + Decision Record.
import { intro, api, h, empty, kv } from "./lib.js";

export async function render(root, ctx) {
  const pid = ctx.arg;
  const input = h("input", { type: "number", min: "1", placeholder: "PID", value: pid ?? "" });
  const go = () => { if (input.value) location.hash = `#explain/${input.value}`; };
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  const head = h("div", {}, ...intro("Giải thích", "Vì sao PAOS làm như vậy: toàn bộ sự kiện của một việc theo thứ tự, cùng các quyết định (chọn workflow, chọn provider) và lý do. Nhập PID hoặc bấm “Giải thích” ở màn Công việc."),
    h("p", {}, input, " ", h("button", { class: "btn", onclick: go }, "Xem")));
  if (!pid) { root.replaceChildren(head, empty("Chưa chọn Process.")); return; }
  const ex = await api(`/v1/processes/${pid}/explain`);
  const detail = h("div", { class: "panel" }, h("pre", {}, "Chọn một sự kiện hoặc quyết định bên trái."));
  const show = (title, obj) => detail.replaceChildren(h("h3", {}, title), kv(obj));
  const trace = h("ul", { class: "tree" }, ...ex.trace.map((e) => h("li", {},
    h("span", { class: "ev", onclick: () => show(`#${e.seq} ${e.type}`, e) }, `#${e.seq} ${e.type}`),
    h("small", { class: "num" }, ` ${e.ts}`))));
  const decisions = ex.decisions.length === 0 ? h("p", { class: "hint" }, "Không có quyết định nào được ghi.")
    : h("ul", { class: "tree" }, ...ex.decisions.map((d) => h("li", {},
      h("span", { class: "ev", onclick: () => show(`Quyết định ${d.scope}`, d) }, `${d.scope}: ${d.question} → ${d.chosen ?? "—"}`))));
  root.replaceChildren(head,
    h("p", {}, `PID ${ex.pid} — `, h("span", { class: `pill ${ex.state}` }, ex.state)),
    h("div", { class: "cols" }, h("div", { class: "panel" }, h("h3", {}, `Trace (${ex.trace.length} sự kiện)`), trace, h("h3", {}, "Quyết định"), decisions), detail));
}
