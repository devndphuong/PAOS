// Đăng video có sẵn: chọn tệp, điền thông tin, chọn nơi đăng (ADR-0075). Không qua AI Manager.
import { api, brandNow, erase, h, intro, pill, postJson, toast } from "./lib.js";

const TARGETS = { shorts: ["youtube", "YouTube Shorts"], video: ["youtube", "YouTube video thường"], facebook: ["facebook", "Facebook Reels"], tiktok: ["tiktok", "TikTok (gửi bản nháp)"] };
const PLACES = { youtube: "YouTube", facebook: "Facebook", tiktok: "TikTok" };
const LIMIT = { youtube: [100, 5000], facebook: [255, 5000], tiktok: [2200, 2200] };
const clean = () => ({ videos: [], picks: {}, title: "", description: "", tags: "", each: {}, time: "", privacy: "public", kids: false, synthetic: false });
let draft = clean(), owner = "", busy = "", redraw = () => {};
export const isPaused = () => true; // đang điền thì không vẽ lại
export const refreshMs = 0;

const tall = (v) => v.height >= v.width;
const shape = (v) => `${tall(v) ? "khung dọc" : "khung ngang"} ${v.width}×${v.height}, ${Math.floor(v.seconds / 60)}:${String(Math.round(v.seconds % 60)).padStart(2, "0")}`;
/** Lý do chưa đăng được tới một nơi; rỗng là được. */
const blocked = (key, live) => !live[TARGETS[key][0]] ? "chưa nối tài khoản" : !draft.videos.length ? "chọn video trước" : draft.videos.some((v) => !v.places[key]) ? "" : draft.videos[0].places[key];

function add(video) {
  if (draft.videos.some((v) => v.id === video.id)) { toast("Video này đã chọn rồi", "err"); return; }
  draft.videos = [...draft.videos.filter((v) => tall(v) !== tall(video)), video]; // mỗi khung một bản
  if (!draft.title && video.name) draft.title = video.name.replace(/\.[^.]+$/, "").slice(0, 100);
}

/** Tải lên kèm phần trăm: video lớn mà im lặng thì không biết còn chạy hay không. */
function send(file, show) {
  return new Promise((done, fail) => {
    const ask = new XMLHttpRequest();
    ask.open("PUT", `/v1/own-videos/${encodeURIComponent(file.name)}`);
    ask.upload.onprogress = (e) => show(e.lengthComputable ? Math.round((e.loaded / e.total) * 100) : 0);
    ask.onload = () => { let body = {}; try { body = JSON.parse(ask.responseText); } catch { /* lỗi không có nội dung */ } if (ask.status < 300) done(body); else fail(new Error(body.detail ?? `Lỗi ${ask.status}`)); };
    ask.onerror = () => fail(new Error("Mất kết nối khi đang nhận video"));
    ask.send(file);
  });
}

function chooser() {
  const file = h("input", { type: "file", accept: "video/*,.mkv", multiple: true, "aria-label": "Video trên máy", disabled: Boolean(busy) });
  file.addEventListener("change", async () => {
    for (const one of [...file.files].slice(0, 2)) {
      try { busy = `Đang nhận ${one.name}`; redraw(); add(await send(one, (n) => { const el = document.getElementById("post-busy"); if (el) el.textContent = n < 100 ? `${busy}: ${n}%` : `${busy}: đang kiểm tra`; })); } catch (e) { toast(e.message, "err"); }
    }
    busy = ""; redraw();
  });
  const list = h("div");
  const shelf = h("details", {}, h("summary", {}, "Hoặc chọn video đã có trong PAOS"), list);
  shelf.addEventListener("toggle", async () => {
    if (!shelf.open || list.childElementCount) return;
    const rows = await api("/v1/own-videos").catch(() => []);
    const pick = (v) => async () => { try { add({ name: v.name, ...(v.places ? v : await api(`/v1/own-videos/${v.id}`)) }); redraw(); } catch (e) { toast(e.message, "err"); } };
    list.replaceChildren(...(rows.length ? rows.map((v) => h("div", { class: "row wrap", style: "margin:6px 0" }, h("button", { class: "btn", onclick: pick(v) }, "Chọn"), h("button", { class: "btn danger", onclick: () => erase(`/v1/own-videos/${v.id}`, `Xóa video "${v.name}"?`, () => { draft.videos = draft.videos.filter((x) => x.id !== v.id); redraw(); }) }, "Xóa"), h("span", {}, v.name), pill(v.made ? "PAOS dựng" : "bạn tải lên", "info"), h("span", { class: "hint" }, new Date(v.at).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" })))) : [h("p", { class: "hint" }, "Kênh này chưa có video nào.")]));
  });
  const shown = draft.videos.map((v) => h("div", { class: "where" }, h("div", { class: "row wrap" }, h("b", {}, v.name || "Video"), pill(shape(v), "info"), h("button", { class: "btn", onclick: () => { draft.videos = draft.videos.filter((x) => x !== v); redraw(); } }, "Bỏ chọn")),
    h("video", { src: `/v1/own-videos/${v.id}/raw`, controls: true, preload: "metadata", style: `max-height:${tall(v) ? 320 : 220}px;max-width:100%;border-radius:10px;margin-top:8px` })));
  return h("div", { class: "panel" }, h("h3", {}, "1. Video"), h("p", { class: "hint" }, "Chọn một video, hoặc hai bản của cùng nội dung: một dọc, một ngang. Nhận MP4, MOV, M4V, MKV."),
    busy ? h("p", { id: "post-busy" }, busy) : file, ...shown, shelf);
}

function where(live) {
  const rows = Object.entries(TARGETS).map(([key, [, name]]) => {
    const why = blocked(key, live), el = h("input", { type: "checkbox", disabled: Boolean(why) });
    el.checked = !why && draft.picks[key] !== false;
    el.addEventListener("change", () => { draft.picks[key] = el.checked; redraw(); });
    return h("label", { class: "row" }, el, h("span", {}, name, live[TARGETS[key][0]] ? ` · ${live[TARGETS[key][0]]}` : ""), why ? h("span", { class: "hint" }, why) : "");
  });
  return h("div", { class: "panel" }, h("h3", {}, "3. Đăng ở đâu"), ...rows,
    Object.keys(PLACES).some((p) => !live[p]) ? h("p", { class: "hint" }, "Nối thêm tài khoản ở màn ", h("a", { href: "#publish" }, "Đăng bài"), ".") : "");
}
const chosen = (live) => Object.keys(TARGETS).filter((k) => !blocked(k, live) && draft.picks[k] !== false);

function text(label, key, max, rows = 1, holder = draft) {
  const el = h(rows > 1 ? "textarea" : "input", { rows: String(rows), maxlength: String(max), "aria-label": label }); el.value = holder[key] ?? "";
  const count = h("div", { class: "hint" }), tell = () => { count.textContent = `${el.value.length}/${max}`; };
  el.addEventListener("input", () => { holder[key] = el.value; tell(); }); tell();
  return h("div", { class: "field" }, h("label", {}, label), el, count);
}

function words(live) {
  const places = [...new Set(chosen(live).map((k) => TARGETS[k][0]))];
  return h("div", { class: "panel" }, h("h3", {}, "2. Thông tin bài đăng"), text("Tiêu đề", "title", 100), text("Mô tả", "description", 4500, 6),
    h("div", { class: "field" }, h("label", {}, "Hashtag, cách nhau bằng dấu cách"), (() => { const el = h("input", { maxlength: "500", placeholder: "hoctiengnhat tiengnhatgiaotiep", "aria-label": "Hashtag" }); el.value = draft.tags; el.addEventListener("input", () => { draft.tags = el.value; }); return el; })()),
    places.length > 1 ? h("details", {}, h("summary", {}, "Viết riêng cho từng nơi (không bắt buộc)"), ...places.map((p) => { const own = (draft.each[p] ??= { title: "", description: "" }); return h("fieldset", {}, h("legend", {}, PLACES[p]), p === "tiktok" ? "" : text("Tiêu đề riêng", "title", LIMIT[p][0], 1, own), text("Mô tả riêng", "description", LIMIT[p][1], 3, own)); })) : "");
}

function finish(live) {
  const time = h("input", { type: "datetime-local", "aria-label": "Giờ đăng" }); time.value = draft.time; time.addEventListener("input", () => { draft.time = time.value; });
  const privacy = h("select", { "aria-label": "Ai xem được trên YouTube" }, ...Object.entries({ public: "Công khai", unlisted: "Ai có liên kết", private: "Riêng tư" }).map(([k, v]) => h("option", { value: k, selected: draft.privacy === k }, v))); privacy.addEventListener("change", () => { draft.privacy = privacy.value; });
  const tick = (key, label) => { const el = h("input", { type: "checkbox" }); el.checked = draft[key]; el.addEventListener("change", () => { draft[key] = el.checked; }); return h("label", { class: "row" }, el, h("span", {}, label)); };
  const targets = chosen(live), youtube = targets.some((t) => TARGETS[t][0] === "youtube");
  const go = h("button", { class: "btn primary", disabled: !targets.length || Boolean(busy) }, "Đăng");
  go.addEventListener("click", async () => {
    if (!draft.title.trim()) { toast("Điền tiêu đề trước", "err"); return; }
    const names = targets.map((t) => TARGETS[t][1]).join(", "), at = draft.time ? new Date(draft.time).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" }) : "ngay bây giờ";
    const open = [targets.includes("facebook") ? "Facebook hiện công khai" : "", youtube ? `YouTube: ${privacy.selectedOptions[0].textContent.toLowerCase()}` : ""].filter(Boolean).join("; ");
    if (!confirm(`Đăng "${draft.title.trim()}" lên ${names}, ${at}?${open ? `\n${open}.` : ""}`)) return;
    const each = Object.fromEntries(Object.entries(draft.each).filter(([p, x]) => targets.some((t) => TARGETS[t][0] === p) && (x.title.trim() || x.description.trim())));
    go.disabled = true;
    try {
      await postJson("/v1/own-posts", { videos: draft.videos.map((v) => v.id), targets, title: draft.title.trim(), description: draft.description.trim(), tags: draft.tags.split(/[\s,#]+/).filter(Boolean).slice(0, 30), each, publish_at: draft.time ? new Date(draft.time).toISOString() : null, options: { privacy: draft.privacy, made_for_kids: draft.kids, synthetic: draft.synthetic } });
      draft = clean(); toast("Đã xếp hàng đăng"); location.hash = "publish";
    } catch (e) { toast(e.message, "err"); go.disabled = false; }
  });
  return h("div", { class: "panel" }, h("h3", {}, "4. Khi nào"), h("div", { class: "field" }, h("label", {}, "Giờ đăng, để trống là đăng ngay"), time),
    youtube ? h("div", { class: "field" }, h("label", {}, "YouTube: ai xem được"), privacy) : "", youtube ? tick("kids", "Nội dung dành cho trẻ em") : "", youtube ? tick("synthetic", "Có hình hoặc tiếng AI trông như thật") : "",
    targets.includes("tiktok") ? h("p", { class: "hint" }, "TikTok: video vào hộp thư, bạn mở ứng dụng TikTok, dán chú thích rồi bấm đăng.") : "", go);
}

export async function render(root) {
  if (owner !== brandNow()) { draft = clean(); owner = brandNow(); } // đổi kênh thì không mang bản nháp theo
  const [social, channels] = await Promise.all([api("/v1/social"), api("/v1/channels")]);
  const live = Object.fromEntries(social.accounts.filter((a) => a.state === "CONNECTED").map((a) => [a.platform, a.handle]));
  const name = channels.find((c) => c.brand_id === brandNow())?.name ?? "";
  const box = h("div"); // khung chính chuyển con ra khỏi `root`, nên vẽ lại trong hộp của mình
  const paint = () => box.replaceChildren(...intro("Đăng video", `Đăng thẳng video có sẵn lên kênh ${name}, không cần giao việc cho AI Manager.`), chooser(), words(live), where(live), finish(live));
  redraw = () => { if (box.isConnected) paint(); };
  paint();
  root.replaceChildren(box);
}
