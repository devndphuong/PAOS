// Màn Tổng quan: PAOS đang làm gì, có gì trong máy, tốn bao nhiêu — nhìn một lần là hiểu.
import { approvalPanel, healthPanel } from "./care.js";
import { api, h, intro, pill, table, shortTime, bytes, duration, money } from "./lib.js";

const card = (n, l, s, href) => {
  const el = h("div", { class: "card" }, h("div", { class: "n" }, n), h("div", { class: "l" }, l), s && h("div", { class: "s" }, s));
  if (!href) return el;
  return h("a", { href, style: "text-decoration:none;color:inherit" }, el);
};

export async function render(root, ctx) {
  const [o, health] = await Promise.all([api("/v1/overview"), api("/v1/health")]);
  const st = o.processes_by_state;
  const total = Object.values(st).reduce((a, b) => a + b, 0);
  const active = ["CREATED", "PLANNING", "QUEUED", "RUNNING", "WAITING", "PAUSED"].reduce((a, k) => a + (st[k] ?? 0), 0);
  const mem = Object.entries(o.memory_by_tier).map(([t, v]) => `${t}: ${v.total}`).join(" · ") || "trống";
  const m = o.monthly;
  const sys = o.system;

  const flow = h("div", { class: "flow" },
    h("div", { class: "step" }, h("b", {}, "1. Yêu cầu"), h("span", {}, `${total} việc đã nhận`)),
    h("span", { class: "arrow" }, "→"),
    h("div", { class: "step" }, h("b", {}, "2. Chọn cách làm"), h("span", {}, `${o.decisions} quyết định đã ghi`)),
    h("span", { class: "arrow" }, "→"),
    h("div", { class: "step" }, h("b", {}, "3. Agent + Workflow"), h("span", {}, `${o.registry.plugins_enabled} plugin đang bật`)),
    h("span", { class: "arrow" }, "→"),
    h("div", { class: "step" }, h("b", {}, "4. Provider"), h("span", {}, `${o.registry.capabilities} capability`)),
    h("span", { class: "arrow" }, "→"),
    h("div", { class: "step" }, h("b", {}, "5. Kết quả"), h("span", {}, `${o.artifacts} sản phẩm · ${o.kg_nodes} tri thức`)));

  const procRows = o.recent_processes.map((p) => h("tr", {},
    h("td", { class: "num" }, p.pid), h("td", {}, p.name), h("td", {}, pill(p.state)),
    h("td", {}, shortTime(p.started_at)), h("td", {}, h("a", { class: "why", href: `#explain/${p.pid}` }, "Giải thích"))));
  const evRows = o.recent_events.map((e) => h("div", { onclick: () => { location.hash = "#events"; } },
    h("span", { class: "t" }, `#${e.seq} ${shortTime(e.ts).split(" ").pop()} `), e.type));

  const [wait, care] = await Promise.all([approvalPanel(ctx.refresh), healthPanel()]);
  root.replaceChildren(
    ...intro("Tổng quan", "Mọi thứ chạy trên máy này, không gửi dữ liệu đi đâu. Trang tự làm mới mỗi 3 giây; bấm vào thẻ hoặc dòng để đi tới chi tiết."),
    h("div", { class: "row" }, pill(health.status === "ok" ? "paosd đang chạy" : "lỗi", health.status === "ok" ? "ok" : "bad"),
      h("span", { class: "hint" }, `chạy được ${duration(sys.uptime_s)} · Python ${sys.python} · ${sys.platform}`)),
    wait ?? "", care,
    flow,
    h("div", { class: "cards" },
      card(active, "việc đang chạy", `${total} việc tất cả`, "#processes"),
      card(st.SUCCEEDED ?? 0, "việc đã xong", `${(st.FAILED ?? 0) + (st.FAILED_FINAL ?? 0)} lỗi · ${st.CANCELLED ?? 0} đã hủy`, "#processes"),
      card(o.events, "sự kiện đã ghi", o.dead_letters ? `⚠ ${o.dead_letters} không giao được` : "mọi sự kiện đều giao được", "#events"),
      card(o.artifacts, "sản phẩm", "tài liệu, kịch bản, tóm tắt…", "#projects"),
      card(o.kg_nodes, "nút tri thức", `${o.kg_edges} liên kết có nguồn gốc`, "#knowledge"),
      card(Object.values(o.memory_by_tier).reduce((a, v) => a + v.total, 0), "mục trong bộ nhớ", mem, "#memory"),
      card(m ? money(m.total_spent, m.currency) : "—", "đã chi tháng này", m ? `tiết kiệm ${money(m.total_saved, m.currency)} nhờ máy local + cache` : "", "#system"),
      card(bytes(sys.db_bytes), "dữ liệu đang lưu tại", sys.workspace, "#settings")),
    h("div", { class: "grid2" },
      h("div", { class: "panel" }, h("h3", {}, "Công việc gần đây"),
        o.recent_processes.length ? table(["PID", "Tên", "Trạng thái", "Bắt đầu", ""], procRows)
          : h("p", { class: "hint" }, "Chưa có việc nào. Sang màn Công việc để giao việc đầu tiên.")),
      h("div", { class: "panel" }, h("h3", {}, "Hoạt động mới nhất"), h("div", { class: "feed" }, ...evRows))));
}
export const refreshMs = 3000;
