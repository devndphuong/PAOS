// Màn AI Manager: giao việc bằng lời, duyệt kế hoạch, theo dõi từng nội dung (ADR-0068).
import { approvalPanel } from "./care.js";
import { publishBox, youtubePick } from "./publish.js";
import { mediaPicker, pickedMedia, setPickedMedia } from "./media.js";
import { api, erase, h, intro, pill, postJson, table, toast } from "./lib.js";
import { detailPanel, workPanel } from "./work.js";

const EXAMPLES = ["Làm 3 video, mỗi ngày 1 video, từ ngày mai", "Làm 2 video so sánh và câu đố cho TikTok, lúc 19 giờ", "Tình hình tới đâu rồi?"];
const STATE = { PLANNED: ["chờ dựng", "info"], PRODUCING: ["đang dựng", "RUNNING"], READY: ["chờ bạn xem", "warn"], APPROVED: ["đã duyệt", "ok"], SCHEDULED: ["đã hẹn đăng", "ok"], PUBLISHING: ["đang đăng", "RUNNING"], PUBLISHED: ["đã đăng", "ok"], NEEDS_ATTENTION: ["cần xử lý", "bad"], CANCELLED: ["đã bỏ", "info"] };
const NAMES = { tiktok: "TikTok", facebook: "Facebook", youtube: "YouTube" };
const when = (iso) => (iso ? new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" }) : "—");

let box = null; // khung nhập dựng một lần để không mất chữ đang gõ khi màn hình làm mới
let fill = () => {}; // nạp một việc cũ vào khung nhập để sửa
let refresh = () => {};
let accounts = []; // tài khoản đã nối của kênh
let formats = {}; // mã định dạng -> tên

function composer(canUseGpt) {
  if (box) return box;
  const text = h("textarea", { rows: "5", maxlength: "20000", placeholder: "Bạn muốn làm gì? Gõ một chủ đề (3 câu chào hỏi), một câu giao việc, hoặc dán nguyên đề bài có CHỦ ĐỀ, NỘI DUNG… Dán nhiều đề bài một lúc cũng được.", "aria-label": "Yêu cầu cho AI Manager" });
  const gpt = h("input", { type: "checkbox", id: "manager-gpt" });
  const send = h("button", { class: "btn primary" }, "Giao việc");
  const sources = h("textarea", { rows: "5", maxlength: "40000", placeholder: "Mỗi dòng một dữ kiện. Với video đánh giá, ghi rõ: Được: … / Chưa được: … / Hợp với: …", "aria-label": "Tư liệu để AI dựa vào" });
  const note = h("div");
  let replaces = ""; // việc sẽ bị thay khi giao lại
  const settle = (m) => {
    replaces = m?.stage.can.replace ? m.message_id : "";
    note.replaceChildren(m ? h("div", { class: "note" }, replaces ? "Sửa rồi bấm Giao việc: việc cũ bị xóa, việc mới thay vào chỗ đó. " : "Việc cũ đã có video nên vẫn được giữ, đây là việc mới. ", h("button", { class: "btn", onclick: () => { text.value = ""; sources.value = ""; setPickedMedia([]); settle(null); } }, "Thôi")) : "");
  };
  fill = async (m) => {
    const old = await api(`/v1/manager/work/${m.message_id}`).catch(() => m);
    text.value = old.request; sources.value = old.sources ?? ""; setPickedMedia(old.photos ?? []); settle(old);
    box.scrollIntoView({ behavior: "smooth", block: "center" }); text.focus();
  };
  const go = async () => {
    if (!text.value.trim()) { text.focus(); return; }
    send.disabled = true;
    try {
      await postJson("/v1/manager", { request: text.value.trim(), engine: gpt.checked ? "chatgpt" : "", photos: pickedMedia(), sources: sources.value.trim() });
      if (replaces) await api(`/v1/manager/${replaces}`, { method: "DELETE" }).catch((e) => toast(`Đã giao việc mới nhưng chưa xóa được việc cũ: ${e.message}`, "err"));
      text.value = ""; sources.value = ""; setPickedMedia([]); settle(null);
      if (location.hash.includes("/")) location.hash = "manager"; else refresh();
    } catch (e) { toast(e.message, "err"); }
    send.disabled = false;
  };
  send.addEventListener("click", go);
  text.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) go(); });
  box = h("div", { class: "panel" }, note, text,
    h("div", { class: "row wrap", style: "margin:8px 0" }, send, ...EXAMPLES.map((x) => h("button", { class: "btn", onclick: () => { text.value = x; text.focus(); } }, x))),
    canUseGpt ? h("label", { class: "row", for: "manager-gpt" }, gpt, h("span", {}, "Viết ý bằng ChatGPT (hay hơn, nhưng nội dung được gửi tới OpenAI)")) : "",
    h("details", {}, h("summary", {}, "Tư liệu để AI dựa vào (nên có, để không viết sai kiến thức)"), sources),
    h("details", {}, h("summary", {}, "Dùng ảnh của tôi trong video (tùy chọn)"), mediaPicker()));
  return box;
}

// Duyệt theo tiêu chí của đúng kênh và định dạng: xác nhận đủ mới bấm được.
function review(wanted, act, pick) {
  const boxes = wanted.map((text) => h("input", { type: "checkbox", value: text }));
  const send = h("button", { class: "btn primary", disabled: wanted.length > 0, onclick: act("approve", wanted, pick) }, "Duyệt");
  return h("details", {}, h("summary", { class: "btn" }, "Kiểm và duyệt"),
    h("div", { onchange: () => { send.disabled = !boxes.every((b) => b.checked); } }, ...boxes.map((b, i) => h("label", { class: "row" }, b, h("span", {}, wanted[i])))), pick ? pick.el : "", send);
}

// Sửa ngay trên màn: chỉ cảnh đã đổi phải dựng lại.
let editing = "";
function editor(c) {
  const b = c.body, box = (label, value, max, rows = "1") => { const el = h(rows === "1" ? "input" : "textarea", { rows, maxlength: max, "aria-label": label }); el.value = value ?? ""; return [el, h("div", { class: "field" }, h("label", {}, label), el)]; };
  const [title, titleRow] = box("Tiêu đề", c.title, "120"), [punch, punchRow] = box("Chữ lớn mở màn", b.punch, "40"), [hook, hookRow] = box("Câu mở màn", b.hook, "300", "2"), [cta, ctaRow] = box("Lời kêu gọi", b.cta, "300");
  const ids = ["hook", "p1", "p2", "p3"], redo = {};
  const redraw = (id) => { redo[id] = h("input", { type: "checkbox", value: id }); return h("label", { class: "row" }, redo[id], h("span", {}, "Vẽ tranh khác cho cảnh này")); };
  const rows = b.points.map((p, i) => { const [key, keyRow] = box(`Chữ lớn ý ${i + 1}`, b.keys?.[i], "40"), [say, sayRow] = box(`Lời đọc ý ${i + 1}`, p, "300", "2"); return { key, say, el: h("fieldset", {}, h("legend", {}, `Ý ${i + 1}`), keyRow, sayRow, redraw(ids[i + 1])) }; });
  const send = async () => {
    const body = { title: title.value.trim(), hook: hook.value.trim(), cta: cta.value.trim(), points: rows.map((r) => r.say.value.trim()), keys: rows.map((r) => r.key.value.trim() || r.say.value.trim().split(" ").slice(0, 4).join(" ").slice(0, 40)), redraw: ids.filter((id) => redo[id]?.checked) };
    if (punch.value.trim()) body.punch = punch.value.trim();
    try { await postJson(`/v1/contents/${c.content_id}/edit`, body); editing = ""; toast("Đã lưu. Chỉ dựng lại cảnh đã đổi"); refresh(); } catch (e) { toast(e.message, "err"); }
  };
  return h("div", { class: "panel" }, h("h3", {}, `Sửa: ${c.title}`), titleRow, punchRow, hookRow, redraw("hook"), ...rows.map((r) => r.el), ctaRow,
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: send }, "Lưu và dựng lại"), h("button", { class: "btn", onclick: () => { editing = ""; refresh(); } }, "Thôi")));
}

function captionBox(v, shapes) {
  const frame = v.platform === "youtube" ? shapes.map((x) => (x === "9:16" ? "Shorts" : "video ngang")).join(", ") : v.aspect;
  const text = h("textarea", { rows: "6", maxlength: "5000", "aria-label": `Chú thích ${NAMES[v.platform]}` }); text.value = v.caption;
  const keep = async () => { try { await api(`/v1/variants/${v.variant_id}`, { method: "PATCH", headers: { "content-type": "application/json" }, body: JSON.stringify({ title: v.title, caption: text.value.trim() }) }); toast("Đã lưu chú thích"); } catch (e) { toast(e.message, "err"); } };
  const copy = async () => { try { await navigator.clipboard.writeText(`${v.title}\n\n${text.value}`); toast(`Đã chép chú thích ${NAMES[v.platform]}`); } catch { toast("Trình duyệt không cho chép", "err"); } };
  return h("details", {}, h("summary", {}, `${NAMES[v.platform]} · ${frame}`), text, h("div", { class: "row" }, h("button", { class: "btn", onclick: copy }, "Chép"), h("button", { class: "btn", onclick: keep }, "Lưu")));
}

function contentRow(c) {
  const wanted = c.body.checks ?? [];
  const pick = youtubePick(c);
  const act = (action, checked = [], from = null) => async () => {
    const youtube = from ? (from.value ? from.value() : from) : "";
    if (from && !youtube) { toast("Chọn Shorts, video ngang hoặc cả hai cho YouTube", "err"); return; }
    try { await postJson(`/v1/contents/${c.content_id}/decide`, { action, checked, youtube }); refresh(); } catch (e) { toast(e.message, "err"); }
  };
  const button = (label, action, cls = "btn") => h("button", { class: cls, onclick: act(action) }, label);
  return h("tr", {},
    h("td", {}, h("details", {}, h("summary", {}, c.title), h("p", { class: "hint" }, [formats[c.body.format], c.body.category].filter(Boolean).join(" · ")), h("p", {}, c.body.hook), h("ul", {}, ...(c.body.points ?? []).map((p) => h("li", {}, p))), h("p", {}, c.body.cta))),
    h("td", {}, when(c.planned_at)),
    h("td", {}, pill(...(STATE[c.state] ?? [c.state, "info"])), c.error ? h("div", { class: "hint" }, c.error) : ""),
    h("td", {}, ...c.variants.map((v) => captionBox(v, c.body.aspects ?? [v.aspect]))),
    h("td", {}, h("div", { class: "row wrap" },
      ["APPROVED", "PUBLISHED"].includes(c.state) ? publishBox(c, accounts, refresh) : "",
      c.pid && ["READY", "APPROVED", "SCHEDULED", "PUBLISHING", "PUBLISHED"].includes(c.state) ? h("a", { class: "btn", href: `#projects/${c.pid}` }, "Xem video") : "",
      c.state === "READY" ? (wanted.length || pick ? review(wanted, act, pick) : button("Duyệt", "approve", "btn primary")) : "",
      ["READY", "APPROVED", "NEEDS_ATTENTION", "CANCELLED"].includes(c.state) ? button("Dựng lại", "retry") : "",
      pick?.onlyOne && ["READY", "APPROVED", "NEEDS_ATTENTION"].includes(c.state) ? h("button", { class: "btn", onclick: act("retry", [], "both") }, "Dựng đủ dọc và ngang") : "",
      !c.body.lesson && !["PRODUCING", "SCHEDULED", "PUBLISHING", "PUBLISHED"].includes(c.state) ? h("button", { class: "btn", onclick: () => { editing = c.content_id; refresh(); scrollTo(0, 0); } }, "Sửa") : "",
      ["PLANNED", "READY", "NEEDS_ATTENTION"].includes(c.state) ? button("Bỏ", "drop") : "",
      h("button", { class: "btn danger", onclick: () => erase(`/v1/contents/${c.content_id}`, `Xóa video "${c.title}" cùng mọi tệp đã dựng?`, refresh) }, "Xóa"))));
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
      campaign.state === "PAUSED" ? h("button", { class: "btn", onclick: set("ACTIVE") }, "Dựng tiếp") : "",
      h("button", { class: "btn danger", onclick: () => erase(`/v1/campaigns/${campaign.campaign_id}`, `Xóa cả chiến dịch cùng ${contents.length} video? Video đã gắn với mạng xã hội được giữ lại.`, refresh) }, "Xóa chiến dịch")),
    table(["Nội dung", "Ngày dự kiến", "Trạng thái", "Chú thích", ""], contents.map(contentRow)));
}

export async function render(root, ctx) {
  refresh = ctx.refresh;
  const [messages, campaigns, contents, gpt, tree, library, social, asks] = await Promise.all([api("/v1/manager"), api("/v1/campaigns"), api("/v1/contents"),
    api("/v1/chatgpt").catch(() => ({})), api("/v1/directory"), api("/v1/formats"), api("/v1/social"), approvalPanel(ctx.refresh)]);
  const brand = tree.organizations.flatMap((o) => o.brands).find((b) => b.brand_id === tree.current);
  accounts = social.accounts;
  formats = Object.fromEntries(library.formats.map((f) => [f.id, f.name]));
  const tools = { refresh, edit: (m) => fill(m) };
  const bare = brand && !(brand.profile.niche && brand.profile.audience);
  root.replaceChildren(...intro("AI Manager", `Giao việc bằng lời cho kênh ${brand?.name ?? ""}. AI viết kế hoạch, bạn duyệt, PAOS dựng từng video, bạn duyệt rồi bấm đăng.`),
    editing && contents.some((c) => c.content_id === editing) ? editor(contents.find((c) => c.content_id === editing)) : "",
    ctx.arg ? await detailPanel(ctx.arg, tools) : "",
    asks ?? "",
    composer(Boolean(gpt.signed_in && brand?.cloud_ai)),
    bare ? h("div", { class: "note" }, "Kênh này chưa có lĩnh vực hoặc khán giả, nên AI Manager chưa nhận việc. Điền ở màn ", h("a", { href: "#channels" }, "Kênh của tôi"), ".") : "",
    workPanel(messages, tools),
    ...campaigns.filter((c) => !c.campaign_id.startsWith("camp_own_")).reverse().map((c) => campaignPanel(c, contents.filter((x) => x.campaign_id === c.campaign_id))));
}
// Không có gì mới thì không vẽ lại, để phần bạn đang mở ra đọc không tự gập.
let drawn = "";
export async function changed() {
  const [m, c, a] = await Promise.all([api("/v1/manager"), api("/v1/contents"), api("/v1/approvals")]);
  const now = JSON.stringify([m.map((x) => [x.message_id, x.stage.text, x.videos.map((v) => [v.state, v.error])]), c.map((x) => [x.content_id, x.state, x.error]), a.length]);
  const differs = now !== drawn;
  drawn = now;
  return differs;
}
export const isPaused = () => Boolean(editing); // đang sửa thì không vẽ lại
export const refreshMs = 5000;
