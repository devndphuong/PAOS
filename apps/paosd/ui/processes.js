// Màn 1 — Processes (doc 10 §8): bảng như Task Manager, làm mới liên tục.
import { api, h, empty, fmtDuration, money, whyNumber, kv } from "./lib.js";

const ACTIVE = new Set(["CREATED", "PLANNING", "QUEUED", "RUNNING", "WAITING", "PAUSED", "COMPENSATING"]);

async function costCell(p) {
  try {
    const cost = await api(`/v1/processes/${p.pid}/cost`);
    return whyNumber(money(cost.total, cost.currency), `Chi phí của PID ${p.pid}`, async () => {
      if (cost.entries.length === 0) return h("p", {}, "Chưa có dòng chi phí nào — Process chưa gọi provider tính phí.");
      return h("table", {}, h("tr", {}, ...["Provider", "Capability", "Số lượng", "Thành tiền", "Loại"].map((t) => h("th", {}, t))),
        ...cost.entries.map((e) => h("tr", {},
          h("td", {}, e.provider_id ?? "—"), h("td", {}, e.capability ?? "—"),
          h("td", { class: "num" }, e.qty == null ? "—" : `${e.qty} ${e.unit ?? ""}`),
          h("td", { class: "num" }, money(e.amount, e.currency)),
          h("td", {}, e.estimated ? "ước lượng" : "thực tế"))));
    });
  } catch { return "—"; }
}

export async function render(root, ctx) {
  const processes = await api("/v1/processes");
  if (processes.length === 0) { root.replaceChildren(h("h2", {}, "Processes"), empty("Chưa có Process nào. Chạy: paosctl run …")); return; }
  const rows = await Promise.all(processes.map(async (p) => h("tr", {},
    h("td", { class: "num" }, p.pid),
    h("td", {}, p.name),
    h("td", {}, h("span", { class: `pill ${p.state}` }, p.state)),
    h("td", {}, whyNumber(`${Math.round(p.progress * 100)}%`, `Tiến độ của PID ${p.pid}`, async () => {
      const ex = await api(`/v1/processes/${p.pid}/explain`);
      const done = ex.trace.filter((e) => e.type.startsWith("task.") || e.type.startsWith("workflow.step"));
      return h("div", {}, h("p", {}, `Tiến độ ${Math.round(p.progress * 100)}% tính từ các bước đã hoàn tất. ${done.length} sự kiện bước/task đã ghi:`),
        h("ul", {}, ...done.map((e) => h("li", { class: "num" }, `${e.type} — ${JSON.stringify(e.payload.step_id ?? e.payload.task_id ?? "")}`))));
    })),
    h("td", {}, whyNumber(fmtDuration(p.started_at, p.ended_at), `Thời gian của PID ${p.pid}`, async () =>
      kv({ bat_dau: p.started_at, ket_thuc: p.ended_at, trang_thai: p.state, ma_loi: p.error_code }))),
    h("td", {}, await costCell(p)),
    h("td", {},
      h("a", { class: "why", href: `#explain/${p.pid}` }, "Explain"), " ",
      ACTIVE.has(p.state) && h("button", { class: "btn danger", onclick: async () => {
        if (!confirm(`Hủy Process PID ${p.pid}?`)) return;
        await api(`/v1/processes/${p.pid}/cancel`, { method: "POST" });
        ctx.refresh();
      } }, "Cancel")))));
  root.replaceChildren(
    h("h2", {}, "Processes"),
    h("p", { class: "hint" }, "Tự làm mới mỗi 2 giây. Bấm vào bất kỳ con số nào để xem vì sao. (Nút pause chưa có — API chưa hỗ trợ, xem BL-027.)"),
    h("table", {}, h("tr", {}, ...["PID", "Tên", "Trạng thái", "Tiến độ", "Thời gian", "Chi phí", ""].map((t) => h("th", {}, t))), ...rows));
}
export const refreshMs = 2000;
