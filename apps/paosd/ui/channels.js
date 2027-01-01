// Kênh của tôi: tổng quan mọi kênh, hồ sơ từng kênh, thư viện định dạng (ADR-0070).
import { adder, profileCard, save, useBrand } from "./brands.js";
import { api, brandNow, h, intro, money, pill, table } from "./lib.js";

export { isPaused } from "./brands.js";
const NAMES = { tiktok: "TikTok", facebook: "Facebook", youtube: "YouTube" };
const json = (method, body) => ({ method, headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
const when = (iso) => new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });
const go = (brand, screen) => () => { location.hash = screen; if (brand !== brandNow()) useBrand(brand); };
const line = (label, ...value) => h("div", {}, h("span", { class: "hint" }, `${label}: `), ...value);

function channelPanel(c, fields, refresh) {
  const n = (...states) => states.reduce((sum, s) => sum + (c.states[s] ?? 0), 0);
  const status = c.missing.length ? pill(`thiếu ${c.missing.join(", ")}`, "warn") : n("NEEDS_ATTENTION") ? pill("có việc cần xử lý", "bad") : pill("sẵn sàng", "ok");
  return h("div", { class: "panel" },
    h("h3", {}, c.name, " ", status, " ", c.brand_id === brandNow() ? pill("đang làm việc", "info") : ""),
    h("p", { class: "hint" }, [c.profile.niche, c.profile.audience].filter(Boolean).join(" · ") || "Chưa có hồ sơ: AI Manager sẽ chưa nhận việc cho kênh này."),
    h("div", { class: "row wrap", style: "margin:8px 0" }, ...[["Chờ dựng", "PLANNED", "info"], ["Đang dựng", "PRODUCING", "RUNNING"], ["Chờ bạn xem", "READY", "warn"], ["Đã duyệt", "APPROVED", "ok"], ["Đã đăng", "PUBLISHED", "ok"], ["Cần xử lý", "NEEDS_ATTENTION", "bad"]].map(([label, state, kind]) => pill(`${label} ${n(state)}`, n(state) ? kind : "off"))),
    line("Sắp tới", c.coming.length ? c.coming.map((x) => `${x.title} (${when(x.planned_at)})`).join("; ") : "chưa có lịch"),
    c.failed.length ? line("Cần xử lý", c.failed.map((x) => `${x.title}: ${x.error || "xem lại"}`).join("; ")) : "",
    line("Chiến dịch đang chạy", c.campaigns.length || "không có"),
    line("Định dạng đã làm", c.mix.length ? c.mix.map((x) => `${x.format || "trước khi có thư viện"} ${x.count}`).join(", ") : "chưa có"),
    line("Tư liệu", `${c.assets} tệp`), line("Tài khoản mạng xã hội", c.accounts.length ? c.accounts.map((x) => `${NAMES[x.platform]} ${x.handle}`).join(", ") : "chưa kết nối"),
    line("Chi phí đo được", c.costs.length ? c.costs.map((x) => money(x.amount, x.currency)).join(", ") : "0, mọi thứ chạy trên máy"),
    line("Bài đã lên", n("PUBLISHED") ? h("a", { href: "#insights", onclick: go(c.brand_id, "insights") }, `${n("PUBLISHED")} nội dung, xem đánh giá`) : "chưa có"),
    h("div", { class: "row wrap", style: "margin:12px 0" }, h("button", { class: "btn primary", onclick: go(c.brand_id, "manager") }, "Giao việc cho kênh này"),
      c.waiting ? h("button", { class: "btn", onclick: go(c.brand_id, "manager") }, `${c.waiting} kế hoạch chờ duyệt`) : ""),
    profileCard(c, fields, refresh, c.missing.length > 0 && c.brand_id === brandNow()));
}

function library(data) {
  const state = { auto: ["AI Manager làm được", "ok"], manual: ["làm ở màn riêng", "info"], planned: ["chưa có cách dựng", "warn"] };
  const row = (f) => h("tr", {}, h("td", {}, h("details", {}, h("summary", {}, f.name), h("p", {}, f.purpose), h("p", { class: "hint" }, `Mạch: ${f.structure.join(" → ")}`), h("p", { class: "hint" }, `Hình: ${f.visual}. Tiếng: ${f.audio}.`), h("p", { class: "hint" }, `Tiêu chí duyệt: ${f.checks.join("; ")}`))),
    h("td", {}, f.audience), h("td", {}, f.production.map((p) => data.engines[p.engine].name).join(", ") || "—"),
    h("td", {}, pill(...(f.experimental ? ["đang thử nghiệm", "warn"] : state[f.state]))));
  return h("details", { class: "panel" }, h("summary", {}, `Thư viện định dạng (${data.formats.length})`),
    h("p", { class: "hint" }, "Định dạng là điều người xem trải qua; cách dựng là công cụ làm ra nó. Mỗi kênh tự bật những định dạng hợp với mình."),
    table(["Định dạng", "Hợp với", "Cách dựng", ""], data.formats.map(row)));
}

export async function render(root, ctx) {
  const [channels, tree, formats] = await Promise.all([api("/v1/channels"), api("/v1/directory"), api("/v1/formats")]);
  const own = tree.organizations.find((o) => o.kind === "own" && o.state === "ACTIVE");
  const [open, closed] = [channels.filter((c) => c.state === "ACTIVE"), channels.filter((c) => c.state !== "ACTIVE")];
  const total = (s) => open.reduce((sum, c) => sum + (c.states[s] ?? 0), 0);
  root.replaceChildren(...intro("Kênh của tôi", `${open.length} kênh, ${total("READY")} video chờ bạn xem, ${total("NEEDS_ATTENTION")} cần xử lý. Mỗi kênh có bản sắc, khán giả, định dạng và dữ liệu riêng.`),
    ...open.map((c) => channelPanel(c, tree.profile_fields, ctx.refresh)),
    h("div", { class: "panel" }, h("h3", {}, "Kênh mới"), adder("Thêm kênh", "Tên kênh mới", (name) => save(() => api(`/v1/organizations/${own.org_id}/brands`, json("POST", { name })), ctx.refresh, "Đã thêm kênh. Điền hồ sơ rồi giao việc"))),
    library(formats),
    closed.length ? h("div", { class: "panel" }, h("h3", {}, "Kênh đã lưu trữ"), ...closed.map((c) => profileCard(c, tree.profile_fields, ctx.refresh))) : "");
}
export const refreshMs = 0;
