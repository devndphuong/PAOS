// Thương hiệu đang làm việc: bộ chọn ở thanh bên và màn quản lý (ADR-0067).
import { api, brandNow, h, intro, pill, toast } from "./lib.js";

const json = (method, body) => ({ method, headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
let editing = false; // đang gõ thì không vẽ lại
export const isPaused = () => editing;

export function useBrand(id) {
  document.cookie = `paos_brand=${encodeURIComponent(id)};path=/;max-age=31536000;SameSite=Strict`;
  location.reload(); // mọi màn đọc lại từ đầu, không giữ gì của thương hiệu trước
}

export async function mountPicker(box) {
  const data = await api("/v1/directory");
  const open = data.organizations.filter((o) => o.state === "ACTIVE");
  const all = open.flatMap((o) => o.brands.filter((b) => b.state === "ACTIVE"));
  const pick = h("select", { "aria-label": "Thương hiệu đang làm việc" }, ...open.map((o) => h("optgroup", { label: o.name },
    ...o.brands.filter((b) => b.state === "ACTIVE").map((b) => h("option", { value: b.brand_id, selected: b.brand_id === data.current }, b.name, b.waiting ? ` (${b.waiting} chờ duyệt)` : "")))));
  pick.addEventListener("change", () => useBrand(pick.value));
  const elsewhere = all.filter((b) => b.brand_id !== data.current).reduce((n, b) => n + b.waiting, 0);
  box.replaceChildren(h("label", {}, "Thương hiệu"), pick, elsewhere ? h("a", { href: "#brands", class: "hint" }, `${elsewhere} việc chờ duyệt ở thương hiệu khác`) : "");
}

const save = async (work, refresh, done) => {
  try { await work(); editing = false; toast(done); refresh(); mountPicker(document.getElementById("brand-pick")); } catch (e) { toast(e.message, "err"); }
};

function brandCard(b, fields, refresh) {
  const name = h("input", { value: b.name, maxlength: "120" });
  const inputs = Object.fromEntries(Object.entries(fields).map(([k, label]) => [k, h(k === "language" || k === "cta" ? "input" : "textarea", { rows: "2", maxlength: "2000", "aria-label": label })]));
  for (const [k, el] of Object.entries(inputs)) el.value = b.profile[k] ?? "";
  const cloud = h("input", { type: "checkbox", id: `cloud-${b.brand_id}` });
  cloud.checked = b.cloud_ai;
  for (const el of [name, cloud, ...Object.values(inputs)]) el.addEventListener("input", () => { editing = true; });
  const write = () => save(() => api(`/v1/brands/${b.brand_id}`, json("PATCH", { name: name.value.trim(), cloud_ai: cloud.checked, profile: Object.fromEntries(Object.entries(inputs).map(([k, el]) => [k, el.value])) })), refresh, "Đã lưu thương hiệu");
  const move = (state, word) => () => confirm(`${word} thương hiệu "${b.name}"? Dữ liệu vẫn được giữ.`) && save(() => api(`/v1/brands/${b.brand_id}`, json("PATCH", { state })), refresh, "Đã đổi");
  const here = b.brand_id === brandNow();
  if (b.state !== "ACTIVE") return h("div", { class: "where" }, b.name, " ", pill("đã lưu trữ", "warn"), " ", h("button", { class: "btn", onclick: move("ACTIVE", "Mở lại") }, "Mở lại"));
  return h("details", { class: "where", open: here }, h("summary", {}, h("b", {}, b.name), " ", here ? pill("đang dùng", "ok") : "", b.running ? ` ${b.running} việc đang chạy` : "", b.waiting ? ` ${b.waiting} việc chờ duyệt` : ""),
    h("div", { class: "field" }, h("label", {}, "Tên thương hiệu"), name),
    ...Object.entries(inputs).map(([k, el]) => h("div", { class: "field" }, h("label", {}, fields[k]), el)),
    h("label", { class: "row", for: `cloud-${b.brand_id}` }, cloud, h("span", {}, "Cho phép gửi nội dung của thương hiệu này tới ChatGPT khi tôi chọn")),
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "btn primary", onclick: write }, "Lưu"),
      here ? "" : h("button", { class: "btn", onclick: () => useBrand(b.brand_id) }, "Làm việc với thương hiệu này"),
      b.brand_id === "brand_default" ? "" : h("button", { class: "btn danger", onclick: move("ARCHIVED", "Lưu trữ") }, "Lưu trữ")));
}

function adder(label, hint, submit) {
  const input = h("input", { placeholder: hint, maxlength: "120", "aria-label": hint });
  input.addEventListener("input", () => { editing = Boolean(input.value); });
  return h("div", { class: "row wrap", style: "margin-top:12px" }, input, h("button", { class: "btn", onclick: () => (input.value.trim() ? submit(input.value.trim()) : input.focus()) }, label));
}

export async function render(root, ctx) {
  const data = await api("/v1/directory");
  root.replaceChildren(...intro("Khách hàng & thương hiệu", "Mỗi thương hiệu có dữ liệu riêng: việc, sản phẩm, ảnh, dự án, sở thích đã học, lịch. Hồ sơ thương hiệu được dùng khi AI viết nội dung."),
    ...data.organizations.map((o) => h("div", { class: "panel" }, h("h3", {}, o.name, " ", pill(o.kind === "own" ? "của tôi" : "khách hàng", "info")),
      ...o.brands.map((b) => brandCard(b, data.profile_fields, ctx.refresh)),
      adder("Thêm thương hiệu", "Tên thương hiệu mới", (name) => save(() => api(`/v1/organizations/${o.org_id}/brands`, json("POST", { name })), ctx.refresh, "Đã thêm thương hiệu")))),
    h("div", { class: "panel" }, h("h3", {}, "Khách hàng mới"),
      adder("Thêm khách hàng", "Tên công ty hoặc khách hàng", (name) => save(async () => {
        const org = await api("/v1/organizations", json("POST", { name, kind: "client" }));
        await api(`/v1/organizations/${org.org_id}/brands`, json("POST", { name }));
      }, ctx.refresh, "Đã thêm khách hàng kèm một thương hiệu cùng tên"))));
}
export const refreshMs = 0;
