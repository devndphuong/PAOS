// Xem, duyệt, chọn nơi đăng và đăng một video, tất cả trong một màn (ADR-0078).
import { api, erase, h, intro, pill, postJson, toast } from "./lib.js";

const SHAPE = { "9:16": "bản dọc", "16:9": "bản ngang" };
const PLACE = { shorts: "YouTube Shorts", video: "YouTube video thường", facebook: "Facebook Reels", tiktok: "TikTok (gửi bản nháp)" };
const NAMES = { youtube: "YouTube", facebook: "Facebook", tiktok: "TikTok" };
const STATE = { PLANNED: "info", PRODUCING: "RUNNING", READY: "warn", APPROVED: "ok", SCHEDULED: "ok", PUBLISHING: "RUNNING", PUBLISHED: "ok", NEEDS_ATTENTION: "bad", CANCELLED: "off" };
const POST = { WAITING: ["chờ tới giờ", "info"], SENDING: ["đang gửi", "RUNNING"], CHECKING: ["đang kiểm bài", "RUNNING"], SCHEDULED: ["nền tảng đã giữ giờ", "ok"], HANDED: ["mở TikTok để bấm đăng", "warn"], PUBLISHED: ["đã lên", "ok"], FAILED: ["chưa đăng được", "bad"], UNSURE: ["cần bạn mở xem", "warn"], CANCELLED: ["đã hủy", "off"] };
const when = (iso) => new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });

let draft = null; // những gì đang chọn và đang sửa cho video này
export const isPaused = () => false;
export const refreshMs = 5000;
let drawn = "";
const signature = (r) => JSON.stringify([r.state, r.files, r.posts.map((p) => [p.state, p.error])]);
// Chỉ vẽ lại khi video hoặc bài đăng đổi trạng thái, để không mất chữ đang sửa.
export async function changed() {
  const id = location.hash.split("/")[1];
  if (!id) return true;
  try { return signature(await api(`/v1/contents/${id}/result`)) !== drawn; } catch (e) { return e.message.startsWith("404"); } // mất kết nối thì giữ nguyên màn
}

function begin(r) {
  const wants = { shorts: r.youtube !== "video", video: r.youtube !== "shorts", facebook: true, tiktok: true };
  return {
    id: r.content_id, seen: false, time: "", privacy: "public", kids: r.options.made_for_kids, synthetic: r.options.synthetic,
    texts: structuredClone(r.texts), tab: "youtube",
    picks: Object.fromEntries(Object.entries(r.places).map(([k, p]) => [k, { on: !p.why && wants[k] && (p.planned || p.platform === "youtube"), aspect: p.aspects[0] ?? "" }])),
  };
}

const source = (r, aspect) => r.files[aspect];

function players(r, redo) {
  const shapes = ["9:16", "16:9"].filter((a) => r.files[a]);
  const missing = ["9:16", "16:9"].find((a) => !r.files[a]);
  return h("div", { class: "panel" }, h("h3", {}, "1. Xem video"),
    h("div", { class: "result-videos" }, ...shapes.map((a) => h("figure", { class: a === "9:16" ? "tall" : "wide" },
      h("video", { src: source(r, a), controls: true, preload: "metadata", playsinline: true }),
      h("figcaption", {}, h("b", {}, SHAPE[a]), a === "9:16" ? ": Shorts, Facebook, TikTok " : ": YouTube video thường, TikTok ", h("a", { class: "why", href: source(r, a), download: `${r.title}${a === "9:16" ? "" : " (ngang)"}.mp4` }, "tải về"))))),
    missing && !r.own && ["READY", "APPROVED", "PUBLISHED"].includes(r.state) ? h("div", { class: "row wrap" }, h("span", { class: "hint" }, `Chưa có ${SHAPE[missing]}.`), r.state === "PUBLISHED" ? "" : h("button", { class: "btn", onclick: redo("both") }, `Dựng thêm ${SHAPE[missing]}`)) : "");
}

function checks(r, paint) {
  if (r.state !== "READY") return "";
  const box = h("input", { type: "checkbox", checked: draft.seen });
  box.addEventListener("change", () => { draft.seen = box.checked; paint(); });
  return h("div", { class: "panel" }, h("h3", {}, "2. Kiểm tra"), r.checks.length ? h("ul", {}, ...r.checks.map((x) => h("li", {}, x))) : "",
    h("label", { class: "row big" }, box, h("b", {}, r.checks.length ? "Tôi đã xem video và mọi điều trên đều đạt" : "Tôi đã xem video và thấy đạt")));
}

function places(r, paint) {
  const row = (key) => {
    const p = r.places[key], pick = draft.picks[key];
    const on = h("input", { type: "checkbox", disabled: Boolean(p.why), checked: pick.on && !p.why });
    on.addEventListener("change", () => { pick.on = on.checked; paint(); });
    const shape = p.aspects.length > 1 ? h("select", { "aria-label": `Bản video cho ${PLACE[key]}` }, ...p.aspects.map((a) => h("option", { value: a, selected: a === pick.aspect }, SHAPE[a]))) : h("span", { class: "hint tight" }, p.aspects[0] ? SHAPE[p.aspects[0]] : "");
    if (p.aspects.length > 1) shape.addEventListener("change", () => { pick.aspect = shape.value; });
    return h("div", { class: "place" }, h("label", { class: "row" }, on, h("b", {}, PLACE[key])), h("span", { class: "hint tight" }, p.account), shape, p.why ? pill(p.why, p.why.startsWith("đã có") ? "ok" : "off") : "");
  };
  return h("div", { class: "panel" }, h("h3", {}, "3. Đăng ở đâu, bằng bản nào"), ...Object.keys(PLACE).map(row),
    Object.values(r.places).some((p) => !p.account) ? h("p", { class: "hint" }, "Nối thêm tài khoản ở màn ", h("a", { href: "#publish" }, "Tài khoản và hàng đăng"), ".") : "");
}

const chosen = (r) => Object.keys(PLACE).filter((k) => draft.picks[k].on && !r.places[k].why);

function words(r, paint) {
  const used = [...new Set(chosen(r).map((k) => r.places[k].platform))], names = used.length ? used : Object.keys(NAMES);
  if (!names.includes(draft.tab)) draft.tab = names[0];
  const p = draft.tab, text = draft.texts[p], [most, room] = r.limits[p];
  const field = (label, key, max, rows) => {
    const el = h(rows > 1 ? "textarea" : "input", { rows: String(rows), maxlength: String(max), "aria-label": `${label} ${NAMES[p]}` }); el.value = text[key];
    const count = h("span", { class: "hint tight" }, `${el.value.length}/${max}`);
    el.addEventListener("input", () => { text[key] = el.value; count.textContent = `${el.value.length}/${max}`; });
    return h("div", { class: "field" }, h("label", {}, label, " ", count), el);
  };
  const again = () => { draft.texts[p] = structuredClone(r.auto[p]); paint(); };
  const copy = async () => { try { await navigator.clipboard.writeText(text.caption); toast("Đã chép chú thích"); } catch { toast("Trình duyệt không cho chép", "err"); } };
  return h("div", { class: "panel" }, h("h3", {}, "4. Thông tin bài đăng"), h("p", { class: "hint" }, "PAOS đã viết sẵn từ nội dung video này, riêng cho từng nơi. Bạn sửa được."),
    h("div", { class: "row wrap pick-tabs", role: "tablist" }, ...names.map((n) => h("button", { class: n === p ? "btn primary" : "btn", role: "tab", "aria-selected": String(n === p), onclick: () => { draft.tab = n; paint(); } }, NAMES[n]))),
    p === "tiktok" ? "" : field("Tiêu đề", "title", most, 1), field("Mô tả kèm hashtag", "caption", room, 11),
    h("div", { class: "row wrap" }, h("button", { class: "btn", onclick: again }, "Viết lại tự động"), h("button", { class: "btn", onclick: copy }, "Chép")));
}

function finish(r, refresh) {
  const keys = chosen(r), youtube = keys.some((k) => r.places[k].platform === "youtube");
  const time = h("input", { type: "datetime-local", "aria-label": "Giờ đăng" }); time.value = draft.time; time.addEventListener("input", () => { draft.time = time.value; });
  const who = { public: "Công khai", unlisted: "Ai có liên kết", private: "Riêng tư" };
  const privacy = h("select", { "aria-label": "Ai xem được trên YouTube" }, ...Object.entries(who).map(([k, v]) => h("option", { value: k, selected: k === draft.privacy }, v))); privacy.addEventListener("change", () => { draft.privacy = privacy.value; });
  const tick = (key, label) => { const el = h("input", { type: "checkbox", checked: draft[key] }); el.addEventListener("change", () => { draft[key] = el.checked; }); return h("label", { class: "row" }, el, h("span", {}, label)); };
  const ready = r.state !== "READY" || draft.seen;
  const send = (targets) => async (event) => {
    const at = draft.time ? when(draft.time) : "ngay bây giờ";
    const facts = [targets.includes("facebook") ? "Facebook hiện công khai" : "", youtube && targets.length ? `YouTube: ${who[draft.privacy].toLowerCase()}` : ""].filter(Boolean).join("; ");
    if (targets.length && !confirm(`Đăng "${r.title}" lên:\n${targets.map((k) => `• ${PLACE[k]}, ${SHAPE[draft.picks[k].aspect]}`).join("\n")}\n\nGiờ đăng: ${at}.${facts ? `\n${facts}.` : ""}`)) return;
    const texts = Object.fromEntries([...new Set(targets.map((k) => r.places[k].platform))].map((p) => [p, { title: draft.texts[p].title.trim() || r.title, caption: draft.texts[p].caption.trim() }]));
    event.target.disabled = true;
    try {
      await postJson(`/v1/contents/${r.content_id}/release`, { checked: draft.seen ? r.checks : [], targets: targets.map((k) => ({ place: k, aspect: draft.picks[k].aspect })), texts, publish_at: draft.time ? new Date(draft.time).toISOString() : null, options: { privacy: draft.privacy, made_for_kids: draft.kids, synthetic: draft.synthetic } });
      draft = null; toast(targets.length ? "Đã duyệt và xếp hàng đăng" : "Đã duyệt, chưa đăng"); refresh();
    } catch (e) { toast(e.message, "err"); event.target.disabled = false; }
  };
  return h("div", { class: "panel" }, h("h3", {}, "5. Khi nào đăng"),
    h("div", { class: "field" }, h("label", {}, "Giờ đăng, để trống là đăng ngay"), time), youtube ? h("div", { class: "field" }, h("label", {}, "YouTube: ai xem được"), privacy) : "",
    youtube ? tick("kids", "Nội dung dành cho trẻ em") : "", youtube ? tick("synthetic", "Có hình hoặc tiếng AI trông như thật") : "",
    keys.includes("tiktok") ? h("p", { class: "hint" }, "TikTok: video vào hộp thư, bạn mở ứng dụng TikTok, dán chú thích rồi bấm đăng.") : "",
    ready ? "" : h("p", { class: "hint" }, "Xem video rồi tích ô ở mục 2 để mở các nút này."),
    h("div", { class: "row wrap" }, h("button", { class: "btn primary", disabled: !ready || !keys.length, onclick: send(keys) }, `${r.state === "READY" ? "Duyệt và đăng" : "Đăng"}${keys.length ? ` ${keys.length} nơi` : ""}`),
      r.state === "READY" ? h("button", { class: "btn", disabled: !ready, onclick: send([]) }, "Chỉ duyệt, đăng sau") : ""));
}

function posted(r) {
  if (!r.posts.length) return "";
  return h("div", { class: "panel" }, h("h3", {}, "Bài đã gửi"), ...r.posts.map((p) => h("div", { class: "place" }, h("b", {}, p.place), h("span", { class: "hint tight" }, when(p.publish_at)), pill(...POST[p.state]),
    p.url ? h("a", { class: "btn", href: p.url, target: "_blank", rel: "noopener" }, "Mở bài") : "", p.error ? h("span", { class: "hint tight" }, p.error) : "")),
    h("a", { class: "why", href: "#publish" }, "Quản lý hàng đăng"));
}

export async function render(root, ctx) {
  const back = h("a", { class: "btn", href: "#post" }, "← Mọi video");
  const r = ctx.arg ? await api(`/v1/contents/${ctx.arg}/result`).catch((e) => { if (e.message.startsWith("404")) return null; throw e; }) : null;
  if (!r) { root.replaceChildren(...intro("Xem và đăng", "Không có video này ở kênh đang chọn, hoặc nó đã bị xóa."), back); return; }
  drawn = signature(r);
  if (draft?.id !== r.content_id) draft = begin(r);
  const redo = (youtube) => async () => { try { await postJson(`/v1/contents/${r.content_id}/decide`, { action: "retry", youtube }); draft = null; toast("Đang dựng lại, xong sẽ có thông báo"); ctx.refresh(); } catch (e) { toast(e.message, "err"); } };
  const again = () => confirm(`Dựng lại "${r.title}" từ đầu?`) && redo("")();
  const box = h("div"), open = ["READY", "APPROVED", "SCHEDULED", "PUBLISHING", "PUBLISHED"].includes(r.state) && Object.keys(r.files).length > 0;
  const left = h("div", {}, ...(open ? [players(r, redo), posted(r)] : [h("div", { class: "panel" }, h("p", {}, r.error || "Video chưa dựng xong. Màn này tự hiện video khi có."))]));
  const right = h("div");
  const free = open && Object.values(r.places).some((p) => !p.why);
  // Chỉ vẽ lại cột phải: video đang xem ở cột trái không bị dừng.
  const paint = () => { if (open) right.replaceChildren(checks(r, paint), ...(free || r.state === "READY" ? [places(r, paint), words(r, paint), finish(r, ctx.refresh)] : [places(r, paint)])); };
  paint();
  box.append(h("div", { class: "row between" }, h("h2", {}, r.title), back),
    h("div", { class: "row wrap", style: "margin-bottom:12px" }, pill(r.label, STATE[r.state]),
      !r.own && ["READY", "APPROVED", "NEEDS_ATTENTION", "CANCELLED"].includes(r.state) ? h("button", { class: "btn", onclick: again }, "Dựng lại") : "",
      r.own || r.lesson || !["READY", "APPROVED", "NEEDS_ATTENTION"].includes(r.state) ? "" : h("a", { class: "btn", href: `#manager/edit-${r.content_id}` }, "Sửa lời"),
      h("button", { class: "btn danger", onclick: () => erase(`/v1/contents/${r.content_id}`, `Xóa video "${r.title}" cùng mọi tệp đã dựng?`, () => { location.hash = "post"; }) }, "Xóa")),
    h("div", { class: "result" }, left, right));
  root.replaceChildren(box);
}
