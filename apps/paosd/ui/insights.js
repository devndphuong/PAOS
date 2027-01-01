// Đánh giá bài đã đăng của kênh đang làm việc (ADR-0073).
import { api, empty, h, intro, pill, table } from "./lib.js";

const MARK = { strong: ["tốt hơn thường lệ", "ok"], normal: ["bình thường", "info"], weak: ["yếu hơn thường lệ", "bad"], waiting: ["chưa đủ để so", "warn"] };
const n = (v) => (v == null ? "—" : Number(v).toLocaleString("vi-VN"));
const when = (iso) => new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });

function group(title, rows) {
  if (!rows.length) return "";
  return h("div", { class: "panel" }, h("h3", {}, title), table(["", "Số bài", "So với mức thường", ""], rows.map((r) => h("tr", {}, h("td", {}, r.name), h("td", {}, r.posts), h("td", {}, `${r.score.toLocaleString("vi-VN")} lần`), h("td", {}, pill(r.sure ? "đủ tin" : r.enough ? "mới là gợi ý" : "quá ít bài", r.sure ? "ok" : "warn"))))));
}

export async function render(root) {
  const d = await api("/v1/insights");
  const t = d.totals;
  root.replaceChildren(...intro("Đánh giá", "So mỗi bài với các bài khác của cùng kênh, cùng nền tảng, tính ở mốc 24 giờ sau khi đăng. Ít bài quá thì PAOS nói chưa đủ, không đoán."),
    h("div", { class: "cards" }, ...[["Bài đã lên", d.count], ["Lượt xem", t.views], ["Lượt thích", t.likes], ["Bình luận", t.comments], ["Chia sẻ", t.shares]].map(([label, v]) => h("div", { class: "card" }, h("div", { class: "n" }, n(v)), h("div", { class: "l" }, label)))),
    h("div", { class: "panel" }, h("h3", {}, "Nhận xét"), h("ul", {}, ...d.advice.map((x) => h("li", {}, x))), h("p", { class: "hint" }, "AI Manager tự làm nhiều hơn những định dạng được xem tốt, và vẫn chừa chỗ để thử kiểu khác.")),
    group("Theo định dạng", d.formats), group("Theo chuyên mục", d.categories), group("Theo buổi đăng", d.times),
    h("div", { class: "panel" }, h("h3", {}, "Từng bài"), d.posts.length ? table(["Bài", "Xem", "Thích", "Bình luận", "Chia sẻ", "Xem được", "Đánh giá"], d.posts.map((p) => h("tr", {},
      h("td", {}, p.url ? h("a", { href: p.url, target: "_blank", rel: "noopener" }, p.title) : p.title, h("div", { class: "hint" }, [p.platform, p.format, when(p.published)].filter(Boolean).join(" · "))),
      ...[p.views, p.likes, p.comments, p.shares].map((v) => h("td", {}, n(v))), h("td", {}, p.watched == null ? "—" : `${n(p.watched)}%`),
      h("td", {}, pill(...MARK[p.mark]), h("div", { class: "hint" }, p.why), p.note ? h("div", { class: "hint" }, p.note) : "")))) : empty("Chưa có bài nào lên. Nối tài khoản ở màn Tài khoản và hàng đăng trước.")));
}
export const refreshMs = 60000;
