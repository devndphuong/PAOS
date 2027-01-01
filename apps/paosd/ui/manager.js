// Màn AI Manager: giao việc bằng lời, duyệt kế hoạch, theo dõi từng nội dung (ADR-0068).
import { approvalPanel } from "./care.js";
import { mediaPicker, pickedMedia, setPickedMedia } from "./media.js";
import { api, h, intro, pill, postJson, table, toast } from "./lib.js";

const EXAMPLES = ["Làm 3 video, mỗi ngày 1 video, từ ngày mai", "Làm 2 video so sánh và câu đố cho TikTok, lúc 19 giờ", "Tình hình tới đâu rồi?"];
const STATE = { PLANNED: ["chờ dựng", "info"], PRODUCING: ["đang dựng", "RUNNING"], READY: ["chờ bạn xem", "warn"], APPROVED: ["đã duyệt", "ok"], PUBLISHED: ["đã đăng", "ok"], NEEDS_ATTENTION: ["cần xử lý", "bad"], CANCELLED: ["đã bỏ", "info"] };
const NAMES = { tiktok: "TikTok", facebook: "Facebook", youtube: "YouTube" };
const when = (iso) => (iso ? new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" }) : "—");

let box = null; // khung nhập dựng một lần để không mất chữ đang gõ khi màn hình làm mới
let refresh = () => {};
let formats = {}; // mã định dạng -> tên

function composer(canUseGpt) {
  if (box) return box;
  const text = h("textarea", { rows: "3", maxlength: "2000", placeholder: "Bạn muốn làm gì? Nói chủ đề, số lượng, nền tảng, ngày bắt đầu…", "aria-label": "Yêu cầu cho AI Manager" });
  const gpt = h("input", { type: "checkbox", id: "manager-gpt" });
  const send = h("button", { class: "btn primary" }, "Giao việc");
  const go = async () => {
    if (!text.value.trim()) { text.focus(); return; }
    send.disabled = true;
    try {
      await postJson("/v1/manager", { request: text.value.trim(), engine: gpt.checked ? "chatgpt" : "", photos: pickedMedia() });
      text.value = ""; setPickedMedia([]); refresh();
    } catch (e) { toast(e.message, "err"); }
    send.disabled = false;
  };
  send.addEventListener("click", go);
  text.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) go(); });
  box = h("div", { class: "panel" }, text,
    h("div", { class: "row wrap", style: "margin:8px 0" }, send, ...EXAMPLES.map((x) => h("button", { class: "btn", onclick: () => { text.value = x; text.focus(); } }, x))),
    canUseGpt ? h("label", { class: "row", for: "manager-gpt" }, gpt, h("span", {}, "Viết ý bằng ChatGPT (hay hơn, nhưng nội dung được gửi tới OpenAI)")) : "",
    h("details", {}, h("summary", {}, "Dùng ảnh của tôi trong video (tùy chọn)"), mediaPicker()));
  return box;
}

function reply(m) {
  const busy = ["CREATED", "PLANNING", "QUEUED", "RUNNING"].includes(m.state);
  const text = busy ? `${m.reply} (${Math.round(m.progress ?? 0)}%)`
    : m.state === "WAITING" ? "Kế hoạch đã sẵn sàng, đang chờ bạn duyệt ở khung phía trên."
    : m.state === "SUCCEEDED" ? "Bạn đã duyệt. Các video được dựng lần lượt, xem ở bảng bên dưới."
    : m.state ? `Không thực hiện: ${m.error || "đã hủy"}` : m.reply;
  return h("div", { class: "where" }, h("b", {}, m.request), h("div", { class: "hint" }, when(m.created_at)), h("p", { style: "white-space:pre-wrap" }, text));
}

// Duyệt theo tiêu chí của đúng kênh và định dạng: xác nhận đủ mới bấm được.
function review(wanted, act) {
  const boxes = wanted.map((text) => h("input", { type: "checkbox", value: text }));
  const send = h("button", { class: "btn primary", disabled: true, onclick: act("approve", wanted) }, "Duyệt");
  return h("details", {}, h("summary", { class: "btn" }, "Kiểm và duyệt"),
    h("div", { onchange: () => { send.disabled = !boxes.every((b) => b.checked); } }, ...boxes.map((b, i) => h("label", { class: "row" }, b, h("span", {}, wanted[i])))), send);
}

function contentRow(c) {
  const wanted = c.body.checks ?? [];
  const act = (action, checked = []) => async () => {
    try { await postJson(`/v1/contents/${c.content_id}/decide`, { action, checked }); refresh(); } catch (e) { toast(e.message, "err"); }
  };
  const copy = (v) => async () => {
    try { await navigator.clipboard.writeText(`${v.title}\n\n${v.caption}`); toast(`Đã chép chú thích ${NAMES[v.platform]}`); } catch { toast("Trình duyệt không cho chép", "err"); }
  };
  const button = (label, action, cls = "btn") => h("button", { class: cls, onclick: act(action) }, label);
  return h("tr", {},
    h("td", {}, h("details", {}, h("summary", {}, c.title), h("p", { class: "hint" }, [formats[c.body.format], c.body.category].filter(Boolean).join(" · ")), h("p", {}, c.body.hook), h("ul", {}, ...(c.body.points ?? []).map((p) => h("li", {}, p))), h("p", {}, c.body.cta))),
    h("td", {}, when(c.planned_at)),
    h("td", {}, pill(...(STATE[c.state] ?? [c.state, "info"])), c.error ? h("div", { class: "hint" }, c.error) : ""),
    h("td", {}, h("div", { class: "row wrap" }, ...c.variants.map((v) => h("button", { class: "btn", title: v.caption, onclick: copy(v) }, `Chép chú thích ${NAMES[v.platform]}`)))),
    h("td", {}, h("div", { class: "row wrap" },
      c.pid && ["READY", "APPROVED"].includes(c.state) ? h("a", { class: "btn", href: `#projects/${c.pid}` }, "Xem video") : "",
      c.state === "READY" ? (wanted.length ? review(wanted, act) : button("Duyệt", "approve", "btn primary")) : "",
      ["READY", "APPROVED", "NEEDS_ATTENTION", "CANCELLED"].includes(c.state) ? button("Dựng lại", "retry") : "",
      ["PLANNED", "READY", "NEEDS_ATTENTION"].includes(c.state) ? button("Bỏ", "drop", "btn danger") : "")));
}

function campaignPanel(campaign, contents) {
  const set = (state) => async () => {
    try { await postJson(`/v1/campaigns/${campaign.campaign_id}/state`, { state }); refresh(); } catch (e) { toast(e.message, "err"); }
  };
  const done = contents.filter((c) => ["READY", "APPROVED", "PUBLISHED"].includes(c.state)).length;
  const waiting = contents.some((c) => c.state === "PLANNED");
  return h("div", { class: "panel" }, h("h3", {}, campaign.name),
    h("div", { class: "row wrap" }, h("span", { class: "hint" }, `${done}/${contents.length} video xong · ${campaign.platforms.map((p) => NAMES[p]).join(", ")}`),
      campaign.state === "PAUSED" ? pill("tạm dừng", "warn") : "",
      waiting && campaign.state === "ACTIVE" ? h("button", { class: "btn", onclick: set("PAUSED") }, "Tạm dừng dựng") : "",
      campaign.state === "PAUSED" ? h("button", { class: "btn", onclick: set("ACTIVE") }, "Dựng tiếp") : ""),
    table(["Nội dung", "Ngày dự kiến", "Trạng thái", "Chú thích", ""], contents.map(contentRow)));
}

export async function render(root, ctx) {
  refresh = ctx.refresh;
  const [messages, campaigns, contents, gpt, tree, library, asks] = await Promise.all([api("/v1/manager"), api("/v1/campaigns"), api("/v1/contents"),
    api("/v1/chatgpt").catch(() => ({})), api("/v1/directory"), api("/v1/formats"), approvalPanel(ctx.refresh)]);
  const brand = tree.organizations.flatMap((o) => o.brands).find((b) => b.brand_id === tree.current);
  formats = Object.fromEntries(library.formats.map((f) => [f.id, f.name]));
  const bare = brand && !(brand.profile.niche && brand.profile.audience);
  root.replaceChildren(...intro("AI Manager", `Giao việc bằng lời cho kênh ${brand?.name ?? ""}. AI viết kế hoạch, bạn duyệt, rồi PAOS dựng từng video. Chưa tự đăng lên mạng xã hội.`),
    asks ?? "",
    composer(Boolean(gpt.signed_in && brand?.cloud_ai)),
    bare ? h("div", { class: "note" }, "Kênh này chưa có lĩnh vực hoặc khán giả, nên AI Manager chưa nhận việc. Điền ở màn ", h("a", { href: "#channels" }, "Kênh của tôi"), ".") : "",
    messages.length ? h("div", { class: "panel" }, h("h3", {}, "Trao đổi gần đây"), ...messages.slice(0, 5).map(reply)) : "",
    ...campaigns.slice().reverse().map((c) => campaignPanel(c, contents.filter((x) => x.campaign_id === c.campaign_id))));
}
// Không có gì mới thì không vẽ lại, để phần bạn đang mở ra đọc không tự gập.
let drawn = "";
export async function changed() {
  const [m, c, a] = await Promise.all([api("/v1/manager"), api("/v1/contents"), api("/v1/approvals")]);
  const now = JSON.stringify([m.map((x) => [x.message_id, x.state, x.progress]), c.map((x) => [x.content_id, x.state, x.error]), a.length]);
  const differs = now !== drawn;
  drawn = now;
  return differs;
}
export const refreshMs = 5000;
