// Đăng bài: nối tài khoản của kênh, hàng chờ, bài đã lên (ADR-0072).
import { useBrand } from "./brands.js";
import { api, brandNow, empty, erase, h, intro, pill, postJson, table, toast } from "./lib.js";

const NAMES = { youtube: "YouTube", facebook: "Facebook", tiktok: "TikTok" };
const STATE = { WAITING: ["chờ tới giờ", "info"], SENDING: ["đang gửi", "RUNNING"], CHECKING: ["đang kiểm bài", "RUNNING"], SCHEDULED: ["nền tảng đã giữ giờ", "ok"], HANDED: ["chờ bạn đăng trong TikTok", "warn"], PUBLISHED: ["đã lên", "ok"], FAILED: ["chưa đăng được", "bad"], UNSURE: ["cần bạn mở xem", "warn"], CANCELLED: ["đã hủy", "info"] };
const TALL = "9:16", WIDE = "16:9";
export const placeName = (p) => p.platform !== "youtube" ? NAMES[p.platform] : p.aspect === TALL ? "YouTube Shorts" : "YouTube video ngang";
const when = (iso) => new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });
let typing = false;
export const isPaused = () => typing;

// Các bước và liên kết do máy chủ đưa (social_guide.py); người dùng tự đăng nhập và đồng ý ở đó.
const steps = (guide) => h("ol", {}, ...guide.map(({ text, page }) => h("li", { style: "margin-bottom:8px" }, text, page ? [" ", h("a", { href: page, target: "_blank", rel: "noopener" }, "Mở trang này")] : "")));

/** Tệp Google vừa tải, PAOS tự thấy: một lần bấm là cất mã rồi mở trang cho phép. */
function foundFiles(files, connect) {
  const use = (f) => async () => { try { await postJson("/v1/social/youtube/file", { file: f.file }); await connect(); } catch (e) { toast(e.message, "err"); } };
  return h("div", { class: "field" }, h("p", {}, "PAOS thấy tệp bạn tải từ Google:"), ...files.slice(0, 3).map((f, i) => h("div", { style: "margin:8px 0" },
    h("button", { class: i ? "btn" : "btn primary", onclick: use(f) }, i ? "Dùng tệp này và nối" : "Dùng tệp mới nhất và nối"), h("div", { class: "hint" }, `Dự án ${f.project || "không rõ tên"}, tải lúc ${when(f.at)}, ở ${f.folder}`))));
}

function keys(platform, refresh) {
  const id = h("input", { "aria-label": "Mã ứng dụng", placeholder: platform === "tiktok" ? "Client key" : platform === "facebook" ? "App ID" : "Client ID", autocomplete: "off" });
  const secret = h("input", { type: "password", "aria-label": "Khóa ứng dụng", placeholder: "Secret", autocomplete: "off" });
  const store = async (app_id, key) => {
    try { await postJson(`/v1/social/${platform}/app`, { app_id: app_id.trim(), secret: key.trim() }); secret.value = ""; typing = false; toast("Đã cất vào kho mật khẩu của Windows"); refresh(); } catch (e) { toast(e.message, "err"); }
  };
  const file = h("input", { type: "file", accept: ".json,application/json", "aria-label": "Tệp JSON tải từ Google" });
  file.addEventListener("change", async () => {
    try {
      const { installed } = JSON.parse(await file.files[0].text());
      if (!installed?.client_id) { toast("Tệp này không phải client loại Desktop app", "err"); return; }
      await store(installed.client_id, installed.client_secret);
      toast("Xong. Bạn nên xóa tệp JSON vừa tải, PAOS không cần nữa");
    } catch { toast("Không đọc được tệp này", "err"); }
  });
  const byHand = h("div", { class: "row wrap", oninput: () => { typing = true; } }, id, secret, h("button", { class: "btn", onclick: () => store(id.value, secret.value) }, "Lưu mã ứng dụng"));
  return platform === "youtube" ? h("div", {}, h("div", { class: "field" }, h("label", {}, "Tệp JSON tải từ Google"), file), h("details", {}, h("summary", {}, "Hoặc dán bằng tay"), byHand)) : byHand;
}

function facebookToken(refresh) {
  const token = h("input", { type: "password", "aria-label": "Token người dùng Facebook", placeholder: "Dán token người dùng", autocomplete: "off" }), list = h("div");
  const find = async () => {
    try {
      const { pages } = await postJson("/v1/social/facebook/pages", { token: token.value });
      list.replaceChildren(...(pages.length ? pages.map((p) => h("button", { class: "btn", onclick: async () => {
        try { await postJson("/v1/social/facebook/pages", { token: token.value, page_id: p.id }); token.value = ""; typing = false; toast(`Đã nối ${p.name}`); refresh(); } catch (e) { toast(e.message, "err"); }
      } }, `Nối ${p.name}`)) : [empty("Token này không quản lý Trang nào được phép đăng")]));
    } catch (e) { toast(e.message, "err"); }
  };
  return h("div", { oninput: () => { typing = true; } }, h("div", { class: "row wrap" }, token, h("button", { class: "btn", onclick: find }, "Tìm Trang")), list);
}

/** Mỗi kênh là một cụm: nhìn cả các cụm một lúc để không nối nhầm tài khoản. */
function clusters(channels) {
  const open = channels.filter((c) => c.state === "ACTIVE");
  const cell = (c, p) => { const a = c.accounts.find((x) => x.platform === p); return h("td", {}, a ? pill(a.state === "CONNECTED" ? a.handle : `${a.handle}: nối lại`, a.state === "CONNECTED" ? "ok" : "bad") : pill("chưa nối", "off")); };
  return h("div", { class: "panel" }, h("h3", {}, "Các cụm kênh"), h("p", { class: "hint" }, "Mỗi kênh là một cụm gồm một tài khoản YouTube, một Trang Facebook và một tài khoản TikTok. Mã ứng dụng chỉ cần khai một lần cho mọi cụm."),
    table(["Kênh", ...Object.values(NAMES), ""], open.map((c) => h("tr", {}, h("td", {}, h("b", {}, c.name)), ...Object.keys(NAMES).map((p) => cell(c, p)),
      h("td", {}, c.brand_id === brandNow() ? pill("đang chọn", "info") : h("button", { class: "btn", onclick: () => useBrand(c.brand_id) }, "Chọn kênh này"))))));
}

function account(platform, data, refresh, name) {
  const mine = data.accounts.find((a) => a.platform === platform), ready = data.apps[platform];
  const link = async () => { try { const { url } = await postJson(`/v1/social/${platform}/connect`, {}); window.open(url, "_blank", "noopener"); toast("Đăng nhập ở trang vừa mở, xong quay lại đây"); } catch (e) { toast(e.message, "err"); } };
  const off = async () => { if (!confirm(`Ngắt ${NAMES[platform]} "${mine.handle}" khỏi kênh này? Token bị xóa khỏi máy.`)) return; try { await api(`/v1/social/accounts/${mine.account_id}`, { method: "DELETE" }); refresh(); } catch (e) { toast(e.message, "err"); } };
  const test = async () => { try { const { name } = await postJson(`/v1/social/accounts/${mine.account_id}/check`, {}); toast(`Nối tốt: ${name}`); } catch (e) { toast(e.message, "err"); refresh(); } };
  return h("div", { class: "where" }, h("b", {}, NAMES[platform]), " ", mine ? pill(mine.state === "CONNECTED" ? mine.handle : `${mine.handle}: cần nối lại`, mine.state === "CONNECTED" ? "ok" : "bad") : pill("chưa nối", "info"),
    h("div", { class: "row wrap", style: "margin:8px 0" }, platform !== "facebook" && ready ? h("button", { class: "btn primary", onclick: link }, mine ? "Nối lại" : `Nối vào “${name}”`) : "", mine ? h("button", { class: "btn", onclick: test }, "Kiểm tra") : "", mine ? h("button", { class: "btn danger", onclick: off }, "Ngắt") : ""),
    platform === "youtube" && data.found.length ? foundFiles(data.found, async () => { await link(); refresh(); }) : "",
    h("details", { open: !mine && !ready && !(platform === "youtube" && data.found.length) }, h("summary", {}, ready ? "Đã có mã ứng dụng. Xem lại cách làm" : "Cách nối, làm một lần cho mọi kênh"), steps(data.guide[platform]), keys(platform, refresh)),
    platform === "facebook" ? facebookToken(refresh) : "");
}

function row(p, refresh) {
  const act = (action, ask) => async () => { if (ask && !confirm(ask)) return; try { await postJson(`/v1/publications/${p.publication_id}/${action}`, {}); refresh(); } catch (e) { toast(e.message, "err"); } };
  const copy = async () => { try { await navigator.clipboard.writeText(p.caption); toast("Đã chép chú thích, mở TikTok và dán vào"); } catch { toast("Trình duyệt không cho chép", "err"); } };
  return h("tr", {}, h("td", {}, p.title), h("td", {}, placeName(p)), h("td", {}, when(p.publish_at)),
    h("td", {}, pill(...STATE[p.state]), p.error ? h("div", { class: "hint" }, p.error) : "", ""),
    h("td", {}, h("div", { class: "row wrap" }, p.url ? h("a", { class: "btn", href: p.url, target: "_blank", rel: "noopener" }, "Mở bài") : "",
      p.state === "HANDED" ? h("button", { class: "btn", onclick: copy }, "Chép chú thích") : "",
      ["FAILED", "UNSURE"].includes(p.state) ? h("button", { class: "btn", onclick: act("retry") }, "Thử lại") : "",
      ["WAITING", "FAILED", "UNSURE"].includes(p.state) ? h("button", { class: "btn danger", onclick: act("cancel", "Hủy bài này?") }, "Hủy") : "",
      ["FAILED", "CANCELLED"].includes(p.state) ? h("button", { class: "btn danger", onclick: () => erase(`/v1/publications/${p.publication_id}`, `Xóa bài "${p.title}" khỏi danh sách? Video vẫn còn.`, refresh) }, "Xóa") : "")));
}

export async function render(root, ctx) {
  const [data, posts, channels] = await Promise.all([api("/v1/social"), api("/v1/publications"), api("/v1/channels")]);
  const name = channels.find((c) => c.brand_id === brandNow())?.name ?? "";
  root.replaceChildren(...intro("Đăng bài", "Tài khoản và hàng chờ của kênh đang làm việc. PAOS chỉ báo “đã lên” khi đọc lại được bài trên nền tảng."),
    h("div", { class: "row", style: "margin-bottom:12px" }, h("a", { class: "btn primary", href: "#post" }, "Đăng video có sẵn")),
    clusters(channels),
    h("div", { class: "panel" }, h("h3", {}, `Tài khoản của “${name}”`), ...Object.keys(NAMES).map((p) => account(p, data, ctx.refresh, name))),
    h("div", { class: "panel" }, h("h3", {}, "Hàng chờ và bài đã đăng"), posts.length ? table(["Nội dung", "Nơi đăng", "Giờ đăng", "Trạng thái", ""], posts.slice().reverse().map((p) => row(p, ctx.refresh))) : empty("Chưa có bài nào. Duyệt video ở màn AI Manager rồi bấm Đăng.")));
}
export const refreshMs = 8000;

/** Chọn đăng YouTube thành Shorts, video ngang hoặc cả hai, trong các khung đã dựng (ADR-0074). */
export function youtubePick(content) {
  const own = content.variants.find((v) => v.platform === "youtube");
  if (!own) return null;
  const made = content.body.aspects ?? [own.aspect], chosen = content.body.youtube || (own.aspect === WIDE && made.length < 2 ? "video" : made.length < 2 ? "shorts" : "both");
  const box = (shape, aspect, text) => { const el = h("input", { type: "checkbox", value: shape }); el.checked = made.includes(aspect) && (chosen === "both" || chosen === shape); el.disabled = !made.includes(aspect); return [el, h("label", { class: "row" }, el, h("span", {}, made.includes(aspect) ? text : `${text}: chưa dựng khung này`))]; };
  const [short, shortRow] = box("shorts", TALL, "Shorts (khung dọc)"), [wide, wideRow] = box("video", WIDE, "Video thường (khung ngang)");
  return { el: h("fieldset", {}, h("legend", {}, "Đăng lên YouTube dạng nào"), shortRow, wideRow), value: () => short.checked && wide.checked ? "both" : short.checked ? "shorts" : wide.checked ? "video" : "", onlyOne: made.length < 2 };
}

/** Hộp đăng dưới một nội dung đã duyệt. Bấm nút ở đây chính là lời đồng ý đăng. */
export function publishBox(content, accounts, refresh) {
  const live = Object.fromEntries(accounts.filter((a) => a.state === "CONNECTED").map((a) => [a.platform, a.handle]));
  const places = content.variants.map((v) => v.platform), able = places.filter((p) => live[p]);
  if (!able.length) return h("a", { class: "btn", href: "#publish" }, "Nối tài khoản để đăng");
  const picks = able.map((p) => h("input", { type: "checkbox", value: p, checked: true }));
  const time = h("input", { type: "datetime-local", "aria-label": "Giờ đăng" });
  const privacy = h("select", { "aria-label": "Ai xem được trên YouTube" }, ...Object.entries({ public: "Công khai", unlisted: "Ai có liên kết", private: "Riêng tư" }).map(([k, v]) => h("option", { value: k }, v)));
  const kids = h("input", { type: "checkbox" }), synthetic = h("input", { type: "checkbox" });
  const shape = able.includes("youtube") ? youtubePick(content) : null;
  const line = (box, text) => h("label", { class: "row" }, box, h("span", {}, text));
  const go = async () => {
    const platforms = picks.filter((b) => b.checked).map((b) => b.value);
    if (!platforms.length) return;
    const youtube = platforms.includes("youtube") ? shape.value() : "";
    if (platforms.includes("youtube") && !youtube) { toast("Chọn Shorts, video ngang hoặc cả hai", "err"); return; }
    const where = platforms.map((p) => `${p === "youtube" ? { both: "YouTube Shorts và video ngang", shorts: "YouTube Shorts", video: "YouTube video ngang" }[youtube] : NAMES[p]} (${live[p]})`).join(", "), at = time.value ? when(time.value) : "ngay bây giờ";
    if (!confirm(`Đăng "${content.title}" lên ${where}, ${at}?`)) return;
    try {
      await postJson(`/v1/contents/${content.content_id}/publish`, { platforms, youtube, publish_at: time.value ? new Date(time.value).toISOString() : null, options: { privacy: privacy.value, made_for_kids: kids.checked, synthetic: synthetic.checked } });
      toast("Đã xếp hàng. Theo dõi ở màn Đăng bài"); refresh();
    } catch (e) { toast(e.message, "err"); }
  };
  return h("details", {}, h("summary", { class: "btn primary" }, "Đăng"), ...picks.map((b) => line(b, `${NAMES[b.value]}: ${live[b.value]}${b.value === "tiktok" ? " (gửi bản nháp)" : ""}`)), shape ? shape.el : "",
    h("div", { class: "field" }, h("label", {}, "Giờ đăng, để trống là đăng ngay"), time), able.includes("youtube") ? h("div", { class: "field" }, h("label", {}, "YouTube: ai xem được"), privacy) : "",
    able.includes("youtube") ? line(kids, "Nội dung dành cho trẻ em") : "", able.includes("youtube") ? line(synthetic, "Có hình hoặc tiếng AI trông như thật") : "", h("button", { class: "btn primary", onclick: go }, "Đăng hoặc hẹn giờ"));
}
