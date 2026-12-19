// Màn Hệ thống: PAOS gồm những mảnh nào (provider, agent, workflow, plugin), chính sách, chi phí.
import { api, h, intro, pill, table, kv, money } from "./lib.js";

export async function render(root, ctx) {
  const [reg, pol, rep] = await Promise.all([api("/v1/registry?health=true"), api("/v1/policies"), api("/v1/reports/monthly")]);

  const prov = reg.providers.map((p) => h("tr", {},
    h("td", { class: "num" }, p.id),
    h("td", {}, p.health ? pill(p.health.healthy === true ? "sẵn sàng" : p.health.healthy === false ? "không sẵn sàng" : "chưa rõ",
      p.health.healthy === true ? "ok" : p.health.healthy === false ? "bad" : "warn") : "—",
      p.health?.detail ? h("div", { class: "hint" }, p.health.detail) : null),
    h("td", {}, h("span", { class: "tag" }, p.class), h("span", { class: "tag" }, p.privacy), p.plugin ? h("span", { class: "tag" }, `plugin ${p.plugin}`) : null),
    h("td", {}, p.implements.map((i) => h("span", { class: "tag" }, i))),
    h("td", { class: "num" }, p.quality ?? "—")));

  const caps = reg.capabilities.map((c) => h("tr", {},
    h("td", { class: "num" }, `${c.id}@${c.version}`), h("td", {}, c.providers.map((i) => h("span", { class: "tag" }, i))),
    h("td", {}, c.cacheable ? pill("có cache", "ok") : h("span", { class: "hint" }, "không")),
    h("td", { class: "hint" }, c.input_fields.join(", "))));

  const agents = reg.agents.map((a) => h("tr", {},
    h("td", { class: "num" }, `${a.id}@${a.version}`), h("td", {}, h("span", { class: "tag" }, a.source)),
    h("td", {}, a.needs.join(", ") || "—"), h("td", {}, a.produces.join(", ") || "—"),
    h("td", {}, a.capabilities.map((i) => h("span", { class: "tag" }, i)))));

  const wfs = reg.workflows.map((w) => h("tr", {},
    h("td", { class: "num" }, `${w.id}@${w.version}`), h("td", {}, h("span", { class: "tag" }, w.source)),
    h("td", {}, w.steps.map((s, i) => h("span", { class: "tag" }, `${i + 1}. ${s.kind}${s.ref ? `: ${s.ref}` : ""}`))),
    h("td", { class: "hint" }, w.description)));

  const plugins = reg.plugins.length ? table(["Plugin", "Phiên bản", "Trạng thái", ""], reg.plugins.map((p) => h("tr", {},
    h("td", { class: "num" }, p.id), h("td", {}, p.version), h("td", {}, pill(p.status)),
    h("td", {}, h("button", { class: "btn", onclick: async () => {
      await api(`/v1/plugins/${p.id}/${p.status === "enabled" ? "disable" : "enable"}`, p.status === "enabled"
        ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ reason: "tắt từ giao diện" }) } : { method: "POST" });
      ctx.refresh();
    } }, p.status === "enabled" ? "Tắt" : "Bật")))))
    : h("div", { class: "empty" }, "Chưa cài plugin nào. Cài bằng: paosctl plugin install plugins/paos_research");

  const polBlocks = Object.entries(pol).map(([name, text]) =>
    h("details", { class: "panel", style: "margin-bottom:8px" }, h("summary", {}, `policies/${name}.yaml`), h("pre", {}, text)));

  root.replaceChildren(
    ...intro("Hệ thống", "PAOS ghép từ các mảnh thay thế được: Capability (việc cần làm) → Provider (ai làm) → Agent/Workflow (cách phối hợp) → Plugin (gói mở rộng). Chính sách là file YAML bạn sửa được."),
    h("h3", {}, "Chi phí tháng này"),
    h("div", { class: "cards" },
      h("div", { class: "card" }, h("div", { class: "n" }, money(rep.total_spent, rep.currency)), h("div", { class: "l" }, `đã chi (${rep.year_month})`)),
      h("div", { class: "card" }, h("div", { class: "n" }, money(rep.saved_local, rep.currency)), h("div", { class: "l" }, "tiết kiệm nhờ chạy local")),
      h("div", { class: "card" }, h("div", { class: "n" }, money(rep.saved_cache, rep.currency)), h("div", { class: "l" }, "tiết kiệm nhờ cache"))),
    h("h3", {}, `Provider (${reg.providers.length}) — ai thực sự làm việc`),
    table(["Provider", "Sức khỏe", "Loại", "Làm được", "Chất lượng"], prov),
    h("h3", {}, `Capability (${reg.capabilities.length}) — việc có thể yêu cầu`),
    table(["Capability", "Provider phục vụ", "Cache", "Đầu vào"], caps),
    h("h3", {}, `Agent (${reg.agents.length})`),
    table(["Agent", "Nguồn", "Cần", "Tạo ra", "Dùng capability"], agents),
    h("h3", {}, `Workflow (${reg.workflows.length}) — quy trình nhiều bước`),
    table(["Workflow", "Nguồn", "Các bước", "Mô tả"], wfs),
    h("h3", {}, "Plugin"), plugins,
    reg.plugin_errors.length ? h("div", {}, h("h3", {}, "Plugin lỗi khi nạp"), kv(reg.plugin_errors)) : null,
    h("h3", {}, "Chính sách (chỉ xem)"), ...polBlocks);
}
