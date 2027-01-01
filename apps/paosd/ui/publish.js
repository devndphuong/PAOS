// Đăng bài: nối tài khoản của kênh, hàng chờ, bài đã lên (ADR-0072).
import { api, empty, h, intro, pill, postJson, table, toast } from "./lib.js";

const NAMES = { youtube: "YouTube", facebook: "Facebook", tiktok: "TikTok" };
const STATE = { WAITING: ["chờ tới giờ", "info"], SENDING: ["đang gửi", "RUNNING"], CHECKING: ["đang kiểm bài", "RUNNING"], SCHEDULED: ["nền tảng đã giữ giờ", "ok"], HANDED: ["chờ bạn đăng trong TikTok", "warn"], PUBLISHED: ["đã lên", "ok"], FAILED: ["chưa đăng được", "bad"], UNSURE: ["cần bạn mở xem", "warn"], CANCELLED: ["đã hủy", "info"] };
const when = (iso) => new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });
let typing = false;
export const isPaused = () => typing;

const STEPS = {
  youtube: ["Mở console.cloud.google.com, tạo một dự án, bật “YouTube Data API v3”.", "Ở “Google Auth Platform”, chọn đối tượng “External”, rồi bấm “Publish app”. Để ở chế độ thử thì cứ 7 ngày phải nối lại.", "Tạo client loại “Desktop app”, dán Client ID và Client secret vào đây.", "Bấm Nối. Google sẽ báo app chưa xác minh: đó là app của chính bạn."],
  tiktok: ["Mở developers.tiktok.com, tạo app, thêm “Login Kit” và “Content Posting API”.", `Khai địa chỉ trả về: ${location.protocol}//127.0.0.1:*/oauth/tiktok/callback/`, "Xin quyền user.info.basic và video.upload, thêm tài khoản của bạn vào nhóm thử.", "Dán Client key và Client secret, rồi bấm Nối.", "TikTok chỉ cho gửi bản nháp vào Hộp thư: bạn mở TikTok, viết chú thích và bấm đăng."],
  facebook: ["Mở developers.facebook.com, tạo app loại Business, chuyển app sang “Live”. App còn ở chế độ phát triển thì bài chỉ người trong app thấy.", "Ở “Graph API Explorer”, chọn app, xin ba quyền pages_show_list, pages_read_engagement, pages_manage_posts, lấy token người dùng.", "Dán App ID và App secret để token dùng được lâu dài, rồi dán token và chọn Trang."],
};

function keys(platform, refresh) {
  const id = h("input", { "aria-label": "Mã ứng dụng", placeholder: platform === "tiktok" ? "Client key" : platform === "facebook" ? "App ID" : "Client ID", autocomplete: "off" });
  const secret = h("input", { type: "password", "aria-label": "Khóa ứng dụng", placeholder: "Secret", autocomplete: "off" });
  const save = async () => {
    try { await postJson(`/v1/social/${platform}/app`, { app_id: id.value.trim(), secret: secret.value.trim() }); secret.value = ""; typing = false; toast("Đã cất vào kho mật khẩu của Windows"); refresh(); } catch (e) { toast(e.message, "err"); }
  };
  return h("div", { class: "row wrap", oninput: () => { typing = true; } }, id, secret, h("button", { class: "btn", onclick: save }, "Lưu mã ứng dụng"));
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

function account(platform, data, refresh) {
  const mine = data.accounts.find((a) => a.platform === platform), ready = data.apps[platform];
  const link = async () => { try { const { url } = await postJson(`/v1/social/${platform}/connect`, {}); window.open(url, "_blank", "noopener"); toast("Đăng nhập ở trang vừa mở, xong quay lại đây"); } catch (e) { toast(e.message, "err"); } };
  const off = async () => { if (!confirm(`Ngắt ${NAMES[platform]} "${mine.handle}" khỏi kênh này? Token bị xóa khỏi máy.`)) return; try { await api(`/v1/social/accounts/${mine.account_id}`, { method: "DELETE" }); refresh(); } catch (e) { toast(e.message, "err"); } };
  return h("div", { class: "where" }, h("b", {}, NAMES[platform]), " ", mine ? pill(mine.state === "CONNECTED" ? mine.handle : `${mine.handle}: cần nối lại`, mine.state === "CONNECTED" ? "ok" : "bad") : pill("chưa nối", "info"),
    h("div", { class: "row wrap", style: "margin:8px 0" }, platform !== "facebook" && ready ? h("button", { class: "btn primary", onclick: link }, mine ? "Nối lại" : "Nối") : "", mine ? h("button", { class: "btn danger", onclick: off }, "Ngắt") : ""),
    h("details", { open: !mine && !ready }, h("summary", {}, ready ? "Đã có mã ứng dụng. Xem lại cách làm" : "Cách nối, làm một lần cho mọi kênh"), h("ol", {}, ...STEPS[platform].map((s) => h("li", {}, s))), keys(platform, refresh)),
    platform === "facebook" ? facebookToken(refresh) : "");
}

function row(p, refresh) {
  const act = (action, ask) => async () => { if (ask && !confirm(ask)) return; try { await postJson(`/v1/publications/${p.publication_id}/${action}`, {}); refresh(); } catch (e) { toast(e.message, "err"); } };
  return h("tr", {}, h("td", {}, p.title), h("td", {}, NAMES[p.platform]), h("td", {}, when(p.publish_at)),
    h("td", {}, pill(...STATE[p.state]), p.error ? h("div", { class: "hint" }, p.error) : "", p.state === "HANDED" ? h("div", { class: "hint" }, "Chú thích chép ở màn AI Manager.") : ""),
    h("td", {}, h("div", { class: "row wrap" }, p.url ? h("a", { class: "btn", href: p.url, target: "_blank", rel: "noopener" }, "Mở bài") : "",
      ["FAILED", "UNSURE"].includes(p.state) ? h("button", { class: "btn", onclick: act("retry") }, "Thử lại") : "",
      ["WAITING", "FAILED", "UNSURE"].includes(p.state) ? h("button", { class: "btn danger", onclick: act("cancel", "Hủy bài này?") }, "Hủy") : "")));
}

export async function render(root, ctx) {
  const [data, posts] = await Promise.all([api("/v1/social"), api("/v1/publications")]);
  root.replaceChildren(...intro("Đăng bài", "Tài khoản và hàng chờ của kênh đang làm việc. PAOS chỉ báo “đã lên” khi đọc lại được bài trên nền tảng."),
    h("div", { class: "panel" }, h("h3", {}, "Tài khoản của kênh"), ...Object.keys(NAMES).map((p) => account(p, data, ctx.refresh))),
    h("div", { class: "panel" }, h("h3", {}, "Hàng chờ và bài đã đăng"), posts.length ? table(["Nội dung", "Nơi đăng", "Giờ đăng", "Trạng thái", ""], posts.slice().reverse().map((p) => row(p, ctx.refresh))) : empty("Chưa có bài nào. Duyệt video ở màn AI Manager rồi bấm Đăng.")));
}
export const refreshMs = 8000;

/** Hộp đăng dưới một nội dung đã duyệt. Bấm nút ở đây chính là lời đồng ý đăng. */
export function publishBox(content, accounts, refresh) {
  const live = Object.fromEntries(accounts.filter((a) => a.state === "CONNECTED").map((a) => [a.platform, a.handle]));
  const places = content.variants.map((v) => v.platform), able = places.filter((p) => live[p]);
  if (!able.length) return h("a", { class: "btn", href: "#publish" }, "Nối tài khoản để đăng");
  const picks = able.map((p) => h("input", { type: "checkbox", value: p, checked: true }));
  const time = h("input", { type: "datetime-local", "aria-label": "Giờ đăng" });
  const privacy = h("select", { "aria-label": "Ai xem được trên YouTube" }, ...Object.entries({ public: "Công khai", unlisted: "Ai có liên kết", private: "Riêng tư" }).map(([k, v]) => h("option", { value: k }, v)));
  const kids = h("input", { type: "checkbox" }), synthetic = h("input", { type: "checkbox" });
  const line = (box, text) => h("label", { class: "row" }, box, h("span", {}, text));
  const go = async () => {
    const platforms = picks.filter((b) => b.checked).map((b) => b.value);
    if (!platforms.length) return;
    const where = platforms.map((p) => `${NAMES[p]} (${live[p]})`).join(", "), at = time.value ? when(time.value) : "ngay bây giờ";
    if (!confirm(`Đăng "${content.title}" lên ${where}, ${at}?`)) return;
    try {
      await postJson(`/v1/contents/${content.content_id}/publish`, { platforms, publish_at: time.value ? new Date(time.value).toISOString() : null, options: { privacy: privacy.value, made_for_kids: kids.checked, synthetic: synthetic.checked } });
      toast("Đã xếp hàng. Theo dõi ở màn Đăng bài"); refresh();
    } catch (e) { toast(e.message, "err"); }
  };
  return h("details", {}, h("summary", { class: "btn primary" }, "Đăng"), ...picks.map((b) => line(b, `${NAMES[b.value]}: ${live[b.value]}${b.value === "tiktok" ? " (gửi bản nháp)" : ""}`)),
    h("div", { class: "field" }, h("label", {}, "Giờ đăng, để trống là đăng ngay"), time), able.includes("youtube") ? h("div", { class: "field" }, h("label", {}, "YouTube: ai xem được"), privacy) : "",
    able.includes("youtube") ? line(kids, "Nội dung dành cho trẻ em") : "", able.includes("youtube") ? line(synthetic, "Có hình hoặc tiếng AI trông như thật") : "", h("button", { class: "btn primary", onclick: go }, "Đăng hoặc hẹn giờ"));
}
