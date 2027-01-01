// Bài học hội thoại của kênh: xem, sửa, soạn mới (ADR-0071). Bài chưa đạt thì AI Manager không dùng.
import { api, empty, h, intro, pill, toast } from "./lib.js";

const SAY = { ask: "Người Nhật hỏi", wrong: "Bạn nói sai", huh: "Người Nhật ngơ ngác", right: "Câu đúng", reply: "Người Nhật đáp", swap: "Đổi một từ", turn: "Người xem tự nói" };
const json = (method, body) => ({ method, headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
let open = null; // bài đang sửa
export const isPaused = () => Boolean(open);

const at = (obj, path) => path.reduce((o, k) => o?.[k], obj);
const put = (obj, path, value) => { const last = path[path.length - 1]; path.slice(0, -1).reduce((o, k) => (o[k] ??= {}), obj)[last] = value; };

function field(lesson, label, path, hint = "", options = null) {
  const el = options ? h("select", { "aria-label": label }, ...Object.entries(options).map(([k, v]) => h("option", { value: k, selected: k === at(lesson, path) }, v))) : h("input", { maxlength: "300", "aria-label": label, value: at(lesson, path) ?? "" });
  el.addEventListener("input", () => put(lesson, path, el.value));
  return h("div", { class: "field" }, h("label", {}, label), el, hint ? h("div", { class: "hint" }, hint) : "");
}
const pair = (lesson, key) => h("fieldset", {}, h("legend", {}, SAY[key]), field(lesson, "Tiếng Nhật", [key, "ja"]), field(lesson, "Nghĩa tiếng Việt", [key, "vi"]));

function editor(data, refresh) {
  const x = open, things = Object.fromEntries(data.things.map((t) => [t, t]));
  const faults = h("div");
  const save = async () => {
    try {
      const made = await api("/v1/lessons", json("POST", { lesson: x }));
      open = made.lesson;
      if (made.problems.length) { faults.replaceChildren(h("div", { class: "note" }, "Đã lưu nháp. Còn phải sửa: ", made.problems.join("; "))); toast("Đã lưu nháp, chưa dùng được", "err"); return; }
      open = null; toast("Đã lưu bài"); refresh();
    } catch (e) { toast(e.message, "err"); }
  };
  const parts = x.fix.parts.map((_, i) => h("div", { class: "row wrap" }, field(x, `Mảnh ${i + 1}`, ["fix", "parts", i, "ja"]), field(x, "Nghĩa", ["fix", "parts", i, "vi"])));
  return h("div", { class: "panel" }, h("h3", {}, x.title ? `Sửa bài: ${x.title}` : "Bài mới"), faults,
    h("p", { class: "hint" }, "Ba câu “Câu đúng”, “Đổi một từ”, “Người xem tự nói” phải giống hệt nhau, chỉ khác từ đứng đầu. Nên nhờ người giỏi tiếng Nhật đọc lại."),
    field(x, "Tên bài", ["title"]), field(x, "Chữ mở màn, dòng 1", ["hook", 0]), field(x, "Chữ mở màn, dòng 2", ["hook", 1]),
    h("div", { class: "row wrap" }, field(x, "Người học", ["cast", "you"], "", data.cast), field(x, "Người Nhật", ["cast", "other"], "", data.cast)),
    field(x, "Bối cảnh của người học (tiếng Anh)", ["places", "you"]), field(x, "Bối cảnh của người Nhật (tiếng Anh)", ["places", "other"]),
    ...["ask", "wrong", "huh"].map((k) => pair(x, k)),
    field(x, "Dấu đóng", ["verdict"], "Ví dụ: LẠC ĐỀ!"), field(x, "Vì sao sai", ["why"], "Đúng hai câu: một câu tình huống, một câu chỗ sai"),
    h("fieldset", {}, h("legend", {}, "Mẫu câu"), field(x, "Tiêu đề, dòng 1", ["fix", "title", 0]), field(x, "Tiêu đề, dòng 2", ["fix", "title", 1]), field(x, "Lời dẫn", ["fix", "say"]), ...parts),
    ...["right", "reply", "swap"].map((k) => pair(x, k)), field(x, "Lời dẫn trước khi đổi từ", ["swap", "say"]),
    pair(x, "turn"), field(x, "Lời mời người xem", ["turn", "say"]), field(x, "Việc cần làm, hiện trên hình", ["turn", "task"]), field(x, "Lời khen", ["turn", "done"]), field(x, "Nghĩa có chỗ trống", ["turn", "blank"]),
    h("div", { class: "row wrap" }, ...[0, 1, 2].map((i) => field(x, `Món đồ ${i + 1}`, ["things", i], "", things))),
    field(x, "Hẹn tập sau, dòng 1", ["next", "title", 0]), field(x, "Hẹn tập sau, dòng 2", ["next", "title", 1]), field(x, "Lời hẹn", ["next", "say"]),
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "btn primary", onclick: save }, "Lưu bài"), h("button", { class: "btn", onclick: () => { open = null; refresh(); } }, "Thôi")));
}

export async function render(root, ctx) {
  const data = await api("/v1/lessons");
  const edit = (lesson) => () => { open = structuredClone(lesson); ctx.refresh(); scrollTo(0, 0); };
  const drop = (x) => async () => {
    if (!confirm(`Bỏ bản của kênh cho bài "${x.title || "chưa có tên"}"?`)) return;
    try { await api(`/v1/lessons/${encodeURIComponent(x.id)}`, { method: "DELETE" }); ctx.refresh(); } catch (e) { toast(e.message, "err"); }
  };
  const row = ({ lesson: x, own, problems }) => h("div", { class: "where" }, h("b", {}, x.title || "(chưa có tên)"), " ", pill(own ? "của kênh" : "soạn sẵn", "info"), " ", problems.length ? pill("nháp", "warn") : pill("dùng được", "ok"),
    h("div", {}, `❌ ${x.wrong?.ja ?? ""} → ✅ ${x.right?.ja ?? ""}`), h("div", { class: "hint" }, x.right?.vi ?? ""), problems.length ? h("div", { class: "hint" }, problems.join("; ")) : "",
    h("div", { class: "row" }, h("button", { class: "btn", onclick: edit(x) }, "Xem và sửa"), own ? h("button", { class: "btn danger", onclick: drop(x) }, "Bỏ bản của kênh") : ""));
  root.replaceChildren(...intro("Bài học", "Bài hội thoại tiếng Nhật cho kênh đang làm việc. Sửa bài soạn sẵn thì chỉ kênh này đổi."),
    open ? editor(data, ctx.refresh) : h("button", { class: "btn primary", onclick: edit(data.blank) }, "Soạn bài mới"),
    h("div", { class: "panel" }, ...(data.lessons.length ? data.lessons.map(row) : [empty("Chưa có bài")])));
}
export const refreshMs = 0;
