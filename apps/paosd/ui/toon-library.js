// Thư viện của màn Hoạt hình (ADR-0054): nhân vật, hành động, bối cảnh. Mọi lựa chọn lấy từ máy chủ,
// nên không có mục nào ở đây mà bộ dựng không làm được.
import { api, h, toast } from "./lib.js";

export const NAMES = {
  age: { child: "Trẻ em", teen: "Thiếu niên", adult: "Người lớn", elder: "Người già" },
  gender: { female: "Nữ", male: "Nam" },
  hair: { long: "Dài", bob: "Ngang vai", ponytail: "Đuôi ngựa", twin: "Hai bím", bun: "Búi", short: "Ngắn", spiky: "Dựng", side: "Rẽ ngôi", curly: "Xoăn", bald: "Rất ngắn" },
  hair_color: { black: "Đen", brown: "Nâu", chestnut: "Hạt dẻ", blonde: "Vàng", gray: "Xám", white: "Bạc trắng", red: "Đỏ", blue: "Xanh" },
  outfit: { tshirt: "Áo thun", shirt: "Sơ mi", hoodie: "Áo có mũ", suit: "Vest", dress: "Váy", aodai: "Áo dài", uniform: "Đồng phục" },
  outfit_color: { red: "Đỏ", orange: "Cam", yellow: "Vàng", green: "Xanh lá", teal: "Xanh ngọc", blue: "Xanh dương", purple: "Tím", pink: "Hồng", white: "Trắng", gray: "Xám", black: "Đen" },
  accessory: { none: "Không", glasses: "Kính", beard: "Râu", mustache: "Ria", bow: "Nơ", cap: "Mũ" },
  manner: { calm: "Điềm tĩnh", lively: "Sôi nổi", shy: "Nhút nhát", stern: "Nghiêm", warm: "Ấm áp", playful: "Tinh nghịch" },
  emotion: { neutral: "Bình thường", happy: "Vui", laugh: "Cười lớn", sad: "Buồn", cry: "Khóc", angry: "Giận", surprised: "Ngạc nhiên", worried: "Lo lắng", shy: "Ngượng", thinking: "Suy nghĩ", loving: "Trìu mến", scared: "Sợ" },
  gesture: { none: "Đứng yên", talk: "Tay minh họa khi nói", wave: "Vẫy tay", nod: "Gật đầu", shake_head: "Lắc đầu", point: "Chỉ tay", shrug: "Nhún vai", hands_hips: "Chống hông", think: "Tay lên cằm", cover_mouth: "Che miệng", hand_on_chest: "Tay lên ngực", arms_up: "Giơ hai tay", facepalm: "Ôm trán", bow: "Cúi chào" },
  camera: { wide: "Toàn cảnh", two: "Hai người", medium: "Nửa người", close: "Cận mặt", over: "Qua vai" },
};
export const pairs = (ids, names) => ids.map((x) => [x, names[x] ?? x]);

export const select = (list, value, onchange) => {
  const el = h("select", { onchange: () => onchange(el.value) }, ...list.map(([v, t]) => h("option", { value: v }, t)));
  el.value = value ?? "";
  return el;
};
export const labelled = (label, control) => h("label", { class: "fld" }, h("span", {}, label), control);

// Ảnh chân dung vẽ bằng đúng bộ dựng của video; máy chủ nhớ lại nên lần sau hiện ngay.
const faces = new Map();
function drawFace(body) {
  if (!faces.has(body)) {
    faces.set(body, fetch("/v1/toon/portrait", { method: "POST", headers: { "content-type": "application/json" }, body })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error("chưa vẽ được")))).then((b) => URL.createObjectURL(b)));
  }
  return faces.get(body);
}
export function portrait(person, size = "") {
  const box = h("div", { class: `tn-face ${size}` }, h("span", {}, "Đang vẽ…"));
  const body = JSON.stringify({ gender: person.gender, age: person.age, look: person.look });
  // đổi liên tiếp mấy lựa chọn thì chỉ vẽ bản cuối: ảnh cũ đã bị gỡ khỏi trang trước khi tới lượt
  setTimeout(() => {
    if (!box.isConnected && !faces.has(body)) return;
    drawFace(body).then((url) => box.replaceChildren(h("img", { src: url, alt: `Ngoại hình ${person.name || "nhân vật"}` })))
      .catch(() => { faces.delete(body); box.replaceChildren(h("span", {}, "Chưa vẽ được")); });
  }, faces.has(body) ? 0 : 400);
  return box;
}

// Bảng chọn một trong các nhân vật vẽ sẵn (phong cách "Nhân vật vẽ sẵn").
export function modelPicker(person, lib, changed) {
  return h("div", { class: "tn-models", role: "group", "aria-label": `Hình của ${person.name || "nhân vật"}` }, ...lib.models.map((m) => h("button", { class: m.id === person.look.model ? "on" : "", "aria-pressed": String(m.id === person.look.model), title: m.name, onclick: () => { person.look.model = m.id; changed(m); } }, h("img", { src: `/v1/toon/models/${m.id}.png`, alt: "", loading: "lazy" }), h("span", {}, m.name))));
}

// Bảng chỉnh ngoại hình dùng chung cho thư viện và cho nhân vật của một video.
export function lookEditor(person, lib, changed) {
  const look = person.look;
  const set = (key, value, target = look) => { target[key] = value; changed(); };
  const males = person.gender === "male";
  const hair = lib.hair.filter((x) => (males ? ["short", "spiky", "side", "curly", "bald"] : ["long", "bob", "ponytail", "twin", "bun", "curly"]).includes(x));
  const wear = lib.outfits.filter((x) => !males || !["dress"].includes(x));
  const extra = lib.accessories.filter((x) => ["none", "glasses"].includes(x) || (males && ["beard", "mustache"].includes(x)));
  return h("div", { class: "row wrap" },
    labelled("Giới tính", select(pairs(["female", "male"], NAMES.gender), person.gender, (v) => { person.gender = v; look.hair = v === "male" ? "short" : "long"; look.accessory = "none"; changed(); })),
    labelled("Tuổi", select(pairs(["child", "teen", "adult", "elder"], NAMES.age), person.age, (v) => set("age", v, person))),
    labelled("Kiểu tóc", select(pairs(hair, NAMES.hair), look.hair, (v) => set("hair", v))),
    labelled("Màu tóc", select(pairs(lib.hair_colors, NAMES.hair_color), look.hair_color, (v) => set("hair_color", v))),
    labelled("Trang phục", select(pairs(wear, NAMES.outfit), look.outfit, (v) => set("outfit", v))),
    labelled("Màu áo", select(pairs(lib.colors, NAMES.outfit_color), look.outfit_color, (v) => set("outfit_color", v))),
    labelled("Phụ kiện", select(pairs(extra, NAMES.accessory), look.accessory, (v) => set("accessory", v))),
    labelled("Tính cách", select(pairs(lib.manners, NAMES.manner), person.manner, (v) => set("manner", v, person))));
}

export const newId = () => `nv-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
export const listCast = () => api("/v1/toon/cast").catch(() => []);
export async function saveCast(person) {
  const body = { id: person.id, name: person.name.trim(), gender: person.gender, age: person.age, manner: person.manner, role: person.role ?? "", look: { ...person.look }, voices: person.voices ?? {} };
  return api(`/v1/toon/cast/${body.id}`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
}

export async function castTab(root, options) {
  const lib = options.library;
  const all = await listCast();
  const draw = () => castTab(root, options);
  const edit = (person) => {
    const face = h("div", {});
    const show = () => face.replaceChildren(portrait(person, "big"));
    const name = h("input", { type: "text", placeholder: "Tên nhân vật", oninput: () => { person.name = name.value; } });
    name.value = person.name;
    const form = h("div", {});
    const again = () => { form.replaceChildren(person.look.model ? modelPicker(person, lib, (m) => { person.gender = m.gender; person.age = m.age; again(); }) : lookEditor(person, lib, again)); show(); };
    again();
    const voices = h("div", { class: "row wrap" }, ...options.languages.map((l) => labelled(`Giọng ${l.name}`, select([["", "Tự chọn"], ...options.voices[l.id].map((v) => [v.id, `${v.name} (${NAMES.gender[v.gender].toLowerCase()})`])], person.voices[l.id] ?? "", (v) => { if (v) person.voices[l.id] = v; else delete person.voices[l.id]; }))));
    root.replaceChildren(h("div", { class: "panel tn-studio" }, face, h("div", {}, labelled("Tên", name), form, h("details", {}, h("summary", {}, "Giọng cố định cho từng ngôn ngữ"), voices),
      h("div", { class: "row wrap" }, h("button", { class: "btn primary", onclick: async () => { if (!person.name.trim()) { toast("Đặt tên cho nhân vật đã", "err"); return; } try { await saveCast(person); toast("Đã lưu nhân vật"); draw(); } catch (e) { toast(e.message, "err"); } } }, "Lưu vào thư viện"), h("button", { class: "btn", onclick: draw }, "Hủy")))));
  };
  const blank = () => ({ id: newId(), name: "", gender: "female", age: "adult", manner: "warm", role: "", look: { hair: "long", hair_color: "black", outfit: "shirt", outfit_color: "blue", accessory: "none" }, voices: {} });
  const ready = lib.models.length ? h("div", {}, h("h4", {}, "Nhân vật vẽ sẵn"), h("p", { class: "hint" }, "Dùng ở phong cách “Nhân vật vẽ sẵn”. Bấm một người để đặt tên, chọn giọng rồi lưu thành nhân vật của bạn."),
    h("div", { class: "tn-models big" }, ...lib.models.map((m) => h("button", { onclick: () => edit({ ...blank(), name: m.name, gender: m.gender, age: m.age, look: { ...blank().look, hair: m.gender === "male" ? "short" : "long", model: m.id } }) }, h("img", { src: `/v1/toon/models/${m.id}.png`, alt: "", loading: "lazy" }), h("span", {}, m.name))))) : "";
  root.replaceChildren(
    h("p", { class: "lede" }, "Nhân vật lưu ở đây dùng lại được ở mọi video, lần nào cũng cùng một gương mặt."),
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => edit(blank()) }, "➕ Tạo nhân vật")),
    ready, all.length ? h("h4", {}, "Nhân vật của bạn") : "",
    all.length ? h("div", { class: "tn-grid" }, ...all.map((p) => h("div", { class: "panel tn-person" }, portrait(p), h("strong", {}, p.name), h("span", { class: "hint" }, `${NAMES.gender[p.gender]} · ${NAMES.age[p.age]}`),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => edit(structuredClone(p)) }, "Sửa"), h("button", { class: "btn", onclick: async () => { if (confirm(`Xóa nhân vật “${p.name}” khỏi thư viện? Video đã dựng không bị ảnh hưởng.`)) { await api(`/v1/toon/cast/${p.id}`, { method: "DELETE" }); draw(); } } }, "Xóa"))))) : h("p", { class: "empty" }, "Chưa có nhân vật nào được lưu."));
}

export function actsTab(root, options) {
  const lib = options.library;
  const groups = [...new Set(lib.acts.map((a) => a.group))];
  root.replaceChildren(
    h("p", { class: "lede" }, "Những việc nhân vật làm được bằng cả thân người. AI chỉ được chọn trong danh sách này; bạn đổi được ở bước 5 của mỗi video."),
    ...groups.map((g) => h("div", {}, h("h4", {}, g), h("div", { class: "tn-grid" }, ...lib.acts.filter((a) => a.group === g).map((a) => h("figure", { class: "tn-act" }, h("img", { src: `toon/acts/${a.id}.jpg`, alt: "", loading: "lazy" }), h("figcaption", {}, a.name, a.flat ? "" : h("small", {}, "chỉ có ở 3D"))))))),
    h("h4", {}, "Đồ vật cầm được"), h("p", {}, lib.props.map((p) => p.name).join(" · ")),
    h("h4", {}, "Biểu cảm"), h("p", {}, lib.emotions.map((x) => NAMES.emotion[x] ?? x).join(" · ")));
}

const isPlace = (m) => m.kind === "photo";
export async function placesTab(root) {
  const all = (await api("/v1/media")).filter(isPlace);
  const input = h("input", { type: "file", accept: ".jpg,.jpeg,.png,.webp", hidden: true, multiple: true });
  input.addEventListener("change", async () => {
    for (const f of input.files) {
      const name = f.name.startsWith("canh-") ? f.name : `canh-${f.name}`;
      try { await api(`/v1/media/${encodeURIComponent(name)}`, { method: "PUT", body: f }); } catch (e) { toast(`${f.name}: ${e.message}`, "err"); }
    }
    placesTab(root);
  });
  const mine = all.filter((m) => m.name.startsWith("canh-"));
  root.replaceChildren(
    h("p", { class: "lede" }, "Bối cảnh dùng lại được: tranh máy đã vẽ mà bạn giữ lại, hoặc ảnh của bạn. Chọn ở bước 5 của mỗi video thì máy không phải vẽ nữa."),
    h("div", { class: "row" }, input, h("button", { class: "btn primary", onclick: () => input.click() }, "➕ Thêm ảnh bối cảnh")),
    mine.length ? h("div", { class: "tn-grid" }, ...mine.map((m) => h("figure", { class: "tn-act" }, h("img", { src: `/v1/media/${encodeURIComponent(m.name)}/raw`, alt: "", loading: "lazy" }), h("figcaption", {}, m.name.replace(/^canh-/, "").replace(/\.\w+$/, "").slice(0, 40),
      h("button", { class: "btn", onclick: async () => { if (confirm("Xóa bối cảnh này khỏi thư viện?")) { await api(`/v1/media/${encodeURIComponent(m.name)}`, { method: "DELETE" }); placesTab(root); } } }, "Xóa"))))) : h("p", { class: "empty" }, "Chưa có bối cảnh nào. Dựng xong một video, bạn giữ lại tranh nền ở bước 8."));
}
