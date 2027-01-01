// Bộ chọn kênh ở thanh bên, hồ sơ dùng chung, và màn khách hàng (ADR-0067, ADR-0070).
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
  const pick = h("select", { "aria-label": "Kênh đang làm việc" }, ...open.map((o) => h("optgroup", { label: o.name },
    ...o.brands.filter((b) => b.state === "ACTIVE").map((b) => h("option", { value: b.brand_id, selected: b.brand_id === data.current }, b.name, b.waiting ? ` (${b.waiting} chờ duyệt)` : "")))));
  pick.addEventListener("change", () => useBrand(pick.value));
  const elsewhere = all.filter((b) => b.brand_id !== data.current).reduce((n, b) => n + b.waiting, 0);
  box.replaceChildren(h("label", {}, "Kênh đang làm việc"), pick, elsewhere ? h("a", { href: "#channels", class: "hint" }, `${elsewhere} việc chờ duyệt ở kênh khác`) : "");
}

export const save = async (work, refresh, done) => {
  try { await work(); editing = false; toast(done); refresh(); mountPicker(document.getElementById("brand-pick")); } catch (e) { toast(e.message, "err"); }
};

/** Xóa cả kênh hoặc khách hàng: phải gõ đúng tên, vì mất tất cả và không lấy lại được. */
export function eraseNamed(path, word, name, refresh, mine) {
  const typed = prompt(`Xóa ${word} "${name}" cùng MỌI nội dung, video, hồ sơ bên trong, cả trên ổ đĩa. Không lấy lại được.\n\nGõ đúng tên để xóa:`);
  if (typed === null) return;
  if (typed.trim() !== name) { toast("Tên chưa khớp, chưa xóa gì", "err"); return; }
  api(path, json("DELETE", { name: typed.trim() })).then(() => {
    editing = false; toast(`Đã xóa ${word}`);
    if (mine) useBrand("brand_default"); else { refresh(); mountPicker(document.getElementById("brand-pick")); }
  }, (e) => toast(e.message, "err"));
}

/** Một mục hồ sơ: ô nhập và cách đọc giá trị. */
function control(spec, value) {
  if (spec.kind === "many") {
    const boxes = Object.entries(spec.options).map(([k, label]) => [k, h("input", { type: "checkbox", checked: (value ?? []).includes(k) }), label]);
    return { el: h("div", { class: "row wrap" }, ...boxes.map(([, box, label]) => h("label", { class: "row" }, box, h("span", {}, label)))), read: () => boxes.filter(([, box]) => box.checked).map(([k]) => k) };
  }
  const el = spec.kind === "one" ? h("select", { "aria-label": spec.label }, h("option", { value: "" }, "(chưa chọn)"), ...Object.entries(spec.options).map(([k, label]) => h("option", { value: k, selected: k === value }, label)))
    : h(spec.kind === "line" ? "input" : "textarea", { rows: "2", maxlength: "4000", "aria-label": spec.label });
  if (spec.kind !== "one") el.value = value ?? "";
  return { el, read: () => el.value };
}

export function profileCard(b, fields, refresh, open = false) {
  const word = b.kind === "client" ? "thương hiệu" : "kênh";
  const name = h("input", { value: b.name, maxlength: "120", "aria-label": "Tên" });
  const inputs = Object.fromEntries(Object.entries(fields).map(([k, spec]) => [k, control(spec, b.profile[k])]));
  const cloud = h("input", { type: "checkbox", id: `cloud-${b.brand_id}` });
  cloud.checked = b.cloud_ai;
  const write = () => save(() => api(`/v1/brands/${b.brand_id}`, json("PATCH", { name: name.value.trim(), cloud_ai: cloud.checked, profile: Object.fromEntries(Object.entries(inputs).map(([k, x]) => [k, x.read()])) })), refresh, "Đã lưu hồ sơ");
  const move = (state, verb) => () => confirm(`${verb} ${word} "${b.name}"? Dữ liệu vẫn được giữ.`) && save(() => api(`/v1/brands/${b.brand_id}`, json("PATCH", { state })), refresh, "Đã đổi");
  const here = b.brand_id === brandNow();
  const gone = b.brand_id === "brand_default" ? "" : h("button", { class: "btn danger", onclick: () => eraseNamed(`/v1/brands/${b.brand_id}`, word, b.name, refresh, here) }, `Xóa ${word}`);
  if (b.state !== "ACTIVE") return h("div", { class: "where" }, b.name, " ", pill("đã lưu trữ", "warn"), " ", h("button", { class: "btn", onclick: move("ACTIVE", "Mở lại") }, "Mở lại"), " ", gone);
  const groups = [...new Set(Object.values(fields).map((f) => f.group))];
  const card = h("details", { class: "where", open }, h("summary", {}, `Hồ sơ ${word} ${b.name}`, b.running ? ` · ${b.running} việc đang chạy` : "", b.waiting ? ` · ${b.waiting} việc chờ duyệt` : ""),
    h("div", { class: "field" }, h("label", {}, `Tên ${word}`), name),
    ...groups.map((g) => h("fieldset", {}, h("legend", {}, h("b", {}, g)), ...Object.entries(fields).filter(([, f]) => f.group === g).map(([k, f]) => h("div", { class: "field" }, h("label", {}, f.label), inputs[k].el, f.hint ? h("div", { class: "hint" }, f.hint) : "")))),
    h("label", { class: "row", for: `cloud-${b.brand_id}` }, cloud, h("span", {}, `Cho phép gửi nội dung của ${word} này tới ChatGPT khi tôi chọn`)),
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "btn primary", onclick: write }, "Lưu hồ sơ"),
      here ? "" : h("button", { class: "btn", onclick: () => useBrand(b.brand_id) }, `Làm việc với ${word} này`),
      b.brand_id === "brand_default" ? "" : h("button", { class: "btn danger", onclick: move("ARCHIVED", "Lưu trữ") }, "Lưu trữ"), gone));
  card.addEventListener("input", () => { editing = true; });
  return card;
}

export function adder(label, hint, submit) {
  const input = h("input", { placeholder: hint, maxlength: "120", "aria-label": hint });
  input.addEventListener("input", () => { editing = Boolean(input.value); });
  return h("div", { class: "row wrap", style: "margin-top:12px" }, input, h("button", { class: "btn", onclick: () => (input.value.trim() ? submit(input.value.trim()) : input.focus()) }, label));
}

export async function render(root, ctx) {
  const data = await api("/v1/directory");
  const clients = data.organizations.filter((o) => o.kind === "client");
  root.replaceChildren(...intro("Khách hàng", "Việc bạn làm cho người khác, tách hẳn khỏi kênh của bạn. Kênh của riêng bạn nằm ở màn “Kênh của tôi”."),
    ...clients.map((o) => h("div", { class: "panel" }, h("h3", {}, o.name),
      ...o.brands.map((b) => profileCard({ ...b, kind: "client" }, data.profile_fields, ctx.refresh, b.brand_id === brandNow())),
      adder("Thêm thương hiệu", "Tên thương hiệu mới", (name) => save(() => api(`/v1/organizations/${o.org_id}/brands`, json("POST", { name })), ctx.refresh, "Đã thêm thương hiệu")),
      h("button", { class: "btn danger", onclick: () => eraseNamed(`/v1/organizations/${o.org_id}`, "khách hàng", o.name, ctx.refresh, o.brands.some((b) => b.brand_id === brandNow())) }, "Xóa khách hàng này"))),
    h("div", { class: "panel" }, h("h3", {}, "Khách hàng mới"),
      adder("Thêm khách hàng", "Tên công ty hoặc khách hàng", (name) => save(async () => {
        const org = await api("/v1/organizations", json("POST", { name, kind: "client" }));
        await api(`/v1/organizations/${org.org_id}/brands`, json("POST", { name }));
      }, ctx.refresh, "Đã thêm khách hàng kèm một thương hiệu cùng tên"))));
}
export const refreshMs = 0;
